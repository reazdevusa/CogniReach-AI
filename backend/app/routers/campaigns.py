"""Campaign CRUD, launch controls, and multi-source lead ingestion."""
import csv
import io
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.deps import AuthContext, get_auth, get_tenant_db
from app.models import Campaign, CampaignStatus, Lead, LeadStatus, Tenant
from app.schemas import (
    CampaignCreate, CampaignOut, LeadIngestRequest, LeadIngestResult,
    ProviderSearchRequest,
)
from app.services import credits, dedup
from app.services.providers import (
    ProviderError, ProviderNotConfigured, ProviderQuery, get_provider_class,
    resolve_provider,
)

router = APIRouter(prefix="/campaigns", tags=["campaigns"])


@router.get("", response_model=list[CampaignOut])
async def list_campaigns(auth: AuthContext = Depends(get_auth), db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(Campaign, func.count(Lead.id))
        .outerjoin(Lead, Lead.campaign_id == Campaign.id)
        .where(Campaign.tenant_id == auth.tenant_id)
        .group_by(Campaign.id)
        .order_by(Campaign.created_at.desc())
    )
    out = []
    for campaign, count in res.all():
        c = CampaignOut.model_validate(campaign)
        c.lead_count = count
        out.append(c)
    return out


@router.post("", response_model=CampaignOut, status_code=201)
async def create_campaign(body: CampaignCreate, auth: AuthContext = Depends(get_auth),
                          db: AsyncSession = Depends(get_tenant_db)):
    campaign = Campaign(
        tenant_id=auth.tenant_id,
        name=body.name,
        target_icp_json=body.target_icp.model_dump(),
        linkedin_daily_cap=body.linkedin_daily_cap,
        email_daily_cap=body.email_daily_cap,
        schedule_window_json=body.schedule_window,
        sequence_json={"steps": [s.model_dump() for s in body.sequence]},
        status=CampaignStatus.DRAFT,
    )
    db.add(campaign)
    await db.commit()
    return CampaignOut.model_validate(campaign)


@router.get("/{campaign_id}", response_model=CampaignOut)
async def get_campaign(campaign_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                       db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.tenant_id == auth.tenant_id)
    )
    campaign = res.scalar_one_or_none()
    if campaign is None:
        raise HTTPException(404, "Campaign not found")
    return CampaignOut.model_validate(campaign)


@router.post("/{campaign_id}/launch", response_model=CampaignOut)
async def launch_campaign(campaign_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                          db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        update(Campaign)
        .where(Campaign.id == campaign_id, Campaign.tenant_id == auth.tenant_id)
        .values(status=CampaignStatus.ACTIVE)
        .returning(Campaign)
    )
    campaign = res.scalar_one_or_none()
    if campaign is None:
        raise HTTPException(404, "Campaign not found")
    # kick off the pipeline for pending leads
    leads = await db.execute(
        select(Lead.id).where(Lead.campaign_id == campaign_id, Lead.status == LeadStatus.NEW)
    )
    from app.workers.tasks import scrape_and_enrich
    for (lead_id,) in leads.all():
        scrape_and_enrich.apply_async(args=[str(auth.tenant_id), str(lead_id)], queue="scraping")
    await db.commit()
    return CampaignOut.model_validate(campaign)


@router.post("/{campaign_id}/pause", response_model=CampaignOut)
async def pause_campaign(campaign_id: uuid.UUID, auth: AuthContext = Depends(get_auth),
                         db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        update(Campaign)
        .where(Campaign.id == campaign_id, Campaign.tenant_id == auth.tenant_id)
        .values(status=CampaignStatus.PAUSED)
        .returning(Campaign)
    )
    campaign = res.scalar_one_or_none()
    if campaign is None:
        raise HTTPException(404, "Campaign not found")
    await db.commit()
    return CampaignOut.model_validate(campaign)


# ---------------------------------------------------------------- ingestion


