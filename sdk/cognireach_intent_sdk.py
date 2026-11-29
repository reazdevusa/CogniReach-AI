"""CogniReach Intent Orchestrator SDK — embed NL business-intent matching.

Lets any third-party platform submit free-form natural-language business
requests ("I need a senior React Native developer in NYC") and receive
ranked, actionable matches back. Authenticates with X-CogniReach-API-Key
(scopes: intent:write to submit, intent:read to fetch matches).

Usage:
    from cognireach_intent_sdk import CogniReachIntent

    ci = CogniReachIntent(api_key="crk_...", base_url="https://your-host")
    pid = ci.submit("Find supply chain vendors in Texas")
    result = ci.wait_for_matches(pid)          # polls until completed
    for m in result["matches"]:
        print(m["score"], m["data"]["name"], m["action"])

Dependency-free (stdlib only).
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid


class IntentError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status
        self.detail = detail


class CogniReachIntent:
    """Thin client over the CogniReach intent-orchestration API."""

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
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise IntentError(e.code, e.read().decode(errors="replace")[:400]) from e
        except urllib.error.URLError as e:
            raise IntentError(0, f"connection failed: {e.reason}") from e

    def submit(self, raw_prompt: str) -> str:
        """Submit a natural-language request → prompt_id (async execution
        starts immediately on the platform's worker queue)."""
        out = self._request("POST", "/intent/submit",
                            body={"raw_prompt": raw_prompt})
        return out["prompt_id"]

    def status(self, prompt_id: str | uuid.UUID) -> dict:
        """Current status + classified intent + extracted parameters +
        any matches produced so far."""
        return self._request("GET", f"/intent/{prompt_id}/matches")

    def matches(self, prompt_id: str | uuid.UUID) -> list[dict]:
        """Ranked match list (empty while status is still processing)."""
        return self.status(prompt_id)["matches"]

    def wait_for_matches(self, prompt_id: str | uuid.UUID,
                         timeout_s: float = 90.0,
                         poll_s: float = 1.5) -> dict:
        """Poll until the orchestration completes (or timeout). Returns the
        full result dict: status, classified_intent, extracted_parameters,
        matches."""
        deadline = time.monotonic() + timeout_s
        while True:
            out = self.status(prompt_id)
            if out["status"] in ("completed", "failed"):
                return out
            if time.monotonic() > deadline:
                raise IntentError(408, f"orchestration did not finish "
                                       f"within {timeout_s}s")
            time.sleep(poll_s)
