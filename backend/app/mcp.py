"""MCP server — exposes CogniReach as tools for AI assistants.

POST /mcp  (header: X-API-Key: crk_…)
Speaks a minimal JSON-RPC 2.0 subset of the Model Context Protocol:
  initialize, ping, tools/list, tools/call

Tools: leads.list, leads.get, campaigns.list, stats.summary
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

import structlog
from fastapi import APIRouter, Request
from sqlalchemy import func, select

from app.database import SessionFactory, tenant_db
from app.models import ApiKey, Campaign, EventType, EngagementLog, Lead

log = structlog.get_logger(__name__)
router = APIRouter(tags=["mcp"])

_PROTOCOL_VERSION = "2025-06-18"

TOOLS = [
    {
        "name": "leads.list",
        "description": "List leads in the workspace. Optional filters: campaign_id, status, limit.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "campaign_id": {"type": "string"},
                "status": {"type": "string"},
                "limit": {"type": "integer", "default": 50},
            },
        },
    },
    {
        "name": "leads.get",
        "description": "Full detail for one lead, including intelligence dossier (gaps, tech stack, news).",
        "inputSchema": {
            "type": "object",
            "properties": {"lead_id": {"type": "string"}},
            "required": ["lead_id"],
        },
    },
    {
        "name": "campaigns.list",
        "description": "List campaigns with status and lead counts.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "stats.summary",
        "description": "Workspace stats: lead count, sends, replies, reply rate.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _err(rpc_id, code: int, message: str):
    return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": code, "message": message}}


def _ok(rpc_id, result):
    return {"jsonrpc": "2.0", "id": rpc_id, "result": result}


async def _authenticate(request: Request) -> ApiKey | None:
    raw = request.headers.get("x-api-key") or request.headers.get("authorization", "").removeprefix("Bearer ")
    if not raw:
        return None
    key_hash = hashlib.sha256(raw.encode()).hexdigest()
    async with SessionFactory() as db:
        res = await db.execute(select(ApiKey).where(ApiKey.key_hash == key_hash))
        key = res.scalar_one_or_none()
        if key and key.is_active:
            key.last_used_at = datetime.now(timezone.utc)
            await db.commit()
            return key
    return None


async def _call_tool(tenant_id: str, name: str, args: dict) -> dict:
    async with tenant_db(tenant_id) as db:
        if name == "leads.list":
            q = select(Lead).where(Lead.tenant_id == tenant_id)
            if args.get("campaign_id"):
                q = q.where(Lead.campaign_id == args["campaign_id"])
            if args.get("status"):
                q = q.where(Lead.status == args["status"])
            res = await db.execute(
                q.order_by(Lead.created_at.desc()).limit(min(int(args.get("limit", 50)), 200))
            )
            return {"leads": [{
                "id": str(l.id), "name": f"{l.first_name or ''} {l.last_name or ''}".strip(),
                "email": l.corporate_email, "title": l.title, "company": l.company_name,
                "status": l.status.value, "score": l.priority_score,
            } for l in res.scalars()]}

        if name == "leads.get":
            from app.models import LeadIntelligence
            lead = (await db.execute(
                select(Lead).where(Lead.id == args.get("lead_id"), Lead.tenant_id == tenant_id)
            )).scalar_one_or_none()
            if lead is None:
                raise ValueError("lead not found")
            intel = (await db.execute(
                select(LeadIntelligence).where(LeadIntelligence.lead_id == lead.id)
            )).scalar_one_or_none()
            return {"lead": {
                "id": str(lead.id), "name": f"{lead.first_name or ''} {lead.last_name or ''}".strip(),
                "email": lead.corporate_email, "linkedin": lead.linkedin_url,
                "title": lead.title, "company": lead.company_name,
                "domain": lead.company_domain, "status": lead.status.value,
                "score": lead.priority_score,
                "intelligence": {
                    "tech_stack": intel.tech_stack_json if intel else [],
                    "gaps": intel.identified_gaps if intel else [],
                    "news_signals": intel.news_signals if intel else [],
                },
            }}

        if name == "campaigns.list":
            res = await db.execute(
                select(Campaign, func.count(Lead.id))
                .outerjoin(Lead, Lead.campaign_id == Campaign.id)
                .where(Campaign.tenant_id == tenant_id)
                .group_by(Campaign.id)
            )
            return {"campaigns": [{
                "id": str(c.id), "name": c.name, "status": c.status.value, "leads": n,
            } for c, n in res.all()]}

        if name == "stats.summary":
            sent = (await db.execute(select(func.count()).select_from(EngagementLog).where(
                EngagementLog.tenant_id == tenant_id, EngagementLog.event_type == EventType.SENT
            ))).scalar_one()
            replied = (await db.execute(select(func.count()).select_from(EngagementLog).where(
                EngagementLog.tenant_id == tenant_id, EngagementLog.event_type == EventType.REPLIED
            ))).scalar_one()
            leads = (await db.execute(select(func.count()).select_from(Lead).where(
                Lead.tenant_id == tenant_id
            ))).scalar_one()
            return {"leads": leads, "sent": sent, "replied": replied,
                    "reply_rate": round(replied / sent, 4) if sent else 0.0}

    raise ValueError(f"unknown tool: {name}")


@router.post("/mcp")
async def mcp_rpc(request: Request):
    key = await _authenticate(request)
    if key is None:
        return _err(None, -32001, "Unauthorized — pass X-API-Key: crk_…")

    try:
        body = await request.json()
    except Exception:
        return _err(None, -32700, "Parse error")

    rpc_id = body.get("id")
    method = body.get("method", "")
    params = body.get("params") or {}

    if method == "initialize":
        return _ok(rpc_id, {
            "protocolVersion": _PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "cognireach", "version": "1.0.0"},
        })
    if method == "ping":
        return _ok(rpc_id, {})
    if method == "notifications/initialized":
        return _ok(rpc_id, {})
    if method == "tools/list":
        return _ok(rpc_id, {"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name", "")
        if name not in {t["name"] for t in TOOLS}:
            return _err(rpc_id, -32602, f"Unknown tool '{name}'")
        try:
            result = await _call_tool(str(key.tenant_id), name, params.get("arguments") or {})
        except ValueError as exc:
            return _err(rpc_id, -32602, str(exc))
        except Exception as exc:
            log.warning("mcp_tool_failed", tool=name, error=str(exc))
            return _err(rpc_id, -32603, "tool execution failed")
        return _ok(rpc_id, {
            "content": [{"type": "text", "text": __import__("json").dumps(result, default=str)}],
            "isError": False,
        })

    return _err(rpc_id, -32601, f"Method not found: {method}")
