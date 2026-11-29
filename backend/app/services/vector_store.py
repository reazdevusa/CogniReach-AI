"""Vector store abstraction over Qdrant (default) or Pinecone.

Collections are per-tenant (`tenant_{id}`) giving hard isolation of embeddings.
Payload chunks carry lead_id / doc_type so RAG retrieval stays scoped.
"""
from __future__ import annotations

import asyncio
import uuid
import weakref
from dataclasses import dataclass

from app.config import settings


@dataclass
class VectorHit:
    text: str
    score: float
    meta: dict


class VectorStore:
    def __init__(self) -> None:
        self.backend = settings.vector_backend
        if self.backend == "qdrant":
            from qdrant_client import AsyncQdrantClient

            self._q = AsyncQdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key or None)
        else:
            from pinecone import Pinecone

            self._pc = Pinecone(api_key=settings.pinecone_api_key)

    @staticmethod
    def _collection(tenant_id: str) -> str:
        return f"tenant_{tenant_id.replace('-', '')}"

    async def ensure_collection(self, tenant_id: str, dim: int = 1536) -> None:
        if self.backend != "qdrant":
            return  # Pinecone index created out-of-band (serverless)
        from qdrant_client import models as qm

        name = self._collection(tenant_id)
        existing = {c.name for c in (await self._q.get_collections()).collections}
        if name not in existing:
            await self._q.create_collection(
                collection_name=name,
                vectors_config=qm.VectorParams(size=dim, distance=qm.Distance.COSINE),
            )

    async def upsert(self, tenant_id: str, vectors: list[list[float]], payloads: list[dict]) -> list[str]:
        ids = [str(uuid.uuid4()) for _ in vectors]
        if self.backend == "qdrant":
            from qdrant_client import models as qm

            await self.ensure_collection(tenant_id, dim=len(vectors[0]))
            await self._q.upsert(
                collection_name=self._collection(tenant_id),
                points=[
                    qm.PointStruct(id=i, vector=v, payload=p) for i, v, p in zip(ids, vectors, payloads)
                ],
            )
        else:
            index = self._pc.Index(settings.pinecone_index)
            index.upsert(
                vectors=[(i, v, p) for i, v, p in zip(ids, vectors, payloads)],
                namespace=tenant_id,
            )
        return ids

    async def search(self, tenant_id: str, vector: list[float], *, limit: int = 8, doc_type: str | None = None) -> list[VectorHit]:
        if self.backend == "qdrant":
            from qdrant_client import models as qm

            filt = None
            if doc_type:
                filt = qm.Filter(must=[qm.FieldCondition(key="doc_type", match=qm.MatchValue(value=doc_type))])
            res = await self._q.query_points(
                collection_name=self._collection(tenant_id),
                query=vector,
                limit=limit,
                query_filter=filt,
                with_payload=True,
            )
            return [VectorHit(text=(p.payload or {}).get("text", ""), score=p.score, meta=p.payload or {}) for p in res.points]
        index = self._pc.Index(settings.pinecone_index)
        res = index.query(vector=vector, top_k=limit, namespace=tenant_id, include_metadata=True,
                          filter={"doc_type": doc_type} if doc_type else None)
        return [VectorHit(text=(m.metadata or {}).get("text", ""), score=m.score, meta=m.metadata or {}) for m in res.matches]


# Per-event-loop stores: AsyncQdrantClient binds to the loop that created it,
# and Celery tasks each run a fresh asyncio.run() loop. WeakKeyDictionary drops
# the entry when the loop is GC'd so the next task gets a fresh client.
_stores: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def get_vector_store() -> VectorStore:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return VectorStore()
    store = _stores.get(loop)
    if store is None:
        store = VectorStore()
        _stores[loop] = store
    return store
