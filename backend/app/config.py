from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    database_url: str
    environment: str = "development"

    # Phase 3
    anthropic_api_key: str = ""

    # Phase A: demo seed user for instant Swagger testing
    # Keep it optional so app still boots without it
    demo_user_id: Optional[str] = None


@lru_cache()
def get_settings() -> Settings:
    return Settings()
