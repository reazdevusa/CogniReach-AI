"""Integration tests — require the live stack (Postgres :5434, Redis :6380, API :8010).

Run explicitly:  RUN_INTEGRATION=1 pytest tests/test_integration.py
"""
import os
import uuid

import httpx
import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1", reason="set RUN_INTEGRATION=1 with the stack up"
)

API = os.getenv("TEST_API_URL", "http://localhost:8010")


@pytest.fixture(autouse=True)
def flush_rate_limits():
    """Clear rl:* counters so auth endpoints aren't throttled between runs."""
    try:
        import redis
        from app.config import settings
        r = redis.from_url(settings.redis_url)
        for key in r.scan_iter("rl:*"):
            r.delete(key)
    except Exception:
        pass


@pytest.fixture
def client():
    return httpx.Client(base_url=API, timeout=30)


@pytest.fixture
def session(client):
    """Fresh tenant → authorized headers."""
    email = f"t-{uuid.uuid4().hex[:8]}@test.dev"
    r = client.post("/api/v1/auth/register", json={
        "company_name": "TestCo", "email": email,
        "password": "integration-pw-123", "full_name": "Test User",
    })
    assert r.status_code == 200, r.text
    return {"headers": {"Authorization": f"Bearer {r.json()['access_token']}"}}


def test_register_login_me(client, session):
    r = client.get("/api/v1/auth/me", **session)
    assert r.status_code == 200
    assert r.json()["plan_tier"] == "starter"
    assert r.json()["credit_balance"] == 250


def test_tenant_isolation(client, session):
    # tenant A creates a campaign
    r = client.post("/api/v1/campaigns", json={"name": "Isolation test"}, **session)
    assert r.status_code == 201

    # tenant B cannot see it
    email = f"t-{uuid.uuid4().hex[:8]}@test.dev"
    r2 = client.post("/api/v1/auth/register", json={
        "company_name": "OtherCo", "email": email,
        "password": "integration-pw-456", "full_name": "Other",
    })
    other = {"headers": {"Authorization": f"Bearer {r2.json()['access_token']}"}}
    r3 = client.get("/api/v1/campaigns", **other)
    assert r3.status_code == 200
    assert r3.json() == []


def test_provider_ingest_requires_key(client, session):
    r = client.post("/api/v1/campaigns", json={"name": "P"}, **session)
    cid = r.json()["id"]
    r2 = client.post(f"/api/v1/campaigns/{cid}/ingest/provider",
                     json={"provider": "apollo", "max_results": 5}, **session)
    assert r2.status_code == 400
    assert "API key" in r2.json()["detail"]


def test_unsubscribe_signature_required(client):
    r = client.get("/api/v1/public/unsubscribe",
                   params={"lead": str(uuid.uuid4()), "sig": "bad"})
    assert r.status_code == 403


def test_rate_limit_triggers(client):
    # hammer login — after `auth_rate_limit_attempts` we should see 429
    statuses = set()
    for _ in range(15):
        r = client.post("/api/v1/auth/login",
                        json={"email": "nobody@x.dev", "password": "x"})
        statuses.add(r.status_code)
    assert 429 in statuses
