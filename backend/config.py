"""Centralized configuration for the LLMOps RAG backend.

Loads environment variables (via a local ``.env`` file when present) and exposes
a single, validated, type-hinted ``settings`` singleton that every other module
imports. Keeping configuration in one place is what lets the backend, frontend,
and evaluation layers stay fully decoupled while still agreeing on paths, ports,
and model names.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

# Resolve the project root (one level above the ``backend`` package) so that all
# relative paths in the ``.env`` file are anchored deterministically regardless
# of the current working directory the process was launched from.
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent

# Load environment variables from ``<project_root>/.env`` exactly once on import.
load_dotenv(PROJECT_ROOT / ".env")


def _normalize_model_id(model_name: str) -> str:
    """Ensure Gemini model IDs include the ``models/`` prefix when needed."""
    cleaned = model_name.strip()
    if not cleaned:
        return cleaned
    if cleaned.startswith("models/"):
        return cleaned
    return f"models/{cleaned}"


def _resolve_env_aliases() -> None:
    """Map alternate env var names (from sibling projects) onto canonical keys."""
    # API key: GEMINI_API_KEY (AQ.* express keys) or GOOGLE_API_KEY
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY", "")
    if api_key:
        os.environ["GOOGLE_API_KEY"] = api_key
        os.environ["GEMINI_API_KEY"] = api_key

    # Model aliases
    if os.getenv("MODEL_NAME") and not os.getenv("LLM_MODEL"):
        os.environ["LLM_MODEL"] = _normalize_model_id(os.getenv("MODEL_NAME", ""))
    elif os.getenv("LLM_MODEL"):
        os.environ["LLM_MODEL"] = _normalize_model_id(os.getenv("LLM_MODEL", ""))

    if os.getenv("EMBEDDING_MODEL_NAME") and not os.getenv("EMBEDDING_MODEL"):
        os.environ["EMBEDDING_MODEL"] = _normalize_model_id(
            os.getenv("EMBEDDING_MODEL_NAME", "")
        )
    elif os.getenv("EMBEDDING_MODEL"):
        os.environ["EMBEDDING_MODEL"] = _normalize_model_id(
            os.getenv("EMBEDDING_MODEL", "")
        )

    # Path aliases
    if os.getenv("UPLOAD_DIRECTORY") and not os.getenv("UPLOAD_DIR"):
        os.environ["UPLOAD_DIR"] = os.getenv("UPLOAD_DIRECTORY", "")
    if os.getenv("CHROMA_DB_PATH") and not os.getenv("CHROMA_DIR"):
        os.environ["CHROMA_DIR"] = os.getenv("CHROMA_DB_PATH", "")
    if os.getenv("CHROMA_COLLECTION_NAME") and not os.getenv("CHROMA_COLLECTION"):
        os.environ["CHROMA_COLLECTION"] = os.getenv("CHROMA_COLLECTION_NAME", "")

    # Keep Phoenix data inside the project tree by default.
    os.environ.setdefault(
        "PHOENIX_WORKING_DIR",
        str((PROJECT_ROOT / "data" / "phoenix").resolve()),
    )


_resolve_env_aliases()

try:
    # Pydantic v2 style settings management.
    from pydantic import Field
    from pydantic_settings import BaseSettings, SettingsConfigDict

    _PYDANTIC_AVAILABLE = True
except ImportError:  # pragma: no cover - graceful fallback if extras missing
    _PYDANTIC_AVAILABLE = False


def _abs_path(raw: str) -> Path:
    """Return an absolute :class:`Path`, anchoring relative values to the root."""
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate
    return candidate.resolve()


if _PYDANTIC_AVAILABLE:

    class Settings(BaseSettings):
        """Strongly-typed application settings sourced from the environment."""

        model_config = SettingsConfigDict(
            env_file=str(PROJECT_ROOT / ".env"),
            env_file_encoding="utf-8",
            extra="ignore",
            case_sensitive=False,
        )

        # --- Credentials --------------------------------------------------
        google_api_key: str = Field(default="", alias="GOOGLE_API_KEY")

        # --- Models -------------------------------------------------------
        llm_model: str = Field(default="models/gemini-2.5-flash", alias="LLM_MODEL")
        embedding_model: str = Field(
            default="models/gemini-embedding-001", alias="EMBEDDING_MODEL"
        )

        # --- Chunking / retrieval -----------------------------------------
        chunk_size: int = Field(default=512, alias="CHUNK_SIZE")
        chunk_overlap: int = Field(default=50, alias="CHUNK_OVERLAP")
        top_k_retrieval: int = Field(default=4, alias="TOP_K_RETRIEVAL")

        # --- Embedding throughput / rate-limit handling -------------------
        # How many chunks to embed per batch (fewer API calls = less RPM pressure).
        embed_batch_size: int = Field(default=16, alias="EMBED_BATCH_SIZE")
        # Seconds to pause between embedding batches to stay under per-minute quota.
        embed_batch_delay: float = Field(default=1.0, alias="EMBED_BATCH_DELAY")
        # Max retry attempts when the API returns 429 / quota / rate-limit errors.
        embed_max_retries: int = Field(default=6, alias="EMBED_MAX_RETRIES")
        # Initial backoff (seconds); doubles each retry (capped).
        embed_retry_base_delay: float = Field(
            default=2.0, alias="EMBED_RETRY_BASE_DELAY"
        )
        embed_retry_max_delay: float = Field(
            default=60.0, alias="EMBED_RETRY_MAX_DELAY"
        )

        # --- Storage paths (kept as raw strings, resolved via properties) -
        data_dir: str = Field(default="data", alias="DATA_DIR")
        upload_dir: str = Field(default="data/uploads", alias="UPLOAD_DIR")
        chroma_dir: str = Field(default="data/chroma", alias="CHROMA_DIR")
        chroma_collection: str = Field(
            default="llmops_rag", alias="CHROMA_COLLECTION"
        )

        # --- Backend ------------------------------------------------------
        backend_host: str = Field(default="0.0.0.0", alias="BACKEND_HOST")
        backend_port: int = Field(default=8000, alias="BACKEND_PORT")
        backend_url: str = Field(default="http://localhost:8000", alias="BACKEND_URL")

        # --- Phoenix tracing ---------------------------------------------
        phoenix_project_name: str = Field(
            default="llmops-rag-pipeline", alias="PHOENIX_PROJECT_NAME"
        )
        phoenix_collector_endpoint: str = Field(
            default="http://localhost:6006", alias="PHOENIX_COLLECTOR_ENDPOINT"
        )
        phoenix_ui_url: str = Field(
            default="http://localhost:6006", alias="PHOENIX_UI_URL"
        )
        phoenix_launch_local: bool = Field(
            default=True, alias="PHOENIX_LAUNCH_LOCAL"
        )

        # --- Derived absolute paths --------------------------------------
        @property
        def project_root(self) -> Path:
            return PROJECT_ROOT

        @property
        def data_path(self) -> Path:
            return _abs_path(self.data_dir)

        @property
        def upload_path(self) -> Path:
            return _abs_path(self.upload_dir)

        @property
        def chroma_path(self) -> Path:
            return _abs_path(self.chroma_dir)

        def ensure_directories(self) -> None:
            """Create all local storage directories if they do not yet exist."""
            for path in (self.data_path, self.upload_path, self.chroma_path):
                path.mkdir(parents=True, exist_ok=True)

        def validate_credentials(self) -> None:
            """Raise a clear error if the Gemini API key is missing/placeholder."""
            placeholders = {
                "your-google-gemini-api-key-here",
                "your_gemini_api_key_here",
            }
            if not self.google_api_key or self.google_api_key in placeholders:
                raise RuntimeError(
                    "GEMINI_API_KEY (or GOOGLE_API_KEY) is not set. Copy "
                    ".env.example to .env and add a valid Google Gemini API key "
                    "before starting the backend."
                )

else:  # pragma: no cover - fallback path when pydantic-settings is unavailable

    class Settings:  # type: ignore[no-redef]
        """Minimal stdlib fallback used only if pydantic-settings is missing."""

        def __init__(self) -> None:
            self.google_api_key: str = os.getenv("GOOGLE_API_KEY", "")
            self.llm_model: str = os.getenv("LLM_MODEL", "models/gemini-2.5-flash")
            self.embedding_model: str = os.getenv(
                "EMBEDDING_MODEL", "models/gemini-embedding-001"
            )
            self.chunk_size: int = int(os.getenv("CHUNK_SIZE", "512"))
            self.chunk_overlap: int = int(os.getenv("CHUNK_OVERLAP", "50"))
            self.top_k_retrieval: int = int(os.getenv("TOP_K_RETRIEVAL", "4"))
            self.embed_batch_size: int = int(os.getenv("EMBED_BATCH_SIZE", "16"))
            self.embed_batch_delay: float = float(
                os.getenv("EMBED_BATCH_DELAY", "1.0")
            )
            self.embed_max_retries: int = int(os.getenv("EMBED_MAX_RETRIES", "6"))
            self.embed_retry_base_delay: float = float(
                os.getenv("EMBED_RETRY_BASE_DELAY", "2.0")
            )
            self.embed_retry_max_delay: float = float(
                os.getenv("EMBED_RETRY_MAX_DELAY", "60.0")
            )
            self.data_dir: str = os.getenv("DATA_DIR", "data")
            self.upload_dir: str = os.getenv("UPLOAD_DIR", "data/uploads")
            self.chroma_dir: str = os.getenv("CHROMA_DIR", "data/chroma")
            self.chroma_collection: str = os.getenv("CHROMA_COLLECTION", "llmops_rag")
            self.backend_host: str = os.getenv("BACKEND_HOST", "0.0.0.0")
            self.backend_port: int = int(os.getenv("BACKEND_PORT", "8000"))
            self.backend_url: str = os.getenv("BACKEND_URL", "http://localhost:8000")
            self.phoenix_project_name: str = os.getenv(
                "PHOENIX_PROJECT_NAME", "llmops-rag-pipeline"
            )
            self.phoenix_collector_endpoint: str = os.getenv(
                "PHOENIX_COLLECTOR_ENDPOINT", "http://localhost:6006"
            )
            self.phoenix_ui_url: str = os.getenv(
                "PHOENIX_UI_URL", "http://localhost:6006"
            )
            self.phoenix_launch_local: bool = os.getenv(
                "PHOENIX_LAUNCH_LOCAL", "true"
            ).lower() in {"1", "true", "yes"}

        @property
        def project_root(self) -> Path:
            return PROJECT_ROOT

        @property
        def data_path(self) -> Path:
            return _abs_path(self.data_dir)

        @property
        def upload_path(self) -> Path:
            return _abs_path(self.upload_dir)

        @property
        def chroma_path(self) -> Path:
            return _abs_path(self.chroma_dir)

        def ensure_directories(self) -> None:
            for path in (self.data_path, self.upload_path, self.chroma_path):
                path.mkdir(parents=True, exist_ok=True)

        def validate_credentials(self) -> None:
            placeholders = {
                "your-google-gemini-api-key-here",
                "your_gemini_api_key_here",
            }
            if not self.google_api_key or self.google_api_key in placeholders:
                raise RuntimeError(
                    "GEMINI_API_KEY (or GOOGLE_API_KEY) is not set. Copy "
                    ".env.example to .env and add a valid Google Gemini API key "
                    "before starting the backend."
                )


@lru_cache(maxsize=1)
def get_settings() -> "Settings":
    """Return a cached :class:`Settings` instance (loaded once per process)."""
    settings = Settings()
    settings.ensure_directories()
    return settings


# Module-level singleton for convenient imports: ``from backend.config import settings``
settings: "Settings" = get_settings()
