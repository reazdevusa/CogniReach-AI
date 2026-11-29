"""Provider-agnostic LLM client (OpenAI / Anthropic) with JSON-mode helpers.

All agents call `complete_json` which returns a validated Pydantic model —
this is the primary 0%-hallucination control: structured output + citation
requirement enforced in prompts, validated on parse.
"""
from __future__ import annotations

import json
from typing import TypeVar

from pydantic import BaseModel, ValidationError
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from app.config import settings

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    pass


def _is_transient(exc: BaseException) -> bool:
    """Retry only errors that can plausibly recover on retry.

    Quota exhaustion (insufficient_quota), auth failures (401/403) and bad
    requests (400) are fatal — retrying them just burns 10s+ per call while
    the user stares at a spinner. Transient 429s (rate limiting), 5xx and
    transport errors DO deserve a retry.
    """
    status = getattr(exc, "status_code", None)
    if status in (400, 401, 403, 404, 422):
        return False
    msg = str(exc).lower()
    if "insufficient_quota" in msg or "credit_balance" in msg or "invalid_api_key" in msg:
        return False
    return True


_RETRY = retry(
    retry=retry_if_exception(_is_transient),
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=2, max=20),
    reraise=True,
)


# Every provider that exposes an OpenAI-compatible REST surface can share one
# client — only base_url / key / model differ. Anthropic is the odd one out.
#                                  base_url                                    settings attr
_OAI_ENDPOINTS: dict[str, tuple[str | None, str, str]] = {
    "openai":     (None,                                                   "openai_api_key",    "openai_model"),
    "gemini":     ("https://generativelanguage.googleapis.com/v1beta/openai/",
                   "gemini_api_key",   "gemini_model"),
    "groq":       ("https://api.groq.com/openai/v1",                       "groq_api_key",      "groq_model"),
    "deepseek":   ("https://api.deepseek.com",                             "deepseek_api_key",  "deepseek_model"),
    "openrouter": ("https://openrouter.ai/api/v1",                         "openrouter_api_key", "openrouter_model"),
    "github":     ("https://models.github.ai/inference",                   "github_models_key", "github_model"),
    "mistral":    ("https://api.mistral.ai/v1",                            "mistral_api_key",   "mistral_model"),
}

# Auto-selection order — free tiers first, then near-free, then paid.
_AUTO_ORDER = ("gemini", "github", "groq", "mistral", "openrouter",
               "deepseek", "openai", "anthropic")


class LLMClient:
    def __init__(self) -> None:
        p = settings.llm_provider
        if p == "auto":
            p = next((c for c in _AUTO_ORDER
                      if getattr(settings, f"{c}_api_key", None)
                      or (c == "github" and settings.github_models_key)), "gemini")
        self.provider = p
        if p in _OAI_ENDPOINTS:
            import openai

            base_url, key_attr, model_attr = _OAI_ENDPOINTS[p]
            kwargs: dict = {"api_key": getattr(settings, key_attr) or "missing",
                            "max_retries": 0}
            if base_url:
                kwargs["base_url"] = base_url
            self._oa = openai.AsyncOpenAI(**kwargs)
            self._chat_model = getattr(settings, model_attr)
        else:
            import anthropic

            self._an = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)

    @_RETRY
    async def complete(self, system: str, user: str, *, max_tokens: int = 1500, temperature: float = 0.3) -> str:
        if self.provider in _OAI_ENDPOINTS:
            resp = await self._oa.chat.completions.create(
                model=self._chat_model,
                temperature=temperature,
                max_tokens=max_tokens,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            )
            return resp.choices[0].message.content or ""
        resp = await self._an.messages.create(
            model=settings.anthropic_model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(b.text for b in resp.content if b.type == "text")

    async def complete_json(self, system: str, user: str, schema: type[T], *, max_tokens: int = 2000) -> T:
        augmented = (
            f"{system}\n\nRespond with STRICT JSON matching this schema, no prose, no markdown fences:\n"
            f"{json.dumps(schema.model_json_schema(), indent=2)}"
        )
        raw = await self.complete(augmented, user, max_tokens=max_tokens, temperature=0.2)
        cleaned = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        try:
            return schema.model_validate_json(cleaned)
        except ValidationError as exc:
            raise LLMError(f"LLM returned invalid structured output: {exc}") from exc

    def _embed_target(self):
        """Embeddings ride the active provider when it offers an embeddings
        API; providers without one (Anthropic, Groq, DeepSeek, OpenRouter)
        fall back to the first configured free embedder."""
        import openai

        native = {"openai": settings.embedding_model,
                  "gemini": settings.gemini_embedding_model,
                  "github": settings.github_embedding_model,
                  "mistral": settings.mistral_embedding_model}
        if self.provider in native:
            return self._oa, native[self.provider]
        for prov in ("gemini", "github", "mistral", "openai"):
            base_url, key_attr, _ = _OAI_ENDPOINTS[prov]
            key = getattr(settings, key_attr)
            if key:
                return (openai.AsyncOpenAI(api_key=key, base_url=base_url,
                                           max_retries=0),
                        native.get(prov) or settings.embedding_model)
        return (openai.AsyncOpenAI(api_key="missing", max_retries=0),
                settings.embedding_model)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Embedding vectors for semantic matching."""
        client, model = self._embed_target()
        resp = await client.embeddings.create(model=model, input=texts)
        return [d.embedding for d in resp.data]


_llm: LLMClient | None = None


def get_llm() -> LLMClient:
    global _llm
    if _llm is None:
        _llm = LLMClient()
    return _llm