# fuzzy CSV header synonyms → canonical lead field (unmapped columns land in custom_fields)
_CSV_ALIASES: dict[str, str] = {
    "email": "corporate_email", "e-mail": "corporate_email", "mail": "corporate_email",
    "work email": "corporate_email", "business email": "corporate_email",
    "corporate_email": "corporate_email",
    "first name": "first_name", "firstname": "first_name", "given name": "first_name",
    "first_name": "first_name",
    "last name": "last_name", "lastname": "last_name", "surname": "last_name",
    "last_name": "last_name",
    "company": "company_name", "company name": "company_name", "organization": "company_name",
    "account": "company_name", "employer": "company_name", "company_name": "company_name",
    "title": "title", "job title": "title", "position": "title", "role": "title",
    "linkedin": "linkedin_url", "linkedin url": "linkedin_url", "linkedin profile": "linkedin_url",
    "linkedin_url": "linkedin_url",
    "domain": "company_domain", "website": "company_domain", "site": "company_domain",
    "company domain": "company_domain", "company_domain": "company_domain", "url": "company_domain",
    "country": "country", "timezone": "timezone",
}


def _normalize_csv_row(row: dict) -> dict:
    """Map arbitrary CSV headers to lead fields; leftovers go to custom_fields."""
    out: dict = {}
    custom: dict = {}
    for k, v in row.items():
        if k is None:
            continue
        field = _CSV_ALIASES.get(k.strip().lower())
        if field:
            out[field] = v
        elif v not in (None, ""):
            custom[k.strip()] = v
    if custom:
        out["custom_fields"] = custom
    return out


async def _ingest(db: AsyncSession, tenant_id: uuid.UUID, campaign_id: uuid.UUID,
                  items: list[dict], source: str,
                  dedup_providers: list[str] | None = None) -> LeadIngestResult:
    from app.services import crm, suppression
    accepted = duplicates = rejected = 0

    # CRM dedup runs when explicitly requested OR enabled in tenant settings
    crm_dedup = bool(dedup_providers)
    if not crm_dedup:
        trow = (await db.execute(
            select(Tenant.settings_json).where(Tenant.id == tenant_id)
        )).scalar_one_or_none() or {}
        crm_dedup = bool(trow.get("crm_dedup"))

    for item in items:
        email = (item.get("corporate_email") or "").lower().strip() or None
        li = item.get("linkedin_url")
        if not email and not li:
            rejected += 1
            continue
        # suppression list (unsubscribed / bounced / complained / manual blocks)
        if await suppression.is_suppressed(db, tenant_id, email):
            duplicates += 1
            continue
        # optional CRM dedup — never cold-email an existing customer or open deal
        if crm_dedup and await crm.lookup_existing(db, tenant_id, email):
            duplicates += 1
            continue
        key = dedup.identity_key(email, li)
        if await dedup.seen_recently(db, str(tenant_id), key):
            duplicates += 1
            continue
        await dedup.register(db, str(tenant_id), key)
        db.add(Lead(
            tenant_id=tenant_id, campaign_id=campaign_id,
            linkedin_url=li, corporate_email=email,
            first_name=item.get("first_name"), last_name=item.get("last_name"),
            title=item.get("title"), company_name=item.get("company_name"),
            company_domain=item.get("company_domain"), source=source,
            country=item.get("country"), timezone=item.get("timezone"),
            custom_fields=item.get("custom_fields") or {},
        ))
        accepted += 1
    await db.commit()
    return LeadIngestResult(accepted=accepted, duplicates=duplicates, rejected=rejected)


@router.post("/{campaign_id}/ingest", response_model=LeadIngestResult)
async def ingest_leads(campaign_id: uuid.UUID, body: LeadIngestRequest,
                       auth: AuthContext = Depends(get_auth),
                       db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.tenant_id == auth.tenant_id)
    )
    if res.scalar_one_or_none() is None:
        raise HTTPException(404, "Campaign not found")
    items = [i.model_dump() for i in body.leads]
    result = await _ingest(db, auth.tenant_id, campaign_id, items, body.source,
                           dedup_providers=body.dedup_providers)
    if body.data_rights_attested:
        await _attest(db, auth, campaign_id, body.source, len(items))
    return result


@router.post("/{campaign_id}/ingest/csv", response_model=LeadIngestResult)
async def ingest_csv(campaign_id: uuid.UUID, file: UploadFile = File(...),
                     attested: bool = Form(False),
                     auth: AuthContext = Depends(get_auth),
                     db: AsyncSession = Depends(get_tenant_db)):
    res = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.tenant_id == auth.tenant_id)
    )
    if res.scalar_one_or_none() is None:
        raise HTTPException(404, "Campaign not found")
    raw = await file.read()
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    items = [_normalize_csv_row(row) for row in reader]
    result = await _ingest(db, auth.tenant_id, campaign_id, items, "csv")
    if attested:
        await _attest(db, auth, campaign_id, "csv", len(items))
    return result


