from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def _normalize_model_id(model_name: str) -> str:
    cleaned = model_name.strip()
    if not cleaned:
        return cleaned
    if cleaned.startswith("models/"):
        return cleaned
    return f"models/{cleaned}"


def _resolve_env_aliases() -> None:
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY", "")
    if api_key:
        os.environ["GOOGLE_API_KEY"] = api_key
        os.environ["GEMINI_API_KEY"] = api_key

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

    if os.getenv("UPLOAD_DIRECTORY") and not os.getenv("UPLOAD_DIR"):
        os.environ["UPLOAD_DIR"] = os.getenv("UPLOAD_DIRECTORY", "")
    if os.getenv("CHROMA_DB_PATH") and not os.getenv("CHROMA_DIR"):
        os.environ["CHROMA_DIR"] = os.getenv("CHROMA_DB_PATH", "")
    os.environ.setdefault(
        "PHOENIX_WORKING_DIR",
        str((PROJECT_ROOT / "data" / "phoenix").resolve()),
    )


_resolve_env_aliases()


def _abs_path(raw: str) -> Path:
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate
    return candidate.resolve()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    google_api_key: str = Field(default="", alias="GOOGLE_API_KEY")
    llm_model: str = Field(default="models/gemini-2.5-flash", alias="LLM_MODEL")
    embedding_model: str = Field(
        default="models/gemini-embedding-001", alias="EMBEDDING_MODEL"
    )
    chunk_size: int = Field(default=512, alias="CHUNK_SIZE")
    chunk_overlap: int = Field(default=50, alias="CHUNK_OVERLAP")
    chunking_strategy: str = Field(default="sentence", alias="CHUNKING_STRATEGY")
    top_k_retrieval: int = Field(default=4, alias="TOP_K_RETRIEVAL")
    embed_batch_size: int = Field(default=16, alias="EMBED_BATCH_SIZE")
    embed_batch_delay: float = Field(default=1.0, alias="EMBED_BATCH_DELAY")
    embed_max_retries: int = Field(default=6, alias="EMBED_MAX_RETRIES")
    embed_retry_base_delay: float = Field(default=2.0, alias="EMBED_RETRY_BASE_DELAY")
    embed_retry_max_delay: float = Field(default=60.0, alias="EMBED_RETRY_MAX_DELAY")
    data_dir: str = Field(default="data", alias="DATA_DIR")
    upload_dir: str = Field(default="data/uploads", alias="UPLOAD_DIR")
    chroma_dir: str = Field(default="data/chroma", alias="CHROMA_DIR")
    backend_host: str = Field(default="0.0.0.0", alias="BACKEND_HOST")
    backend_port: int = Field(default=8000, alias="BACKEND_PORT")
    backend_url: str = Field(default="http://localhost:8000", alias="BACKEND_URL")
    phoenix_project_name: str = Field(
        default="llmops-rag-pipeline", alias="PHOENIX_PROJECT_NAME"
    )
    phoenix_collector_endpoint: str = Field(
        default="http://localhost:6006", alias="PHOENIX_COLLECTOR_ENDPOINT"
    )
    phoenix_ui_url: str = Field(default="http://localhost:6006", alias="PHOENIX_UI_URL")
    phoenix_launch_local: bool = Field(default=True, alias="PHOENIX_LAUNCH_LOCAL")
    database_url: str = Field(
        default="postgresql+asyncpg://llmops:llmops@localhost:5432/llmops",
        alias="DATABASE_URL",
    )
    database_ssl_verify: bool = Field(default=True, alias="DATABASE_SSL_VERIFY")
    default_user_email: str = Field(default="local@localhost", alias="DEFAULT_USER_EMAIL")
    default_user_display_name: str = Field(
        default="Local User", alias="DEFAULT_USER_DISPLAY_NAME"
    )
    supabase_url: str = Field(default="", alias="SUPABASE_URL")
    supabase_jwt_secret: str = Field(default="", alias="SUPABASE_JWT_SECRET")
    supabase_service_role_key: str = Field(default="", alias="SUPABASE_SERVICE_ROLE_KEY")
    auth_required: bool = Field(default=True, alias="AUTH_REQUIRED")
    max_upload_bytes: int = Field(default=20 * 1024 * 1024, alias="MAX_UPLOAD_BYTES")
    chat_history_limit: int = Field(default=10, alias="CHAT_HISTORY_LIMIT")
    allowed_upload_extensions: str = Field(
        default=".pdf,.txt,.md", alias="ALLOWED_UPLOAD_EXTENSIONS"
    )
    # Phase 1: Advanced ingestion & metadata
    ingestion_summary_max_chars: int = Field(
        default=500, alias="INGESTION_SUMMARY_MAX_CHARS"
    )
    # Phase 2: Query understanding, transformation, routing
    query_pipeline_enabled: bool = Field(default=True, alias="QUERY_PIPELINE_ENABLED")
    query_use_llm_understanding: bool = Field(
        default=False, alias="QUERY_USE_LLM_UNDERSTANDING"
    )
    query_use_hyde: bool = Field(default=False, alias="QUERY_USE_HYDE")
    query_multi_query_count: int = Field(default=3, alias="QUERY_MULTI_QUERY_COUNT")
    query_routing_enabled: bool = Field(default=True, alias="QUERY_ROUTING_ENABLED")
    query_routing_min_score: float = Field(default=0.15, alias="QUERY_ROUTING_MIN_SCORE")
    query_routing_max_documents: int = Field(
        default=3, alias="QUERY_ROUTING_MAX_DOCUMENTS"
    )
    # Phase 3: Hybrid retrieval & reranking
    hybrid_retrieval_enabled: bool = Field(default=True, alias="HYBRID_RETRIEVAL_ENABLED")
    hybrid_rrf_k: int = Field(default=60, alias="HYBRID_RRF_K")
    hybrid_candidate_multiplier: int = Field(
        default=3, alias="HYBRID_CANDIDATE_MULTIPLIER"
    )
    rerank_enabled: bool = Field(default=True, alias="RERANK_ENABLED")
    rerank_model: str = Field(default="ms-marco-TinyBERT-L-2-v2", alias="RERANK_MODEL")
    rerank_max_length: int = Field(default=512, alias="RERANK_MAX_LENGTH")
    # Phase 4: Context compression, prompt construction, validation
    generation_pipeline_enabled: bool = Field(
        default=True, alias="GENERATION_PIPELINE_ENABLED"
    )
    context_compression_enabled: bool = Field(
        default=True, alias="CONTEXT_COMPRESSION_ENABLED"
    )
    context_max_chars: int = Field(default=8000, alias="CONTEXT_MAX_CHARS")
    context_dedupe_threshold: float = Field(
        default=0.85, alias="CONTEXT_DEDUPE_THRESHOLD"
    )
    validation_enabled: bool = Field(default=True, alias="VALIDATION_ENABLED")
    validation_min_faithfulness: float = Field(
        default=0.35, alias="VALIDATION_MIN_FAITHFULNESS"
    )
    validation_min_relevance: float = Field(
        default=0.20, alias="VALIDATION_MIN_RELEVANCE"
    )
    validation_use_llm: bool = Field(default=False, alias="VALIDATION_USE_LLM")
    validation_fail_action: str = Field(
        default="disclaimer", alias="VALIDATION_FAIL_ACTION"
    )
    validation_min_sentence_grounding: float = Field(
        default=0.25, alias="VALIDATION_MIN_SENTENCE_GROUNDING"
    )
    # Ragas offline evaluation (API + CLI harness)
    evaluation_enabled: bool = Field(default=True, alias="EVALUATION_ENABLED")

    @property
    def data_path(self) -> Path:
        return _abs_path(self.data_dir)

    @property
    def upload_path(self) -> Path:
        return _abs_path(self.upload_dir)

    @property
    def chroma_path(self) -> Path:
        return _abs_path(self.chroma_dir)

    @property
    def allowed_extensions(self) -> set[str]:
        return {
            ext.strip().lower()
            for ext in self.allowed_upload_extensions.split(",")
            if ext.strip()
        }

    def user_chroma_collection(self, user_id: str) -> str:
        return f"user_{user_id}"

    def user_upload_path(self, user_id: str) -> Path:
        path = self.upload_path / user_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def ensure_directories(self) -> None:
        for path in (self.data_path, self.upload_path, self.chroma_path):
            path.mkdir(parents=True, exist_ok=True)

    @property
    def auth_enabled(self) -> bool:
        if not self.auth_required:
            return False
        return bool(self.supabase_url.strip()) or bool(self.supabase_jwt_secret.strip())

    def validate_credentials(self) -> None:
        placeholders = {
            "your-google-gemini-api-key-here",
            "your_gemini_api_key_here",
        }
        if not self.google_api_key or self.google_api_key in placeholders:
            raise RuntimeError(
                "GEMINI_API_KEY (or GOOGLE_API_KEY) is not set in .env."
            )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    instance = Settings()
    instance.ensure_directories()
    return instance


settings = get_settings()
