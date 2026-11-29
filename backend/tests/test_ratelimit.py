"""Unit tests for the Redis rate limiter (fake Redis — no infra needed)."""
import app.core.ratelimit as rl


class FakeRedis:
    def __init__(self):
        self.store: dict[str, int] = {}

    async def incr(self, key: str) -> int:
        self.store[key] = self.store.get(key, 0) + 1
        return self.store[key]

    async def expire(self, key: str, ttl: int) -> None:
        pass


async def test_within_limit(monkeypatch):
    monkeypatch.setattr(rl, "_redis", FakeRedis())
    assert await rl.hit("auth:1.2.3.4", limit=3, window_s=60)


async def test_blocks_after_limit(monkeypatch):
    monkeypatch.setattr(rl, "_redis", FakeRedis())
    for _ in range(3):
        assert await rl.hit("auth:1.2.3.4", limit=3, window_s=60)
    assert not await rl.hit("auth:1.2.3.4", limit=3, window_s=60)


async def test_buckets_isolated(monkeypatch):
    monkeypatch.setattr(rl, "_redis", FakeRedis())
    for _ in range(3):
        await rl.hit("auth:1.1.1.1", limit=3, window_s=60)
    assert not await rl.hit("auth:1.1.1.1", limit=3, window_s=60)
    assert await rl.hit("auth:2.2.2.2", limit=3, window_s=60)  # different IP unaffected


async def test_fail_open_in_dev(monkeypatch):
    class BrokenRedis:
        async def incr(self, key): raise ConnectionError("redis down")

    monkeypatch.setattr(rl, "_redis", BrokenRedis())
    monkeypatch.setattr(rl.settings, "app_env", "development")
    assert await rl.hit("auth:x", limit=1, window_s=60)
