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

    # --- B settings --- (learning engine; B appends here, TEAM_WORKSPACE §2)
    # Embeddings (D-007, B-013). "fastembed" = local ONNX model; "hash" = deterministic
    # test/dev embedder with no model download (refused when ENVIRONMENT=production).
    embedding_provider: str = Field(default="fastembed", alias="EMBEDDING_PROVIDER")
    embedding_model: str = Field(default="BAAI/bge-small-en-v1.5", alias="EMBEDDING_MODEL")
    embedding_cache_dir: str | None = Field(default=None, alias="EMBEDDING_CACHE_DIR")
    embedding_batch_size: int = Field(default=1, alias="EMBEDDING_BATCH_SIZE")  # 1 = lowest peak RAM (B-003)
    embedding_threads: int = Field(default=1, alias="EMBEDDING_THREADS")
    # Retrieval sufficiency (BLUEPRINT §8.5). PROVISIONAL: raised from 0.55/0.45 after the B-003
    # similarity check (D-024 #4); calibrate on the retrieval dev split before reporting results.
    retrieval_tau1: float = Field(default=0.60, alias="RETRIEVAL_TAU1")
    retrieval_tau2: float = Field(default=0.50, alias="RETRIEVAL_TAU2")
    # Upload limits (BLUEPRINT §8.5, §10)
    max_upload_mb: int = Field(default=20, alias="MAX_UPLOAD_MB")
    max_pdf_pages: int = Field(default=300, alias="MAX_PDF_PAGES")
    max_documents_per_user: int = Field(default=20, alias="MAX_DOCUMENTS_PER_USER")


@lru_cache
def get_settings() -> Settings:
    # DO NOT pass os.environ manually
    return Settings()


# Convenient singleton import
settings = get_settings()
