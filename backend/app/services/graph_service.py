"""Neo4j graph layer — optional companion database.

Postgres remains the source of truth. Neo4j stores *relationships* for the
questions Postgres answers awkwardly: which companies share contacts,
referral paths between entities, per-tenant outreach neighborhoods,
contact→company→match→meeting chains.

Design contract: the graph is a mirror, never a dependency. Every write is
fire-and-forget and fails silently — if Neo4j is unreachable, nothing else
in the application may break. Set NEO4J_URI empty to disable entirely.
"""
from __future__ import annotations

import re
from typing import Any

import structlog

from app.config import settings

log = structlog.get_logger()

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_driver = None


def get_driver():
    """Lazily connect; returns None when NEO4J_URI is unset."""
    global _driver
    if _driver is None and settings.neo4j_uri:
        from neo4j import AsyncGraphDatabase

        _driver = AsyncGraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_user, settings.neo4j_password),
            connection_timeout=5.0,
        )
    return _driver


async def run(cypher: str, **params: Any) -> list[dict]:
    """Execute a Cypher statement; [] on any failure (non-critical path)."""
    driver = get_driver()
    if driver is None:
        return []
    try:
        async with driver.session(database=settings.neo4j_database) as sess:
            res = await sess.run(cypher, **params)
            return [dict(r) async for r in res]
    except Exception as exc:
        log.warning("neo4j.query_failed", error=str(exc)[:200])
        return []


async def ping() -> bool:
    return bool(await run("RETURN 1 AS ok"))


def _ident(name: str) -> str:
    """Labels/relationship types can't be parameterized in Cypher — whitelist."""
    if not _IDENT.match(name):
        raise ValueError(f"unsafe cypher identifier: {name!r}")
    return name


async def merge_node(label: str, node_id: str, props: dict | None = None) -> None:
    await run(
        f"MERGE (n:{_ident(label)} {{id: $id}}) SET n += $props",
        id=node_id, props=props or {},
    )


async def merge_edge(src_label: str, src_id: str, rel: str,
                     dst_label: str, dst_id: str,
                     props: dict | None = None) -> None:
    await run(
        f"MERGE (a:{_ident(src_label)} {{id: $src}}) "
        f"MERGE (b:{_ident(dst_label)} {{id: $dst}}) "
        f"MERGE (a)-[r:{_ident(rel)}]->(b) SET r += $props",
        src=src_id, dst=dst_id, props=props or {},
    )


# --------------------------------------------------------------------------
# CogniReach domain mirror — the relationship graph
#
#   (:Tenant) -[:TARGET_MATCHED {score,status}]-> (:Company)   universal engine
#   (:Tenant) -[:DISCOVERED {need,fit}]        -> (:Person)    prospector
#   (:Tenant) -[:HAS_LEAD {status}]            -> (:Person)    campaigns
#   (:Tenant) -[:BOOKED {when,url}]            -> (:Person)    calendar
#   (:Person) -[:WORKS_AT]                     -> (:Company)   cross-tenant spine
#
# Person/Company ids are natural keys (email / linkedin / domain) so the same
# entity collapses to ONE node across tenants — that is what makes traversal
# queries ("everyone at companies tenant X matched", "contacts sharing a
# domain") possible at all.
# --------------------------------------------------------------------------

async def link_match(tenant_id, match_id, *, domain, name, score,
                     status, prompt_id) -> None:
    await merge_edge(
        "Tenant", str(tenant_id), "TARGET_MATCHED", "Company",
        domain or name or str(match_id),
        {"name": name or "", "match_id": str(match_id),
         "score": round(score or 0, 3), "prompt_id": str(prompt_id),
         "status": status or "pending"})


async def link_person(tenant_id, rel: str, *, person_id: str | None,
                      name: str | None = None, title: str | None = None,
                      domain: str | None = None, company: str | None = None,
                      **edge_props) -> None:
    """Person node + WORKS_AT spine + tenant relationship edge."""
    pid = person_id or (f"{name}@{domain}" if name and domain else name)
    if not pid:
        return
    await merge_node("Person", pid,
                     {"name": name or "", "title": title or ""})
    if domain:
        await merge_node("Company", domain, {"name": company or domain})
        await merge_edge("Person", pid, "WORKS_AT", "Company", domain)
    await merge_edge("Tenant", str(tenant_id), rel, "Person", pid,
                     {k: v for k, v in edge_props.items() if v is not None})


async def link_company(domain: str, *, name=None, industry=None,
                       employees=None, tech=None) -> None:
    await merge_node("Company", domain,
                     {"name": name or domain,
                      "industry": industry or "",
                      "employees": employees or 0,
                      "tech_stack": (tech or [])[:10]})


async def close() -> None:
    global _driver
    if _driver is not None:
        await _driver.close()
        _driver = None
