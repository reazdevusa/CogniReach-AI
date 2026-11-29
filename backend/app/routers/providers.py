"""Licensed B2B data provider registry — which connectors exist and are keyed."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import AuthContext, get_auth, get_tenant_db
from app.schemas import ProviderInfo
from app.services.providers import configured_providers, get_provider_class, provider_names

router = APIRouter(prefix="/providers", tags=["providers"])


@router.get("", response_model=list[ProviderInfo])
async def list_providers(auth: AuthContext = Depends(get_auth),
                         db: AsyncSession = Depends(get_tenant_db)):
    configured = await configured_providers(db, auth.tenant_id)
    out = []
    for name in provider_names():
        cls = get_provider_class(name)
        out.append(ProviderInfo(
            name=cls.name, display_name=cls.display_name, homepage=cls.homepage,
            implemented=cls.implemented, configured=name in configured,
            vault_label=name,
        ))
    return out
