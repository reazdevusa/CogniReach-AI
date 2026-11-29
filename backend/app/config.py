"""Central application settings (pydantic-settings)."""
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Core
    app_env: str = "development"
    api_base_url: str = "http://localhost:8000"
    frontend_url: str = "http://localhost:3000"
    secret_key: str = "dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 60

    # Infra
    database_url: str = "postgresql+asyncpg://cognireach:cognireach@localhost:5432/cognireach"
    database_url_sync: str = "postgresql+psycopg2://cognireach:cognireach@localhost:5432/cognireach"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str | None = None
    pinecone_api_key: str | None = None
    pinecone_index: str = "cognireach"
    vector_backend: Literal["qdrant", "pinecone"] = "qdrant"

    # Neo4j — optional graph companion for relationship traversal.
    # Postgres remains the source of truth; an empty URI disables the graph.
    neo4j_uri: str | None = None
    neo4j_user: str = "neo4j"
    neo4j_password: str = "neo4j"
    neo4j_database: str = "neo4j"

    # Google Calendar OAuth — console.cloud.google.com → APIs & Services →
    # Credentials → OAuth client (Web). Redirect URI must match
    # google_oauth_redirect exactly.
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_oauth_redirect: str | None = None  # default: {api_base_url}/api/v1/calendar/google/callback

    # Vault
    vault_master_key: str = ""

    # LLM — "auto" picks whichever key is configured:
    # openai > gemini (free tier) > anthropic
    llm_provider: Literal["openai", "anthropic", "gemini", "groq", "deepseek",
                          "openrouter", "github", "mistral", "auto"] = "auto"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o"
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-4-20250514"
    gemini_api_key: str | None = None          # free key from aistudio.google.com
    gemini_model: str = "gemini-2.0-flash"     # free-tier flash model
    gemini_embedding_model: str = "text-embedding-004"  # free-tier embeddings
    embedding_model: str = "text-embedding-3-small"     # openai embeddings
    # Free / near-free OpenAI-compatible providers
    groq_api_key: str | None = None            # free key from console.groq.com
    groq_model: str = "llama-3.3-70b-versatile"          # free tier
    deepseek_api_key: str | None = None        # platform.deepseek.com (~$0.14/1M input)
    deepseek_model: str = "deepseek-chat"
    openrouter_api_key: str | None = None      # openrouter.ai/keys — ":free" models
    openrouter_model: str = "deepseek/deepseek-chat-v3-0324:free"
    github_models_key: str | None = None       # free — github PAT, models.github.ai
    github_model: str = "openai/gpt-4o-mini"
    github_embedding_model: str = "openai/text-embedding-3-small"
    mistral_api_key: str | None = None         # console.mistral.ai free tier
    mistral_model: str = "mistral-small-latest"
    mistral_embedding_model: str = "mistral-embed"

    # Scraping / LinkedIn
    apify_api_token: str | None = None
    phantombuster_api_key: str | None = None
    unipile_api_key: str | None = None
    unipile_base_url: str = "https://api.unipile.com/v1"
    proxycurl_api_key: str | None = None
    proxy_list: str = ""
    scrape_max_rps: float = 0.5

    # Email
    email_provider: Literal["resend", "smtp", "instantly"] = "resend"
    resend_api_key: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    instantly_api_key: str | None = None
    email_from_domain: str = "outreach.example.com"
    imap_host: str | None = None
    imap_user: str | None = None
    imap_password: str | None = None
    zerobounce_api_key: str | None = None   # optional paid email verification
    neverbounce_api_key: str | None = None
    stripe_tax_enabled: bool = False        # Stripe Tax on checkout (VAT/GST/sales tax)
    # Calendly webhook signing key (Calendly → Integrations → Webhooks → copy
    # signing key). When unset, calendly events are accepted only if a tenant
    # has their own `calendly_webhook_key` in settings_json.
    calendly_webhook_key: str | None = None

    # Stripe
    stripe_secret_key: str | None = None
    stripe_webhook_secret: str | None = None
    stripe_price_starter: str | None = None
    stripe_price_pro: str | None = None
    stripe_price_enterprise: str | None = None
    credit_cost_enrichment: int = 3
    credit_cost_pitch: int = 1
    credit_cost_provider_lookup: int = 2  # per lead returned by a B2B data provider

    # Auth hardening
    auth_rate_limit_attempts: int = 10
    auth_rate_limit_window_s: int = 300

    # Safety caps
    linkedin_daily_cap: int = 18
    email_daily_cap: int = 50
    dispatch_min_delay_s: int = 180
    dispatch_max_delay_s: int = 480
    reply_pause_sla_s: int = 3
    dedup_window_days: int = 90

    # Observability
    sentry_dsn: str | None = None
    slack_default_webhook: str | None = None

    # Prospect Scout — URL analyzer. Off by default: localhost/RFC1918 targets
    # are an intended feature (users analyze their own dev apps). Set True on
    # hosted deployments to refuse private addresses (SSRF hardening).
    analyze_block_private: bool = False

    @property
    def proxies(self) -> list[str]:
        return [
            p.strip() for p in self.proxy_list.split(",")
            if p.strip() and "://" in p and not p.strip().startswith("#")
        ]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
