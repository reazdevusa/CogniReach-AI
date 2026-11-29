"""B2B Marketplace service — listings CRUD, semantic matching, deal pipeline.

Cross-tenant by design: a marketplace only works if a seller's listing is
visible to buyers on other tenants. Safety model:

  * writes (create/update/close) — owner tenant only, enforced in code
  * reads (browse/search/matches) — any authenticated tenant sees only
    `status=ACTIVE` listings from others, plus all of its own
  * deals — visible to the buyer or seller tenant only

Embeddings are OpenAI vectors stored as JSONB float arrays (pgvector is not
installed on every deployment); cosine similarity runs in application code
over bounded candidate sets. Swap `cosine()` for a `vector <=>` query when
pgvector is provisioned — the call sites do not change.
"""
from __future__ import annotations

import logging
import math
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    DealStatus, ListingStatus, ListingType, MarketplaceDeal,
    MarketplaceListing,
)
from app.services.llm import get_llm

log = logging.getLogger(__name__)

MATCH_TOP_K = 20
SEMANTIC_CANDIDATE_LIMIT = 500   # bounded set for in-memory cosine


# ------------------------------------------------------------ embeddings


async def embed_text(text: str) -> list[float] | None:
    """Embed a single string; None if the embedding provider is unavailable
    or the text is blank."""
    text = (text or "").strip()
    if not text:
        return None
    try:
        vectors = await get_llm().embed([text])
        return vectors[0] if vectors else None
    except Exception as e:
        log.warning("embedding failed: %s", e)
        return None


