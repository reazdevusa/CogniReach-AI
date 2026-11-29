"""One-off backfill: hunt + persist contacts for existing contact-less
prospects. Commits per domain so progress survives any crash."""
import asyncio
import sys
from datetime import datetime, timezone

sys.path.insert(0, ".")
from sqlalchemy import select
from app.database import SessionFactory
from app.models import DiscoveredProspect
from app.services.prospector import scan_contacts_cached

GENERIC = ("info@", "contact@", "support@", "hello@", "sales@", "media@",
           "press@", "office@", "admin@", "team@")


async def main() -> None:
    done = filled = 0
    async with SessionFactory() as s:
        tid = (await s.execute(
            select(DiscoveredProspect.tenant_id)
            .where(DiscoveredProspect.corporate_email.is_(None),
                   DiscoveredProspect.company_domain.isnot(None))
            .limit(1))).scalar()
        if not tid:
            print("nothing to backfill"); return
        res = await s.execute(
            select(DiscoveredProspect).where(
                DiscoveredProspect.tenant_id == tid,
                DiscoveredProspect.corporate_email.is_(None),
                DiscoveredProspect.company_domain.isnot(None),
                DiscoveredProspect.contact_hunted_at.is_(None)))
        prospects = res.scalars().all()
        print(f"backfilling {len(prospects)} prospects", flush=True)
        by_domain: dict[str, list] = {}
        for p in prospects:
            by_domain.setdefault(p.company_domain, []).append(p)
        for domain, group in by_domain.items():
            try:
                leads = await scan_contacts_cached(s, tid, domain)
            except Exception as exc:
                print(f"  {domain}: scan failed {exc}", flush=True)
                leads = []
            emails = sorted({l.corporate_email for l in leads if l.corporate_email})
            linkedins = sorted({l.linkedin_url for l in leads if l.linkedin_url})
            for p in group:
                if emails:
                    personal = [e for e in emails
                                if not e.startswith(GENERIC)]
                    p.corporate_email = (personal or emails)[0]
                    filled += 1
                if linkedins and not p.linkedin_url:
                    p.linkedin_url = linkedins[0]
                p.contact_hunted_at = datetime.now(timezone.utc)
            await s.commit()
            done += 1
            print(f"  {domain}: {len(emails)} emails, {len(linkedins)} linkedins "
                  f"({done}/{len(by_domain)})", flush=True)
    print(f"DONE — {done} domains hunted, {filled} prospects got an email")


asyncio.run(main())
