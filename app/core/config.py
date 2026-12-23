import logging
import secrets
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

# Values that have been published in this repository, so they can never be secrets.
PUBLIC_PLACEHOLDERS = {"change-me-in-production"}
MIN_SECRET_BYTES = 32


class Settings(BaseSettings):
    # hide_input_in_errors keeps a rejected secret out of the startup traceback.
    model_config = SettingsConfigDict(
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore",
        hide_input_in_errors=True,
        validate_default=True,
    )

    # repr=False because the URL can carry a database password.
    database_url: str = Field("sqlite:///./local.db", repr=False)

    jwt_secret: SecretStr = SecretStr("")
    access_token_expire_minutes: int = Field(12 * 60, gt=0)

    llm_provider: Literal["gemini", "ollama"] = "gemini"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_embedding_model: str = "gemini-embedding-2"
    gemini_chat_model: str = "gemini-3.5-flash-lite"
    ollama_base_url: str = "http://127.0.0.1:11434/v1"
    ollama_embedding_model: str = "embeddinggemma"
    ollama_chat_model: str = "qwen3.5:4b"

    chunk_size: int = Field(1200, gt=0)
    chunk_overlap: int = Field(150, ge=0)
    top_k: int = Field(4, gt=0, le=20)
    embed_batch_size: int = Field(50, gt=0, le=100)

    max_upload_bytes: int = Field(5 * 1024 * 1024, gt=0)
    max_note_chars: int = Field(200_000, gt=0)
    max_pdf_pages: int = Field(100, gt=0)
    max_pdf_seconds: float = Field(10.0, gt=0)
    max_chunks_per_user: int = Field(2000, gt=0)

    @property
    def embedding_model_id(self) -> str:
        """Stored next to every vector: vectors from different models are not comparable."""
        if self.llm_provider == "gemini":
            return f"gemini/{self.gemini_embedding_model}"
        return f"ollama/{self.ollama_embedding_model}"

    @field_validator("database_url")
    @classmethod
    def use_the_psycopg3_driver(cls, value: str) -> str:
        """Accept 'postgresql://' and 'postgres://' URLs as providers hand them out.

        SQLAlchemy maps both to psycopg2, which this project does not install.
        """
        for scheme in ("postgresql://", "postgres://"):
            if value.startswith(scheme):
                return "postgresql+psycopg://" + value[len(scheme) :]
        return value

    @field_validator("jwt_secret")
    @classmethod
    def require_a_strong_secret(cls, value: SecretStr) -> SecretStr:
        """An unset secret becomes a random one, so there is no shared default to forge with."""
        secret = value.get_secret_value()
        if not secret:
            logger.warning("JWT_SECRET is not set: sessions will end when the server restarts.")
            return SecretStr(secrets.token_urlsafe(MIN_SECRET_BYTES))
        if secret in PUBLIC_PLACEHOLDERS:
            raise ValueError("JWT_SECRET is a published placeholder. Generate a random one.")
        if len(secret.encode()) < MIN_SECRET_BYTES:
            raise ValueError(f"JWT_SECRET must be at least {MIN_SECRET_BYTES} bytes long.")
        return value

    @model_validator(mode="after")
    def keep_chunking_finite(self) -> "Settings":
        # A cut can land just past the middle of a chunk, so a larger overlap could
        # move the next start backwards and never finish.
        if self.chunk_overlap * 2 > self.chunk_size:
            raise ValueError("CHUNK_OVERLAP cannot be more than half of CHUNK_SIZE.")
        return self


settings = Settings()
