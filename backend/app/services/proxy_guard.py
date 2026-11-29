"""Anti-bot & proxy guard: rotational proxies, per-host throttling, backoff."""
from __future__ import annotations

import asyncio
import itertools
import random
import time
import weakref
from dataclasses import dataclass, field

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.config import settings


@dataclass
class ProxyRotation:
    proxies: list[str] = field(default_factory=lambda: settings.proxies)
    _cycle: itertools.cycle = field(init=False, repr=False)

    def __post_init__(self) -> None:
        random.shuffle(self.proxies)
        self._cycle = itertools.cycle(self.proxies) if self.proxies else itertools.cycle([None])

    def next(self) -> str | None:
        return next(self._cycle)


class RateLimiter:
    """Token-bucket style per-domain limiter (scrape_max_rps)."""

    def __init__(self, rps: float) -> None:
        self._interval = 1.0 / max(rps, 0.01)
        self._locks: dict[str, float] = {}

    async def wait(self, domain: str) -> None:
        last = self._locks.get(domain, 0.0)
        now = time.monotonic()
        gap = now - last
        if gap < self._interval:
            await asyncio.sleep(self._interval - gap)
        self._locks[domain] = time.monotonic()


class BlockedError(Exception):
    """Raised on 403/429/captcha signatures to trigger rotation + backoff."""


_rotation = ProxyRotation()
_limiter = RateLimiter(settings.scrape_max_rps)


class GuardedHttpClient:
    """httpx wrapper with proxy rotation, jitter, and exponential backoff."""

    def __init__(self) -> None:
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0),
            follow_redirects=True,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
                ),
                "Accept-Language": "en-US,en;q=0.9",
            },
        )

    @retry(
        retry=retry_if_exception_type((BlockedError, httpx.TransportError)),
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=2, min=4, max=120),
        reraise=True,
    )
    async def get(self, url: str, *, domain: str) -> httpx.Response:
        await _limiter.wait(domain)
        proxy = _rotation.next()
        # jitter so requests never fire at exact intervals
        import asyncio as _a
        await _a.sleep(random.uniform(0.3, 1.4))

        client = self._client
        if proxy:
            async with httpx.AsyncClient(proxy=proxy, timeout=30.0, follow_redirects=True,
                                         headers=dict(self._client.headers)) as pc:
                resp = await pc.get(url)
        else:
            resp = await client.get(url)

        if resp.status_code in (403, 429) or _is_challenge_page(resp.text):
            raise BlockedError(f"Blocked fetching {url} (status {resp.status_code})")
        resp.raise_for_status()
        return resp


# Strong bot-wall signatures only — ordinary pages legitimately embed
# reCAPTCHA/hCaptcha scripts on contact forms, so the word "captcha" alone
# is NOT a block signal (it used to dead-zone whole contact pages).
_CHALLENGE_MARKERS = (
    "just a moment...", "checking your browser", "cf-chl", "cf-challenge",
    "attention required! | cloudflare", "ddos protection by",
    "px-captcha", "_px_challenge", "perimeterx", "datadome",
    "are you a robot", "access to this page has been denied",
    "verify you are a human", "akamai bot manager",
)


def _is_challenge_page(text: str | None) -> bool:
    head = (text or "")[:5000].lower()
    return any(m in head for m in _CHALLENGE_MARKERS)


# Per-event-loop clients: httpx.AsyncClient binds to the loop that created it,
# and Celery tasks each run a fresh asyncio.run() loop. WeakKeyDictionary drops
# the entry when the loop is GC'd so the next task gets a fresh client.
_clients: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def get_http() -> GuardedHttpClient:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return GuardedHttpClient()
    client = _clients.get(loop)
    if client is None:
        client = GuardedHttpClient()
        _clients[loop] = client
    return client
