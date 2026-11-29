"""Async SQLAlchemy engine, session factory and tenant-scoped session support."""
from __future__ import annotations

import contextlib
from typing import AsyncIterator

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.config import settings


class Base(DeclarativeBase):
    pass


engine: AsyncEngine = create_async_engine(
    settings.database_url,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
    echo=settings.app_env == "debug",
)

# Celery tasks each run asyncio.run() — a fresh event loop per task.
# Pooled asyncpg connections are bound to the loop that created them,
# so workers must use NullPool: every task gets fresh connections on
# its own loop and they die with it.
worker_engine: AsyncEngine = create_async_engine(
    settings.database_url,
    poolclass=NullPool,
    echo=settings.app_env == "debug",
)

SessionFactory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
WorkerSessionFactory = async_sessionmaker(worker_engine, class_=AsyncSession, expire_on_commit=False)


def _pg_settings_listener(dbapi_conn, _):
    """Force UTC + tighten statement timeout on every connection."""
    cursor = dbapi_conn.cursor()
    cursor.execute("SET TIME ZONE 'UTC'")
    cursor.execute("SET statement_timeout = '30s'")
    cursor.close()


event.listens_for(engine.sync_engine, "connect")(_pg_settings_listener)
event.listens_for(worker_engine.sync_engine, "connect")(_pg_settings_listener)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionFactory() as session:
        yield session


@contextlib.asynccontextmanager
async def tenant_db(tenant_id: str) -> AsyncIterator[AsyncSession]:
    """Session with `app.tenant_id` set — enables Postgres Row-Level-Security.

    Every tenant-keyed table has an RLS policy (see alembic migration 0001)
    that restricts rows to `current_setting('app.tenant_id')`. The API also
    filters by tenant_id at the query layer; RLS is defence-in-depth.
    """
    async with SessionFactory() as session:
        await session.execute(text("SELECT set_config('app.tenant_id', :tid, true)"), {"tid": tenant_id})
        yield session


@contextlib.asynccontextmanager
async def worker_db() -> AsyncIterator[AsyncSession]:
    """Unscoped session for Celery workers — NullPool engine so connections
    never leak across per-task event loops."""
    async with WorkerSessionFactory() as session:
        yield session
