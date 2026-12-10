from typing import Literal
from urllib.parse import urlparse
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True, validate_assignment=True)
    gemini_api_key: str = ""
    gemini_generation_model: str = "gemini-3.8-flash"
    gemini_thinking_level: Literal["minimal", "low", "medium", "high"] | None = None
    gemini_timeout_seconds: int = Field(default=20, ge=5, le=30)
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dimensions: int = Field(default=768, ge=1, le=3072)
    access_token_hashes: str = ""
    rate_limit_db: str = "data/limits.sqlite3"
    environment: Literal["development", "production"] = "development"
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_api_key: str = ""
    qdrant_collection: str = Field(default="sanket_gemini001_768_v1", pattern=r"^[a-zA-Z0-9_-]{1,120}$")
    qdrant_timeout: int = Field(default=5, ge=1, le=10)
    rag_top_k: int = Field(default=6, ge=1, le=20)
    rag_min_score: float = Field(default=0.55, ge=0, le=1)
    rag_filters: dict[str, str] = Field(default_factory=dict)
    require_https: bool = True
    request_timeout: float = Field(default=45, gt=0, le=90)

    @model_validator(mode="after")
    def validate_qdrant(self):
        url = urlparse(self.qdrant_url)
        local = url.hostname in {"localhost", "127.0.0.1", "::1"}
        if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("Invalid Qdrant URL; supply credentials separately")
        if self.environment == "production" or not local:
            if url.scheme != "https" or not self.qdrant_api_key:
                raise ValueError("Remote/production Qdrant requires HTTPS and QDRANT_API_KEY")
        if any(k not in {"document_id", "publisher", "language", "age_group"} or not v.strip() or len(v) > 160
               for k, v in self.rag_filters.items()):
            raise ValueError("Unsupported knowledge metadata filter")
        return self
