"""Intent Orchestrator — natural-language business requests → ranked matches.

POST /submit creates the prompt row and queues the Celery orchestration;
GET /{id}/stream relays worker progress events over SSE (same DB-poll
pattern as the agent-logs terminal — EventSource sends ?token= which
get_auth accepts); GET /{id}/matches returns the ranked results.
"""
import asyncio
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import AuthContext, get_auth, get_tenant_db
from app.models import IntentMatchResult, IntentPrompt
from app.schemas import IntentMatchOut, IntentPromptOut, IntentSubmitIn

router = APIRouter(prefix="/intent", tags=["intent-orchestrator"])


def _out(p: IntentPrompt) -> IntentPromptOut:
    return IntentPromptOut.model_validate(p)


@router.post("/submit", response_model=IntentPromptOut, status_code=201)
async def submit(body: IntentSubmitIn,
                 auth: AuthContext = Depends(get_auth),
                 db: AsyncSession = Depends(get_tenant_db)):
    prompt = IntentPrompt(
        tenant_id=auth.tenant_id, user_id=auth.user_id,
        raw_prompt=body.raw_prompt.strip(), status="processing",
        progress_events=[{"step": "queued",
                          "detail": "Request accepted — orchestrating",
                          "ts": datetime.now(timezone.utc).isoformat()}],
    )
    db.add(prompt)
    await db.commit()
    await db.refresh(prompt)
    from app.workers.tasks import run_intent_orchestration
    run_intent_orchestration.delay(str(prompt.id), str(auth.tenant_id))
    return _out(prompt)


@router.get("/prompts")
async def list_prompts(page: int = Query(default=1, ge=1),
                       per_page: int = Query(default=20, ge=1, le=100),
                       auth: AuthContext = Depends(get_auth),
                       db: AsyncSession = Depends(get_tenant_db)):
    base = select(IntentPrompt).where(IntentPrompt.tenant_id == auth.tenant_id)
    total = await db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = (await db.scalars(base.order_by(IntentPrompt.created_at.desc())
                             .offset((page - 1) * per_page).limit(per_page))).all()
    return {"items": [_out(p) for p in rows], "total": total}


@router.get("/{prompt_id}", response_model=IntentPromptOut)
async def get_prompt(prompt_id: uuid.UUID,
                     auth: AuthContext = Depends(get_auth),
                     db: AsyncSession = Depends(get_tenant_db)):
    p = await db.scalar(select(IntentPrompt).where(
        IntentPrompt.id == prompt_id, IntentPrompt.tenant_id == auth.tenant_id))
    if not p:
        raise HTTPException(404, "Prompt not found")
    return _out(p)


@router.get("/{prompt_id}/stream")
async def stream(prompt_id: uuid.UUID,
                 auth: AuthContext = Depends(get_auth)):
    """SSE of the agent's execution steps — polls the prompt's
    progress_events JSONB every 500ms; closes on done/error."""
    async def gen():
        from app.database import tenant_db
        yield ": connected\n\n"      # opens the stream through buffering proxies
        sent = 0
        terminal = False
        for i in range(240):          # ~2 min max stream
            async with tenant_db(str(auth.tenant_id)) as session:
                p = await session.get(IntentPrompt, prompt_id)
                if not p or p.tenant_id != auth.tenant_id:
                    yield "data: {\"step\": \"error\", \"detail\": \"not found\"}\n\n"
                    return
                events = p.progress_events or []
                for ev in events[sent:]:
                    yield f"data: {json.dumps(ev)}\n\n"
                    if ev.get("step") in ("done", "error"):
                        terminal = True
                sent = len(events)
            if terminal:
                return
            if i % 30 == 29:
                yield ": ping\n\n"    # heartbeat keeps intermediaries alive
            await asyncio.sleep(0.5)
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})


@router.get("/{prompt_id}/matches", response_model=list[IntentMatchOut])
async def matches(prompt_id: uuid.UUID,
                  auth: AuthContext = Depends(get_auth),
                  db: AsyncSession = Depends(get_tenant_db)):
    p = await db.scalar(select(IntentPrompt.id).where(
        IntentPrompt.id == prompt_id, IntentPrompt.tenant_id == auth.tenant_id))
    if not p:
        raise HTTPException(404, "Prompt not found")
    rows = (await db.scalars(select(IntentMatchResult).where(
        IntentMatchResult.prompt_id == prompt_id)
        .order_by(IntentMatchResult.match_score.desc()))).all()
    return [IntentMatchOut.model_validate(r) for r in rows]
