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
