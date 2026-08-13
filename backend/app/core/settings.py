import os
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]

DEFAULT_DATABASE_PATH = PROJECT_ROOT / "data" / "edurag.db"
DEFAULT_UPLOAD_DIR = PROJECT_ROOT / "uploads" / "raw"
DEFAULT_PROCESSED_DIR = PROJECT_ROOT / "uploads" / "processed"
DEFAULT_VECTOR_STORE_DIR = PROJECT_ROOT / "vector_store" / "faiss_index"
DEFAULT_EMBEDDING_MODEL_PATH = PROJECT_ROOT / "models" / "bge-small-zh-v1.5"


def resolve_project_path(value: str | Path) -> str:
    """Resolve local relative paths from the repository root; keep absolute paths."""
    path = Path(value)
    if path.is_absolute():
        return str(path)
    return str(PROJECT_ROOT / path)


class Settings(BaseSettings):
    # App metadata
    app_name: str = "Cloud BigData RAG Assistant API"
    app_env: Literal["development", "test", "production"] = "development"
    default_llm_provider: str = "deepseek"

    # Database. Defaults to a local SQLite file so the project keeps running
    # without Docker. Set POSTGRES_DATABASE_URL or DATABASE_URL to a
    # ``postgresql+psycopg2://`` URL in production / Docker Compose.
    database_url: str = f"sqlite:///{DEFAULT_DATABASE_PATH.as_posix()}"

    # Redis (async tasks / short-term state / locks). Optional until Sprint 5.
    redis_url: str = "redis://127.0.0.1:6379/0"

    # Runtime paths (defaults are absolute; env-provided relative values are
    # resolved against the repository root by the after validator below).
    upload_dir: str = str(DEFAULT_UPLOAD_DIR)
    processed_dir: str = str(DEFAULT_PROCESSED_DIR)
    vector_store_dir: str = str(DEFAULT_VECTOR_STORE_DIR)

    # Embedding
    rag_embedding_mode: Literal["mock", "real"] = "real"
    rag_embedding_model_path: str = str(DEFAULT_EMBEDDING_MODEL_PATH)
    rag_embedding_download: Literal["0", "1"] = "0"

    # LLM
    llm_provider: str = "deepseek"

    # Trace / observability
    enable_trace_id: bool = True
    trace_id_header: str = "X-Trace-ID"

    # Agent loop limits (used by later sprints; declared here as the single source)
    agent_max_tool_calls: int = Field(default=5, ge=1, le=20)
    agent_max_retrieval_retries: int = Field(default=2, ge=0, le=5)
    agent_task_timeout_seconds: int = Field(default=60, ge=5, le=300)

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @model_validator(mode="after")
    def _resolve_runtime_paths(self) -> "Settings":
        self.upload_dir = resolve_project_path(self.upload_dir)
        self.processed_dir = resolve_project_path(self.processed_dir)
        self.vector_store_dir = resolve_project_path(self.vector_store_dir)
        self.rag_embedding_model_path = resolve_project_path(self.rag_embedding_model_path)
        return self

    @field_validator("llm_provider", mode="before")
    @classmethod
    def _normalize_llm_provider(cls, value):
        return str(value or "deepseek").strip().lower()

    @field_validator("rag_embedding_mode", mode="before")
    @classmethod
    def _normalize_embedding_mode(cls, value):
        return str(value or "real").strip().lower()

    @field_validator("rag_embedding_download", mode="before")
    @classmethod
    def _normalize_embedding_download(cls, value):
        return str(value or "0").strip()


settings = Settings()