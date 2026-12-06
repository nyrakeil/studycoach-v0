# backend/app/config.py
from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Claude Sonnet 5.5: the official replacement for the retired claude-sonnet-4-20250514.
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-5-5"


class Settings(BaseSettings):
    # IMPORTANT:
    # - extra="ignore" prevents crashing if extra env vars exist
    # - case_sensitive=False lets ENVIRONMENT map to environment, etc.
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Required
    database_url: str = Field(..., alias="DATABASE_URL")

    # Optional
    anthropic_api_key: str | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    anthropic_model: str = Field(default=DEFAULT_ANTHROPIC_MODEL, alias="ANTHROPIC_MODEL")

    # --- v1 auth (A-012, D-005/D-022): Supabase project URL, e.g. https://<ref>.supabase.co
    supabase_url: str | None = Field(default=None, alias="SUPABASE_URL")
    # Expected `aud` claim of Supabase user access tokens.
    supabase_jwt_audience: str = Field(default="authenticated", alias="SUPABASE_JWT_AUDIENCE")

    # --- CORS (A-013): comma-separated exact origins; optional regex for Vercel previews.
    cors_allowed_origins: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000", alias="CORS_ALLOWED_ORIGINS"
    )
    cors_allowed_origin_regex: str | None = Field(default=None, alias="CORS_ALLOWED_ORIGIN_REGEX")

    # These are the ones crashing you right now (Render env vars)
    environment: str = Field(default="development", alias="ENVIRONMENT")
    demo_user_id: str = Field(
        default="00000000-0000-0000-0000-000000000001",
        alias="DEMO_USER_ID",
    )

    # --- B settings --- (learning engine; B appends here, TEAM_WORKSPACE §2)
    # Embeddings (D-007, B-013). "fastembed" = local ONNX model; "hash" = deterministic
    # test/dev embedder with no model download (refused when ENVIRONMENT=production).
    embedding_provider: str = Field(default="fastembed", alias="EMBEDDING_PROVIDER")
    # D-049: int8 bge-small, 384 dims; chunks record this ID; fits the 512 MB / 0.1 CPU instance
    embedding_model: str = Field(default="Xenova/bge-small-en-v1.5-int8", alias="EMBEDDING_MODEL")
    embedding_cache_dir: str | None = Field(default=None, alias="EMBEDDING_CACHE_DIR")
    embedding_batch_size: int = Field(default=1, alias="EMBEDDING_BATCH_SIZE")  # 1 = lowest peak RAM (B-003)
    embedding_threads: int = Field(default=1, alias="EMBEDDING_THREADS")
    # Retrieval sufficiency (BLUEPRINT §8.5). PROVISIONAL: raised from 0.55/0.45 after the B-003
    # similarity check (D-031 #4). Rechecked with int8 on the dev splits (D-033): kept for recall;
    # topic-adjacent out-of-scope questions can pass (known limitation, qa-024).
    retrieval_tau1: float = Field(default=0.60, alias="RETRIEVAL_TAU1")
    retrieval_tau2: float = Field(default=0.50, alias="RETRIEVAL_TAU2")
    # Upload limits (BLUEPRINT §8.5, §10)
    max_upload_mb: int = Field(default=20, alias="MAX_UPLOAD_MB")
    max_pdf_pages: int = Field(default=100, alias="MAX_PDF_PAGES")  # free tier: ~4.9 s/page at 0.1 CPU (D-038)
    max_documents_per_user: int = Field(default=20, alias="MAX_DOCUMENTS_PER_USER")
    # Ingestions allowed to WAIT behind the running one (process-wide); more -> 429 (D-038 amendment)
    max_queued_ingestions: int = Field(default=2, alias="MAX_QUEUED_INGESTIONS")


    # --- per-user rate limits (A-019, D-018) ---
    rate_limit_learn_per_10min: int = Field(default=20, alias="RATE_LIMIT_LEARN_PER_10MIN")
    rate_limit_submissions_per_10min: int = Field(default=20, alias="RATE_LIMIT_SUBMISSIONS_PER_10MIN")
    rate_limit_uploads_per_day: int = Field(default=10, alias="RATE_LIMIT_UPLOADS_PER_DAY")
    # B's GET /api/v1/practice/next may generate an item (LLM); own bucket (B's D-028, D-043)
    rate_limit_practice_per_10min: int = Field(default=20, alias="RATE_LIMIT_PRACTICE_PER_10MIN")

    def cors_origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_allowed_origins.split(",") if o.strip()]

    # --- B settings ---


@lru_cache
def get_settings() -> Settings:
    # DO NOT pass os.environ manually
    return Settings()


# Convenient singleton import
settings = get_settings()
