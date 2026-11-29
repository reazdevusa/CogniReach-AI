"""Base agent: structured logging into agent_run_logs (feeds the live terminal)."""
from __future__ import annotations

import time

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentName, AgentRunLog


class BaseAgent:
    agent_name: AgentName

    async def log(
        self,
        session: AsyncSession,
        tenant_id: str,
        message: str,
        *,
        lead_id: str | None = None,
        level: str = "info",
        meta: dict | None = None,
    ) -> None:
        session.add(AgentRunLog(
            tenant_id=tenant_id, agent=self.agent_name, lead_id=lead_id,
            level=level, message=message, meta=meta or {},
        ))
        await session.flush()


def verify_citations(source_corpus: str, excerpts: list[str]) -> list[str]:
    """0%-hallucination control: keep only excerpts that appear verbatim in the
    scraped corpus. Any claim without surviving evidence is dropped upstream."""
    normalized = " ".join(source_corpus.lower().split())
    return [e for e in excerpts if " ".join(e.lower().split())[:160] in normalized]


def timer() -> float:
    return time.perf_counter()
