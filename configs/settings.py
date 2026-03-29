"""
Global configuration management using pydantic-settings.
Loads from environment variables and .env file.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Gemini ---
    gemini_api_key: str = Field(..., alias="GEMINI_API_KEY")
    gemini_model: str = Field("gemini-2.0-flash", alias="GEMINI_MODEL")

    # --- Qdrant ---
    qdrant_host: str = Field("localhost", alias="QDRANT_HOST")
    qdrant_port: int = Field(6333, alias="QDRANT_PORT")
    qdrant_collection: str = Field("log_chunks", alias="QDRANT_COLLECTION")

    # --- MongoDB ---
    mongodb_uri: str = Field("mongodb://localhost:27017", alias="MONGODB_URI")
    mongodb_db: str = Field("log_investigator", alias="MONGODB_DB")
    mongodb_collection_logs: str = Field("structured_logs", alias="MONGODB_COLLECTION_LOGS")
    mongodb_collection_sessions: str = Field("sessions", alias="MONGODB_COLLECTION_SESSIONS")
    mongodb_collection_reports: str = Field("reports", alias="MONGODB_COLLECTION_REPORTS")

    # --- Embeddings ---
    embedding_model: str = Field("all-MiniLM-L6-v2", alias="EMBEDDING_MODEL")
    embedding_dimension: int = Field(384, alias="EMBEDDING_DIMENSION")

    # --- Chunking ---
    chunk_size: int = Field(50, alias="CHUNK_SIZE")
    chunk_overlap: int = Field(10, alias="CHUNK_OVERLAP")
    time_window_minutes: int = Field(5, alias="TIME_WINDOW_MINUTES")

    # --- Agent ---
    agent_max_iterations: int = Field(10, alias="AGENT_MAX_ITERATIONS")
    agent_verbose: bool = Field(True, alias="AGENT_VERBOSE")

    # --- API ---
    api_host: str = Field("0.0.0.0", alias="API_HOST")
    api_port: int = Field(8000, alias="API_PORT")

    # --- Output ---
    output_dir: str = Field("output", alias="OUTPUT_DIR")

    @property
    def output_path(self) -> Path:
        return Path(self.output_dir)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
