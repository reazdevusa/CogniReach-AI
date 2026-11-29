"""B2B Marketplace — buy/sell listings, semantic matching, deal inquiries.

Listings are cross-tenant by design (a marketplace matches different
companies): writes are owner-only, reads expose other tenants' ACTIVE
listings. Embeddings are generated on create and power semantic search +
AI Smart Match.
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import AuthContext, get_auth, get_tenant_db
from app.models import DealStatus, ListingStatus, ListingType
from app.schemas import (
    DealOut, InquireIn, ListingIn, ListingOut, ListingPage, ListingPatch,
)
from app.services import marketplace_service as svc

router = APIRouter(prefix="/marketplace", tags=["marketplace"])


def _out(l, score: float | None = None) -> ListingOut:
    o = ListingOut.model_validate(l)
    o.listing_type = l.listing_type.value if hasattr(l.listing_type, "value") else str(l.listing_type)
    o.status = l.status.value if hasattr(l.status, "value") else str(l.status)
    o.score = score
    return o


def _deal_out(d) -> DealOut:
    o = DealOut.model_validate(d)
    o.status = d.status.value if hasattr(d.status, "value") else str(d.status)
    return o


# ------------------------------------------------------------ listings


@router.post("/listings", response_model=ListingOut, status_code=201)
async def create_listing(body: ListingIn,
                         auth: AuthContext = Depends(get_auth),
                         db: AsyncSession = Depends(get_tenant_db)):
    listing = await svc.create_listing(
        db, tenant_id=auth.tenant_id, user_id=auth.user_id,
        listing_type=ListingType(body.listing_type),
        title=body.title, description=body.description,
        category=body.category, pricing_model=body.pricing_model,
        target_icp=body.target_icp, company_name=body.company_name,
        company_domain=body.company_domain)
    await db.commit()
    return _out(listing)


@router.get("/listings", response_model=ListingPage)
async def browse_listings(
        type: str | None = Query(default=None, pattern="^(sell|buy)$"),
        category: str | None = None,
        status: str | None = Query(default=None, pattern="^(active|paused|closed)$"),
        mine: bool = False,
        q: str | None = Query(default=None, max_length=500,
                              description="Semantic search query"),
        page: int = Query(default=1, ge=1),
        per_page: int = Query(default=20, ge=1, le=100),
        auth: AuthContext = Depends(get_auth),
        db: AsyncSession = Depends(get_tenant_db)):
    rows, scores, total = await svc.list_listings(
        db, tenant_id=auth.tenant_id,
        listing_type=ListingType(type) if type else None,
        category=category,
        status=ListingStatus(status) if status else None,
        mine_only=mine, query=q, page=page, per_page=per_page)
    return ListingPage(items=[_out(r, s) for r, s in zip(rows, scores)],
                       total=total, page=page, per_page=per_page)


@router.patch("/listings/{listing_id}", response_model=ListingOut)
async def patch_listing(listing_id: uuid.UUID, body: ListingPatch,
                        auth: AuthContext = Depends(get_auth),
                        db: AsyncSession = Depends(get_tenant_db)):
    """Owner-only. Status changes take effect immediately; content edits
    regenerate the embedding."""
    listing = await svc.get_listing(db, listing_id)
    if not listing or listing.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Listing not found")
    changed = False
    for field in ("title", "description", "category", "pricing_model", "target_icp"):
        v = getattr(body, field, None)
        if v is not None:
            setattr(listing, field, v)
            changed = True
    if body.status:
        listing.status = ListingStatus(body.status)
    if changed:
        listing.embedding = await svc.embed_text(svc.listing_text(listing))
    await db.commit()
    return _out(listing)


# ------------------------------------------------------------ matching


@router.get("/matches/{listing_id}")
async def smart_matches(listing_id: uuid.UUID,
                        top_k: int = Query(default=10, ge=1, le=50),
                        auth: AuthContext = Depends(get_auth),
                        db: AsyncSession = Depends(get_tenant_db)):
    """AI Smart Match — vector-rank opposite-type active listings across
    all tenants against this listing's embedding."""
    result = await svc.find_matches(db, tenant_id=auth.tenant_id,
                                    listing_id=listing_id, top_k=top_k)
    if not result:
        raise HTTPException(404, "Listing not found")
    source, matches = result
    return {
        "listing": _out(source),
        "matches": [_out(m, s) for m, s in matches],
    }


# ------------------------------------------------------------ deals


@router.post("/inquire", response_model=DealOut, status_code=201)
async def inquire(body: InquireIn,
                  auth: AuthContext = Depends(get_auth),
                  db: AsyncSession = Depends(get_tenant_db)):
    deal = await svc.inquire(db, tenant_id=auth.tenant_id,
                             user_id=auth.user_id,
                             listing_id=body.listing_id,
                             message=body.message)
    if not deal:
        raise HTTPException(400, "Listing unavailable or is your own")
    await db.commit()
    return _deal_out(deal)


@router.get("/deals")
async def my_deals(page: int = Query(default=1, ge=1),
                   per_page: int = Query(default=20, ge=1, le=100),
                   auth: AuthContext = Depends(get_auth),
                   db: AsyncSession = Depends(get_tenant_db)):
    rows, total = await svc.list_deals(db, tenant_id=auth.tenant_id,
                                       page=page, per_page=per_page)
    return {"items": [_deal_out(d) for d in rows], "total": total,
            "page": page, "per_page": per_page}


@router.patch("/deals/{deal_id}", response_model=DealOut)
async def patch_deal(deal_id: uuid.UUID, status: str = Query(pattern="^(inquiry|negotiating|closed_won|closed_lost)$"),
                     auth: AuthContext = Depends(get_auth),
                     db: AsyncSession = Depends(get_tenant_db)):
    deal = await svc.update_deal_status(db, tenant_id=auth.tenant_id,
                                      deal_id=deal_id,
                                      status=DealStatus(status))
    if not deal:
        raise HTTPException(404, "Deal not found")
    await db.commit()
    return _deal_out(deal)