async def _attest(db: AsyncSession, auth: AuthContext, campaign_id: uuid.UUID,
                  source: str, item_count: int) -> None:
    """Record the uploader's data-rights attestation in the audit trail —
    evidence the customer affirmed a lawful basis for the uploaded data."""
    from app.services import audit
    await audit.record(
        db, auth.tenant_id, auth.user_id, "lead_data_attested",
        target_type="campaign", target_id=str(campaign_id),
        meta={"source": source, "rows": item_count})
    await db.commit()


@router.post("/{campaign_id}/ingest/linkedin-search", response_model=LeadIngestResult)
async def ingest_linkedin_search(campaign_id: uuid.UUID, search_url: str,
                                 auth: AuthContext = Depends(get_auth),
                                 db: AsyncSession = Depends(get_tenant_db)):
    """Queue a LinkedIn search URL through Apify/PhantomBuster for extraction."""
    res = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.tenant_id == auth.tenant_id)
    )
    campaign = res.scalar_one_or_none()
    if campaign is None:
        raise HTTPException(404, "Campaign not found")
    from app.workers.tasks import ingest_linkedin_search_task
    ingest_linkedin_search_task.apply_async(
        args=[str(auth.tenant_id), str(campaign_id), search_url], queue="scraping"
    )
    return LeadIngestResult(accepted=0, duplicates=0, rejected=0)


@router.post("/{campaign_id}/ingest/provider", response_model=LeadIngestResult)
async def ingest_from_provider(campaign_id: uuid.UUID, body: ProviderSearchRequest,
                               auth: AuthContext = Depends(get_auth),
                               db: AsyncSession = Depends(get_tenant_db)):
    """Pull leads from a licensed B2B data provider (Apollo, PDL, …).

    BYOK: the tenant's own provider API key is decrypted from the vault —
    the data license stays with the customer. Debited at
    `credit_cost_provider_lookup` credits per accepted lead.
    """
    res = await db.execute(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.tenant_id == auth.tenant_id)
    )
    campaign = res.scalar_one_or_none()
    if campaign is None:
        raise HTTPException(404, "Campaign not found")

    cls = get_provider_class(body.provider)
    if not cls.implemented:
        raise HTTPException(400, f"{cls.display_name} requires an enterprise contract — connector not yet enabled.")

    try:
        provider = await resolve_provider(db, auth.tenant_id, body.provider)
    except ProviderNotConfigured as exc:
        raise HTTPException(400, str(exc))

    # merge request filters over the campaign ICP (request wins when set)
    icp = campaign.target_icp_json or {}
    q = ProviderQuery(
        roles=body.roles or icp.get("roles", []),
        seniority=body.seniority or icp.get("seniority", []),
        geographies=body.geographies or icp.get("geographies", []),
        industries=body.industries or icp.get("industries", []),
        company_size_min=body.company_size_min or icp.get("company_size_min"),
        company_size_max=body.company_size_max or icp.get("company_size_max"),
        keywords=body.keywords or icp.get("keywords", []),
        max_results=body.max_results,
    )

    # clamp result count to what the credit balance can afford
    balance = await credits.balance(db, str(auth.tenant_id))
    affordable = balance // settings.credit_cost_provider_lookup
    if affordable <= 0:
        raise HTTPException(402, "Insufficient credits — top up to pull provider leads.")
    q.max_results = min(q.max_results, affordable)

    try:
        found = await provider.search(q)
    except ProviderError as exc:
        raise HTTPException(502, str(exc))

    items = [lead.to_ingest_item() for lead in found]
    result = await _ingest(db, auth.tenant_id, campaign_id, items, f"provider:{body.provider}")

    if result.accepted:
        await credits.debit(
            db, str(auth.tenant_id),
            result.accepted * settings.credit_cost_provider_lookup,
            "provider_lookup", str(campaign_id),
        )
        await db.commit()
    return result