def cosine(a: list[float] | None, b: list[float] | None) -> float:
    """Cosine similarity between two JSONB float vectors; 0.0 if either is
    missing or degenerate."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sa = sb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        sa += x * x
        sb += y * y
    if sa <= 0.0 or sb <= 0.0:
        return 0.0
    return dot / (math.sqrt(sa) * math.sqrt(sb))


def listing_text(listing: MarketplaceListing) -> str:
    """Canonical text the embedding captures — title carries the most
    semantic weight, ICP/context follows."""
    return "\n".join(filter(None, [
        listing.title,
        f"Category: {listing.category}" if listing.category else "",
        listing.description,
        f"Target buyer: {listing.target_icp}" if listing.target_icp else "",
        f"Pricing: {listing.pricing_model}" if listing.pricing_model else "",
    ]))


# ------------------------------------------------------------ listings


async def create_listing(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID | None,
    listing_type: ListingType,
    title: str,
    description: str,
    category: str | None = None,
    pricing_model: str | None = None,
    target_icp: str | None = None,
    company_name: str | None = None,
    company_domain: str | None = None,
    embed_now: bool = True,
) -> MarketplaceListing:
    listing = MarketplaceListing(
        tenant_id=tenant_id, user_id=user_id, listing_type=listing_type,
        title=title.strip(), description=description.strip(),
        category=(category or "").strip() or None,
        pricing_model=(pricing_model or "").strip() or None,
        target_icp=(target_icp or "").strip() or None,
        company_name=(company_name or "").strip() or None,
        company_domain=(company_domain or "").strip().lower() or None,
        status=ListingStatus.ACTIVE,
    )
    if embed_now:
        listing.embedding = await embed_text(listing_text(listing))
    session.add(listing)
    await session.flush()
    log.info("marketplace: created %s listing %s tenant=%s",
             listing_type.value, listing.id, tenant_id)
    return listing


async def get_listing(
    session: AsyncSession, listing_id: uuid.UUID,
) -> MarketplaceListing | None:
    return await session.scalar(
        select(MarketplaceListing).where(MarketplaceListing.id == listing_id))


async def list_listings(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    listing_type: ListingType | None = None,
    category: str | None = None,
    status: ListingStatus | None = None,
    mine_only: bool = False,
    query: str | None = None,
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[MarketplaceListing], list[float | None], int]:
    """Browse the marketplace. Own-tenant listings of any status plus other
    tenants' ACTIVE listings. When `query` is set, results are ranked by
    embedding cosine similarity (semantic search)."""
    base = select(MarketplaceListing).where(
        or_(MarketplaceListing.tenant_id == tenant_id,
            MarketplaceListing.status == ListingStatus.ACTIVE))
    if mine_only:
        base = base.where(MarketplaceListing.tenant_id == tenant_id)
    if listing_type:
        base = base.where(MarketplaceListing.listing_type == listing_type)
    if category:
        base = base.where(
            func.lower(MarketplaceListing.category) == category.strip().lower())
    if status:
        base = base.where(MarketplaceListing.status == status)

    # semantic search: embed the query, cosine-rank a bounded candidate set
    qvec = await embed_text(query) if query else None
    if qvec:
        candidates = (await session.scalars(
            base.order_by(MarketplaceListing.created_at.desc())
                .limit(SEMANTIC_CANDIDATE_LIMIT))).all()
        scored = sorted(
            ((c, cosine(qvec, c.embedding)) for c in candidates),
            key=lambda t: t[1], reverse=True)
        total = len(scored)
        chunk = scored[(page - 1) * per_page: page * per_page]
        return [c for c, _ in chunk], [s for _, s in chunk], total

    total = await session.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = (await session.scalars(
        base.order_by(MarketplaceListing.created_at.desc())
            .offset((page - 1) * per_page).limit(per_page))).all()
    return list(rows), [None] * len(rows), total


async def update_listing_status(
    session: AsyncSession, *, tenant_id: uuid.UUID,
    listing_id: uuid.UUID, status: ListingStatus,
) -> MarketplaceListing | None:
    listing = await get_listing(session, listing_id)
    if not listing or listing.tenant_id != tenant_id:
        return None
    listing.status = status
    await session.flush()
    return listing


# ------------------------------------------------------------ matching


async def find_matches(
    session: AsyncSession, *, tenant_id: uuid.UUID,
    listing_id: uuid.UUID, top_k: int = MATCH_TOP_K,
) -> tuple[MarketplaceListing, list[tuple[MarketplaceListing, float]]] | None:
    """Vector-match one listing against opposite-type active listings.

    A SELL listing matches BUY listings (who wants this?) and vice versa.
    Matches come from ALL tenants — that is the point of a marketplace —
    but only `active` ones. Returns (source, [(match, score_0_100)])."""
    source = await get_listing(session, listing_id)
    if not source:
        return None
    if not source.embedding:
        source.embedding = await embed_text(listing_text(source))
        if not source.embedding:
            return (source, [])
        await session.flush()

    opposite = (ListingType.BUY if source.listing_type == ListingType.SELL
                else ListingType.SELL)
    candidates = (await session.scalars(
        select(MarketplaceListing).where(
            MarketplaceListing.listing_type == opposite,
            MarketplaceListing.status == ListingStatus.ACTIVE,
            MarketplaceListing.id != source.id,
            MarketplaceListing.tenant_id != source.tenant_id,
        ).limit(SEMANTIC_CANDIDATE_LIMIT))).all()

    ranked = sorted(
        ((c, cosine(source.embedding, c.embedding)) for c in candidates),
        key=lambda t: t[1], reverse=True)
    return source, [(c, round(s * 100, 1)) for c, s in ranked[:top_k] if s > 0.15]


# ------------------------------------------------------------ deals


async def inquire(
    session: AsyncSession, *, tenant_id: uuid.UUID,
    user_id: uuid.UUID | None,
    listing_id: uuid.UUID, message: str | None = None,
) -> MarketplaceDeal | None:
    """Open an inquiry on another tenant's listing. Returns None if the
    listing is missing, inactive, or owned by the inquiring tenant."""
    listing = await get_listing(session, listing_id)
    if not listing or listing.status != ListingStatus.ACTIVE:
        return None
    if listing.tenant_id == tenant_id:
        return None   # can't inquire on your own listing

    # the inquiring side is always the deal's "buyer" for a SELL listing;
    # for a BUY listing the inquirer is the seller responding to demand
    if listing.listing_type == ListingType.SELL:
        buyer_tid, seller_tid = tenant_id, listing.tenant_id
    else:
        buyer_tid, seller_tid = listing.tenant_id, tenant_id

    existing = await session.scalar(select(MarketplaceDeal).where(
        MarketplaceDeal.listing_id == listing_id,
        MarketplaceDeal.buyer_tenant_id == buyer_tid,
        MarketplaceDeal.seller_tenant_id == seller_tid,
        MarketplaceDeal.status.in_([DealStatus.INQUIRY, DealStatus.NEGOTIATING]),
    ))
    if existing:
        return existing

    deal = MarketplaceDeal(
        listing_id=listing_id, buyer_tenant_id=buyer_tid,
        seller_tenant_id=seller_tid, buyer_user_id=user_id,
        status=DealStatus.INQUIRY,
        message=(message or "").strip() or None)
    session.add(deal)
    await session.flush()
    log.info("marketplace: deal %s on listing %s buyer=%s seller=%s",
             deal.id, listing_id, buyer_tid, seller_tid)
    return deal


async def list_deals(
    session: AsyncSession, *, tenant_id: uuid.UUID,
    page: int = 1, per_page: int = 20,
) -> tuple[list[MarketplaceDeal], int]:
    base = select(MarketplaceDeal).where(or_(
        MarketplaceDeal.buyer_tenant_id == tenant_id,
        MarketplaceDeal.seller_tenant_id == tenant_id))
    total = await session.scalar(
        select(func.count()).select_from(base.subquery())) or 0
    rows = (await session.scalars(
        base.order_by(MarketplaceDeal.created_at.desc())
            .offset((page - 1) * per_page).limit(per_page))).all()
    return list(rows), total


async def update_deal_status(
    session: AsyncSession, *, tenant_id: uuid.UUID,
    deal_id: uuid.UUID, status: DealStatus,
) -> MarketplaceDeal | None:
    deal = await session.scalar(
        select(MarketplaceDeal).where(MarketplaceDeal.id == deal_id))
    if not deal or tenant_id not in (deal.buyer_tenant_id, deal.seller_tenant_id):
        return None
    deal.status = status
    await session.flush()
    return deal
