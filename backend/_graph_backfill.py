"""One-off backfill: mirror existing Postgres rows into the Neo4j graph.

Run:  venv/Scripts/python.exe _graph_backfill.py
Safe to re-run — every write is a MERGE (idempotent). Requires Neo4j up;
skips silently otherwise.
"""
import asyncio
import sys

sys.path.insert(0, ".")

from sqlalchemy import select
from app.database import SessionFactory
from app.models import (
    BookedMeeting, CompanyIntelligence, DiscoveredProspect, Lead, TargetMatch,
)
from app.services import graph_service as g


async def main() -> None:
    if not await g.ping():
        print("Neo4j unreachable — is the container up? "
              "(docker compose up -d neo4j)")
        return

    async with SessionFactory() as s:
        n = 0

        # Company nodes from the intelligence moat (enriches every spine node)
        for ci in (await s.execute(select(CompanyIntelligence))).scalars():
            await g.link_company(
                ci.domain, name=ci.company_name, industry=ci.industry,
                employees=ci.employee_count, tech=ci.tech_stack)
            n += 1
        print(f"companies: {n}")

        # Tenant -[:TARGET_MATCHED]-> Company
        m = 0
        for t in (await s.execute(select(TargetMatch))).scalars():
            await g.link_match(
                t.tenant_id, t.id, domain=t.entity_domain,
                name=t.entity_name, score=t.match_score,
                status=t.outreach_status, prompt_id=t.prompt_id)
            m += 1
        print(f"target matches: {m}")

        # Tenant -[:DISCOVERED]-> Person -[:WORKS_AT]-> Company
        p = 0
        for pr in (await s.execute(select(DiscoveredProspect))).scalars():
            name = " ".join(x for x in (pr.first_name, pr.last_name) if x)
            await g.link_person(
                pr.tenant_id, "DISCOVERED",
                person_id=pr.corporate_email or pr.linkedin_url
                          or (f"{name}@{pr.company_domain}"
                              if name and pr.company_domain else name or None),
                name=name, title=pr.title, domain=pr.company_domain,
                company=pr.company_name, source=pr.source,
                need_score=pr.need_score, fit_score=pr.fit_score)
            p += 1
        print(f"prospects: {p}")

        # Tenant -[:HAS_LEAD]-> Person -[:WORKS_AT]-> Company
        l = 0
        for ld in (await s.execute(select(Lead))).scalars():
            name = " ".join(x for x in (ld.first_name, ld.last_name) if x)
            await g.link_person(
                ld.tenant_id, "HAS_LEAD",
                person_id=ld.corporate_email or ld.linkedin_url
                          or (f"{name}@{ld.company_domain}"
                              if name and ld.company_domain else name or None),
                name=name, title=ld.title, domain=ld.company_domain,
                company=ld.company_name, status=str(ld.status),
                source=ld.source)
            l += 1
        print(f"leads: {l}")

        # Tenant -[:BOOKED]-> Person
        b = 0
        for bm in (await s.execute(select(BookedMeeting))).scalars():
            dom = None
            if bm.target_match_id:
                tm = (await s.execute(select(TargetMatch).where(
                    TargetMatch.id == bm.target_match_id))).scalar()
                dom = tm.entity_domain if tm else None
            await g.link_person(
                bm.tenant_id, "BOOKED", person_id=bm.prospect_email,
                domain=dom, when=bm.meeting_time.isoformat()
                if bm.meeting_time else "",
                meeting_url=bm.meeting_url or "", status=bm.meeting_status)
            b += 1
        print(f"meetings: {b}")

        print(f"done — {n + m + p + l + b} graph writes")


if __name__ == "__main__":
    asyncio.run(main())
