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

    # These are the ones crashing you right now (Render env vars)
    environment: str = Field(default="development", alias="ENVIRONMENT")
    demo_user_id: str = Field(
        default="00000000-0000-0000-0000-000000000001",
        alias="DEMO_USER_ID",
    )


@lru_cache
def get_settings() -> Settings:
    # DO NOT pass os.environ manually
    return Settings()


# Convenient singleton import
settings = get_settings()
