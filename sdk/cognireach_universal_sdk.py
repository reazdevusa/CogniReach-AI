"""CogniReach Universal Engine SDK — embed autonomous growth orchestration.

One line of integration gives any external SaaS the full pipeline:
project ingestion → intent classification → target matching → outreach
dispatch → reply monitoring → calendar auto-booking.

Auth: X-CogniReach-API-Key (scopes: universal:write to execute,
universal:read to fetch matches).

Usage:
    from cognireach_universal_sdk import CogniReachUniversal

    eng = CogniReachUniversal(api_key="crk_...", base_url="https://your-host")
    task = eng.execute(
        prompt="Find pre-seed VCs for my fintech app",
        project_url="https://myapp.com",
        calendar_token="ya29.google-oauth-token",   # enables auto-booking
    )
    result = eng.wait(task["task_id"])
    for m in result["matches"]:
        print(m["score"], m["name"], m["email"], m["outreach_status"])

Dependency-free (stdlib only).
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
import uuid


class UniversalError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status
        self.detail = detail


class CogniReachUniversal:
    """Thin client over the CogniReach universal-engine API."""

    def __init__(self, api_key: str,
                 base_url: str = "http://localhost:8000"):
        self.base = base_url.rstrip("/") + "/api/public/v1"
        self.headers = {
            "X-CogniReach-API-Key": api_key,
            "Content-Type": "application/json",
        }

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        req = urllib.request.Request(
            self.base + path, method=method, headers=self.headers,
            data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                return json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise UniversalError(
                e.code, e.read().decode(errors="replace")[:400]) from e
        except urllib.error.URLError as e:
            raise UniversalError(0, f"connection failed: {e.reason}") from e

    def execute(self, *, prompt: str, project_url: str | None = None,
                source_app_id: str | None = None,
                calendar_token: str | None = None) -> dict:
        """Kick off an execution — returns {"task_id": ...}. The engine runs
        asynchronously: ingest → classify → match → pitch → dispatch."""
        return self._request("POST", "/universal/execute", body={
            "prompt": prompt, "project_url": project_url,
            "source_app_id": source_app_id, "calendar_token": calendar_token,
        })

    def status(self, task_id: str | uuid.UUID) -> dict:
        """Full task view: status, classified intent, extracted params,
        progress events, and matches produced so far."""
        return self._request("GET", f"/universal/{task_id}/matches")

    def matches(self, task_id: str | uuid.UUID) -> list[dict]:
        """Ranked targets with outreach_status (pending|sent|replied|
        booked|failed|suppressed)."""
        return self.status(task_id)["matches"]

    def wait(self, task_id: str | uuid.UUID, timeout_s: float = 180.0,
             poll_s: float = 2.0) -> dict:
        """Block until the engine finishes; returns the full status dict."""
        deadline = time.monotonic() + timeout_s
        while True:
            out = self.status(task_id)
            if out["status"] in ("completed", "failed"):
                return out
            if time.monotonic() > deadline:
                raise UniversalError(
                    408, f"execution did not finish within {timeout_s}s")
            time.sleep(poll_s)
