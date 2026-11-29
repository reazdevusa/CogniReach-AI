"""Credit metering: atomic debits against tenant.credit_balance via usage_ledger."""
from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Tenant, UsageLedger


class InsufficientCredits(Exception):
    pass


async def debit(session: AsyncSession, tenant_id: str, amount: int, reason: str, ref_id: str | None = None) -> int:
    """Atomically debit credits; raises InsufficientCredits if balance too low."""
    res = await session.execute(
        update(Tenant)
        .where(Tenant.id == tenant_id, Tenant.credit_balance >= amount)
        .values(credit_balance=Tenant.credit_balance - amount)
        .returning(Tenant.credit_balance)
    )
    new_balance = res.scalar_one_or_none()
    if new_balance is None:
        raise InsufficientCredits(f"Tenant {tenant_id} lacks {amount} credits")
    session.add(UsageLedger(
        tenant_id=tenant_id, delta=-amount, reason=reason, ref_id=ref_id,
        balance_after=new_balance,
    ))
    return new_balance


async def credit(session: AsyncSession, tenant_id: str, amount: int, reason: str, ref_id: str | None = None) -> int:
    if ref_id:  # idempotent on the source event — Stripe retries must not double-grant
        dup = await session.execute(
            select(UsageLedger.id).where(UsageLedger.tenant_id == tenant_id,
                                         UsageLedger.ref_id == ref_id,
                                         UsageLedger.delta > 0)
            .limit(1)
        )
        if dup.scalars().first() is not None:
            return await balance(session, tenant_id)
    res = await session.execute(
        update(Tenant)
        .where(Tenant.id == tenant_id)
        .values(credit_balance=Tenant.credit_balance + amount)
        .returning(Tenant.credit_balance)
    )
    new_balance = res.scalar_one()
    session.add(UsageLedger(
        tenant_id=tenant_id, delta=amount, reason=reason, ref_id=ref_id,
        balance_after=new_balance,
    ))
    return new_balance


async def balance(session: AsyncSession, tenant_id: str) -> int:
    res = await session.execute(select(Tenant.credit_balance).where(Tenant.id == tenant_id))
    return res.scalar_one()
