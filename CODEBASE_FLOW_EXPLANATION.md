# LLMOps RAG Pipeline — Complete Codebase Flow Explanation

> **Audience:** Beginners through senior engineers.  
> **Scope:** Every source file in this repository (excluding build artifacts: `target/`, `dist/`, `__pycache__/`, `.idea/`, compiled `.class` files).  
> **Primary backend:** FastAPI + LlamaIndex (the production path). A parallel Spring AI port lives in `spring-ai-backend/`.

---

## Table of Contents

1. [Overview & System Architecture](#1-overview--system-architecture)
2. [FastAPI Backend — Beginner's Guide](#2-fastapi-backend--beginners-guide)
3. [Per-File Breakdown: FastAPI Backend](#3-per-file-breakdown-fastapi-backend)
4. [Per-File Breakdown: Frontend (React)](#4-per-file-breakdown-frontend-react)
5. [Per-File Breakdown: Spring AI Backend (Java Port)](#5-per-file-breakdown-spring-ai-backend-java-port)
6. [Per-File Breakdown: Evaluation, Root & Config](#6-per-file-breakdown-evaluation-root--config)
7. [Flow A: Document Ingestion & Storage Lifecycle](#7-flow-a-document-ingestion--storage-lifecycle)
8. [Flow B: Query & RAG Generation Lifecycle](#8-flow-b-query--rag-generation-lifecycle)
9. [Environment & Deployment Configuration](#9-environment--deployment-configuration)

---

## 1. Overview & System Architecture

### What this application does

This is a **Retrieval-Augmented Generation (RAG)** application. Users upload documents (PDF, TXT, Markdown), ask questions in a chat UI, and the system:

1. **Ingests** documents → splits them into chunks → embeds them into **ChromaDB**
2. **Stores** metadata in **PostgreSQL** (users, threads, messages, documents)
3. **Retrieves** relevant chunks when a question arrives (hybrid BM25 + vector search)
4. **Generates** an answer with **Google Gemini** grounded in retrieved context
5. **Traces** everything in **Arize Phoenix** via OpenTelemetry

### Technology stack

| Layer | Technology | Role |
|-------|-----------|------|
| **API** | FastAPI + Uvicorn | HTTP endpoints, async request handling |
| **Auth** | Supabase JWT (PyJWT + JWKS) | User authentication (optional in dev) |
| **Database** | PostgreSQL + SQLAlchemy (async) + Alembic | Users, threads, messages, document metadata |
| **Vector store** | ChromaDB + LlamaIndex | Per-user embedding collections |
| **LLM / Embeddings** | Google Gemini via LlamaIndex | Answer generation + vector embeddings |
| **Retrieval** | rank-bm25 + FlashRank | Sparse BM25 + cross-encoder reranking |
| **Observability** | Arize Phoenix + OpenInference | Trace spans for ingest, query, LLM calls |
| **Frontend** | React + Vite + TanStack Query | Chat UI, document management, auth |
| **Evaluation** | Ragas (offline) | Faithfulness + answer relevance scoring |
| **Alt backend** | Spring Boot + Spring AI | Java port of the same RAG pipeline |

### 10-step Advanced RAG pipeline

```
Upload → [1 Ingestion] → [2 Metadata] → ChromaDB + PostgreSQL
                                              ↓
User question → [3 Understand] → [4 Transform] → [5 Route]
                      ↓
              [6 Hybrid retrieve] → [7 Rerank]
                      ↓
              [8 Compress] → [9 Prompt] → Gemini → [10 Validate] → Answer
```

| Step | Name | Module |
|------|------|--------|
| 1 | Ingestion | `backend/rag/ingestion/` |
| 2 | Metadata | `backend/rag/metadata/` |
| 3 | Query understanding | `backend/rag/query/understanding.py` |
| 4 | Query transformation | `backend/rag/query/transformation.py` |
| 5 | Query routing | `backend/rag/query/routing.py` |
| 6 | Hybrid retrieval | `backend/rag/retrieval/hybrid.py` |
| 7 | Reranking | `backend/rag/retrieval/reranker.py` |
| 8 | Context compression | `backend/rag/generation/compression.py` |
| 9 | Prompt construction | `backend/rag/generation/prompts.py` |
| 10 | Validation | `backend/rag/generation/validation.py` |

### Project directory tree (source files only)

```
llmops/
├── alembic.ini                          # Alembic CLI config
├── docker-compose.yml                   # Local full stack (Postgres + Phoenix + API + UI)
├── requirements.txt                     # Python dependencies
├── run.sh / stop.sh                     # Local dev scripts
├── .env.example                         # Environment variable template
├── README.md                            # Project overview
├── DOCKER.md                            # Docker deployment guide
├── backend_deep_dive.md                 # Spring backend deep dive
├── backend_deep_dive_fastapi.md         # FastAPI backend deep dive
│
├── backend/                             # ★ PRIMARY FastAPI backend
│   ├── main.py                          # App entry point
│   ├── config.py                        # Settings (env vars → Pydantic)
│   ├── rag_engine.py                    # RAG orchestrator (ingest + query)
│   ├── auth_jwt.py                      # Supabase JWT verification
│   ├── users.py                         # get_current_user dependency
│   ├── rate_limit.py                    # SlowAPI rate limiter
│   ├── instrumentation.py               # Phoenix / OpenTelemetry
│   ├── logging_config.py
│   ├── supabase_admin.py                # Account deletion via Supabase Admin API
│   ├── Dockerfile
│   ├── docker-entrypoint.sh
│   ├── routers/                         # HTTP route handlers
│   │   ├── threads.py                   # Chat threads + RAG query endpoint
│   │   ├── documents.py                 # Upload / list / delete documents
│   │   ├── account.py                   # Account deletion
│   │   └── evaluation.py                # Ragas offline eval (POST /evaluation/ragas/*)
│   ├── schemas/                         # Pydantic request/response models
│   ├── db/                              # SQLAlchemy models + Alembic migrations
│   └── rag/                             # 10-step RAG pipeline modules
│       ├── types.py                     # Shared dataclasses / enums
│       ├── ingestion/                   # Phase 1: load, validate, chunk
│       ├── metadata/                    # Phase 1: extract + enrich metadata
│       ├── query/                       # Phase 2: understand, transform, route
│       ├── retrieval/                   # Phase 3: hybrid + rerank
│       └── generation/                  # Phase 4: compress, prompt, validate
│
├── frontend/                            # React SPA
│   ├── src/
│   │   ├── api/                         # HTTP client + TypeScript types
│   │   ├── components/                  # UI components
│   │   ├── context/                     # React context (auth, app state)
│   │   ├── hooks/                       # Custom React hooks
│   │   ├── lib/                         # Utilities (auth, storage, theme)
│   │   └── pages/                       # Route pages
│   ├── Dockerfile
│   └── nginx.conf
│
├── evaluation/                          # Offline Ragas evaluation harness
│   ├── ragas_core.py                    # Shared Ragas scoring (API + CLI)
│   ├── eval_pipeline.py
│   └── test_dataset.json
│
└── spring-ai-backend/                   # Java/Spring AI parallel port
    ├── src/main/java/com/llmops/        # Controllers, services, RAG pipeline
    ├── src/main/resources/              # application.properties, Flyway SQL
    └── pom.xml
```

---

## 2. FastAPI Backend — Beginner's Guide

This section explains **how the FastAPI backend works** in plain language, as if you've never seen the codebase before.

### What is FastAPI?

FastAPI is a Python web framework. When a browser or frontend sends an HTTP request (like `POST /documents/upload`), FastAPI:

1. Receives the request
2. Runs any **dependencies** (like "who is the logged-in user?")
3. Calls your **route handler function**
4. Returns a JSON response

Think of it like a restaurant: the **router** is the menu, **dependencies** check your reservation (auth), and the **handler** cooks your order.

### How a request flows through the backend

```
HTTP Request
    ↓
main.py (FastAPI app + middleware: CORS, rate limiting)
    ↓
routers/*.py (route handler, e.g. upload_document)
    ↓
users.py → get_current_user() (JWT auth or default dev user)
    ↓
db/session.py → get_db() (PostgreSQL session, auto-commit)
    ↓
rag_engine.py (ingest or query orchestration)
    ↓
backend/rag/* (10-step pipeline modules)
    ↓
JSON Response back to client
```

### Key concepts for beginners

#### Routers (`backend/routers/`)

A **router** groups related endpoints. Example from `documents.py`:

- `GET /documents` — list your uploaded files
- `POST /documents/upload` — upload a new file
- `DELETE /documents/{id}` — delete a file

Each function is decorated with `@router.get(...)`, `@router.post(...)`, etc.

#### Dependencies (`Depends(...)`)

FastAPI **dependencies** are reusable functions injected into route handlers:

```python
async def upload_document(
    current_user: User = Depends(get_current_user),  # ← runs auth first
    db: AsyncSession = Depends(get_db),              # ← opens DB session
):
```

- `get_current_user` — reads the `Authorization: Bearer <token>` header, validates JWT, returns a `User` row
- `get_db` — opens an async PostgreSQL session; commits on success, rolls back on error

#### Settings (`backend/config.py`)

All environment variables (API keys, database URL, chunk size, etc.) are loaded into a single `Settings` object via Pydantic. Access anywhere with:

```python
from backend.config import settings
settings.google_api_key
settings.user_chroma_collection(user_id)  # → "user_<uuid>"
```

#### Database models (`backend/db/models.py`)

SQLAlchemy **ORM models** map Python classes to PostgreSQL tables:

| Model | Table | Purpose |
|-------|-------|---------|
| `User` | `users` | Account identity |
| `Thread` | `threads` | Chat conversation |
| `Message` | `messages` | Individual chat messages |
| `Document` | `documents` | Uploaded file metadata |

#### RAG Engine (`backend/rag_engine.py`)

The **brain** of the backend. Two main public methods:

| Method | What it does |
|--------|-------------|
| `ingest_file(path, user_id, force=False)` | Load file → hash → dedup check → chunk → embed → store in Chroma |
| `query(question, top_k, user_id, document_filenames)` | Run full 10-step RAG pipeline → return answer + contexts |

It maintains **per-user Chroma collections** (`user_{uuid}`) and in-memory index caches.

#### Multi-tenant isolation (per-user, not global)

Every user gets:

- Their own upload folder: `data/uploads/{user_id}/`
- Their own Chroma collection: `user_{user_id}`
- PostgreSQL rows filtered by `user_id`
- Chunk metadata stamped with `user_id` for defense-in-depth at query time

Two users uploading the same PDF get **independent copies** — no shared vectors.

#### SHA-256 deduplication (within one user only)

Before embedding, the engine computes a SHA-256 hash of file bytes and checks the user's Chroma collection:

| Situation | Status | Behavior |
|-----------|--------|----------|
| Same filename, same hash | `unchanged` | Skip re-embedding |
| Same filename, new content | `reindexed` | Delete old chunks, re-embed |
| New filename, same content | `duplicate` | Held until `force=true` |
| Brand new | `indexed` | Normal ingest |

---

## 3. Per-File Breakdown: FastAPI Backend

---

### 3.1 Application Entry & Infrastructure

#### `backend/main.py`

- **Primary Purpose:** Creates the FastAPI application, registers routers, middleware, lifespan hooks, and the `/health` endpoint.
- **Key Functions:**
  - `lifespan(app)` — async context manager run at startup/shutdown: enables Phoenix tracing, verifies PostgreSQL, creates default dev user, warms up RAG engine.
  - `root()` — `GET /` returns service name, version, docs URL.
  - `health()` — `GET /health` returns DB status, RAG engine status, Phoenix tracing status.
  - `database_exception_handler()` — catches DB connection errors → HTTP 503.
- **Dependencies:** `settings`, `database_health`, `ensure_tracing`, `get_rag_engine`, all routers, `ensure_default_user`.
- **Pipeline Stage:** Application Bootstrap, Observability.

#### `backend/config.py`

- **Primary Purpose:** Central configuration loaded from `.env` via Pydantic Settings. All env var aliases (e.g. `GEMINI_API_KEY` → `google_api_key`) are normalized here.
- **Key Classes:**
  - `Settings(BaseSettings)` — holds ~50 config fields (models, chunking, retrieval, validation, auth, paths).
  - `user_chroma_collection(user_id: str) -> str` — returns `"user_{user_id}"`.
  - `user_upload_path(user_id: str) -> Path` — returns `data/uploads/{user_id}/`.
  - `validate_credentials()` — raises if Gemini API key missing.
  - `get_settings()` — `@lru_cache` singleton factory.
- **Dependencies:** Used by virtually every backend module.
- **Pipeline Stage:** Configuration (all stages).

#### `backend/logging_config.py`

- **Primary Purpose:** Configures Python logging levels; quiets noisy libraries (uvicorn, chromadb, llama_index).
- **Key Functions:** `setup_logging()` — called once in `main.py`.
- **Pipeline Stage:** Observability.

#### `backend/rate_limit.py`

- **Primary Purpose:** Creates a SlowAPI `Limiter` keyed by client IP address.
- **Key Objects:** `limiter = Limiter(key_func=get_remote_address)`.
- **Used by:** `documents.py` (5 uploads/min), `threads.py` (30 messages/min).
- **Pipeline Stage:** Auth & Security (rate limiting).

#### `backend/instrumentation.py`

- **Primary Purpose:** Wires Arize Phoenix OpenTelemetry tracing and LlamaIndex auto-instrumentation.
- **Key Functions:**
  - `ensure_tracing()` — launches embedded Phoenix (optional) or connects to external collector; registers OTEL TracerProvider; instruments LlamaIndex.
  - `get_tracer(name="llmops")` — returns OTEL tracer for manual spans.
  - `annotate_openinference_span(span, kind, input_value, output_value)` — sets Phoenix-visible Input/Output columns.
  - `attach_current_otel_context(fn)` — preserves OTEL context across `asyncio.to_thread` boundaries.
  - `tracing_status()` — dict for `/health` endpoint.
- **Pipeline Stage:** Observability.

#### `backend/__init__.py`

- **Primary Purpose:** Marks `backend` as a Python package (empty).

---

### 3.2 Authentication & User Management

#### `backend/auth_jwt.py`

- **Primary Purpose:** Validates Supabase-issued JWT access tokens (ES256 via JWKS or legacy HS256).
- **Key Functions:**
  - `verify_supabase_access_token(token: str) -> dict` — decodes JWT, validates `sub` + `exp`, returns payload dict.
  - `_verify_hs256(token)` — legacy symmetric secret verification.
  - `_verify_jwks(token, algorithms)` — fetches signing key from `{SUPABASE_URL}/auth/v1/.well-known/jwks.json`.
- **Dependencies:** `settings.supabase_url`, `settings.supabase_jwt_secret`, PyJWT.
- **Pipeline Stage:** Auth & Security.

#### `backend/users.py`

- **Primary Purpose:** FastAPI dependency that resolves the current authenticated user from JWT or creates a default dev user.
- **Key Functions:**
  - `get_current_user(db, authorization) -> User` — main FastAPI dependency used by all protected routes.
  - `_get_or_create_supabase_user(db, supabase_user_id, email, display_name)` — upserts User row linked to Supabase.
  - `_get_or_create_default_user(db)` — used when `AUTH_REQUIRED=false`.
  - `ensure_default_user()` — called at startup in dev mode.
- **Dependencies:** `auth_jwt.verify_supabase_access_token`, `db.models.User`, `settings`.
- **Pipeline Stage:** Auth & Security, Multi-tenant Isolation.

#### `backend/supabase_admin.py`

- **Primary Purpose:** Deletes a user from Supabase Auth via the Admin REST API (requires service role key).
- **Key Functions:** `delete_supabase_auth_user(supabase_user_id: str) -> None`.
- **Called by:** `routers/account.py` during account deletion.
- **Pipeline Stage:** Auth & Security.

---

### 3.3 HTTP Routers (API Endpoints)

#### `backend/routers/documents.py`

- **Primary Purpose:** Document upload, listing, and deletion endpoints.
- **Key Functions:**
  - `list_documents(current_user, db) -> DocumentsListResponse` — `GET /documents`; filters by `user_id`.
  - `upload_document(request, file, force, current_user, db)` — `POST /documents/upload`:
    1. Validates file extension and size
    2. Saves to `data/uploads/{user_id}/{filename}`
    3. Calls `get_rag_engine().ingest_file()` in a thread pool
    4. Creates/updates `Document` row in PostgreSQL
  - `delete_document(document_id, current_user, db)` — `DELETE /documents/{id}`; removes vectors, file, DB row.
  - `_validate_upload(file) -> str` — checks extension against `settings.allowed_extensions`.
  - `_doc_response(doc) -> DocumentResponse` — maps ORM → Pydantic.
- **Dependencies:** `get_current_user`, `get_db`, `get_rag_engine`, `settings`, instrumentation spans.
- **Pipeline Stage:** SHA-256 Ingestion, Multi-tenant Isolation.

#### `backend/routers/threads.py`

- **Primary Purpose:** Chat thread CRUD and the main RAG query endpoint.
- **Key Functions:**
  - `list_threads`, `create_thread`, `update_thread`, `delete_thread` — standard CRUD on `Thread` model.
  - `list_messages(thread_id)` — returns messages ordered by `created_at`.
  - `send_message(request, thread_id, payload, current_user, db)` — **the RAG query endpoint** (`POST /threads/{id}/messages`):
    1. Loads chat history (if `use_history=true`)
    2. Resolves optional `document_ids` → filenames
    3. Calls `get_rag_engine().query()` in thread pool
    4. Saves user + assistant `Message` rows
    5. Returns answer, contexts, `query_trace`, `validation`
  - `_build_history_prompt(history, question) -> str` — prepends prior conversation to the RAG question.
  - `_get_owned_thread(thread_id, user, db) -> Thread` — ownership check.
- **Dependencies:** `get_rag_engine`, `get_current_user`, `get_db`, instrumentation.
- **Pipeline Stage:** Query & RAG Generation (HTTP entry point).

#### `backend/routers/account.py`

- **Primary Purpose:** Account deletion — removes user from PostgreSQL, Supabase Auth, disk files, and Chroma collection.
- **Key Functions:** `delete_account(current_user, db) -> None` — `DELETE /account`.
- **Pipeline Stage:** Auth & Security, Multi-tenant Isolation.

#### `backend/routers/evaluation.py`

- **Primary Purpose:** Ragas offline evaluation via HTTP — runs the RAG pipeline on a dataset or single question, scores with Faithfulness + Answer Relevance, returns hallucination risk summary.
- **Key Endpoints:**
  - `POST /evaluation/ragas/run` — evaluate seed or custom dataset (rate limit 3/hour).
  - `POST /evaluation/ragas/score` — score one sample, optionally `run_rag=true` (rate limit 20/hour).
- **Dependencies:** `evaluation.ragas_core`, `get_rag_engine`, `get_current_user`, gated by `EVALUATION_ENABLED`.
- **Pipeline Stage:** Offline Evaluation (Ragas).

#### `backend/routers/__init__.py`

- **Primary Purpose:** Package marker (empty).

---

### 3.4 Pydantic Schemas (Request/Response Models)

#### `backend/schemas/documents.py`

- **Primary Purpose:** Pydantic models for document API responses.
- **Key Classes:** `DocumentMetadataResponse`, `DocumentResponse`, `DocumentsListResponse`.
- **Pipeline Stage:** API Contract.

#### `backend/schemas/threads.py`

- **Primary Purpose:** Pydantic models for thread/message API.
- **Key Classes:**
  - `ThreadCreate`, `ThreadUpdate`, `ThreadResponse`
  - `MessageCreate` — fields: `content`, `top_k`, `use_history`, `document_ids`
  - `MessageCreateResponse` — includes `query_trace` and `validation` dicts
- **Pipeline Stage:** API Contract.

#### `backend/schemas/evaluation.py`

- **Primary Purpose:** Pydantic models for Ragas evaluation API.
- **Key Classes:** `RagasRunRequest`, `RagasRunResponse`, `RagasScoreRequest`, `RagasScoreResponse`, `HallucinationSummary`.
- **Pipeline Stage:** API Contract, Offline Evaluation.

#### `backend/schemas/health.py`

- **Primary Purpose:** `HealthResponse` model for `GET /health`.
- **Pipeline Stage:** Observability.

#### `backend/schemas/__init__.py`

- **Primary Purpose:** Package marker (empty).

---

### 3.5 Database Layer

#### `backend/db/models.py`

- **Primary Purpose:** SQLAlchemy ORM models mapping to PostgreSQL tables.
- **Key Classes:**
  - `User` — `id (UUID PK)`, `email`, `supabase_user_id`, `hashed_password`, `display_name`, `is_active`
  - `Thread` — `id`, `user_id (FK)`, `title`, `is_shared`, `created_at`, `updated_at`
  - `Message` — `id`, `thread_id (FK)`, `user_id (FK nullable)`, `role`, `content`, `contexts (JSONB)`
  - `Document` — `id`, `user_id (FK)`, `filename`, `storage_path`, `chroma_collection`, `chunk_count`, `document_metadata (JSONB)`
- **Pipeline Stage:** Persistence, Multi-tenant Isolation.

#### `backend/db/session.py`

- **Primary Purpose:** Async SQLAlchemy engine, session factory, and FastAPI `get_db` dependency.
- **Key Functions:**
  - `get_db_engine() -> AsyncEngine` — creates async engine with SSL support for Supabase/Neon.
  - `get_db() -> AsyncIterator[AsyncSession]` — yields session, auto-commits on success.
  - `prepare_database_url(raw_url)` — strips `sslmode` query param, configures SSL context.
  - `verify_database()` / `database_health()` — connectivity checks for `/health`.
- **Pipeline Stage:** Persistence.

#### `backend/db/base.py`

- **Primary Purpose:** Declares `Base = declarative_base()` used by all ORM models.
- **Pipeline Stage:** Persistence.

#### `backend/db/__init__.py`

- **Primary Purpose:** Package marker (empty).

#### `backend/db/certs/supabase-prod-ca-2021.pem`

- **Primary Purpose:** Supabase pooler TLS root CA certificate bundled for SSL verification.
- **Pipeline Stage:** Persistence (SSL).

---

### 3.6 Alembic Migrations

#### `backend/db/migrations/env.py`

- **Primary Purpose:** Alembic environment config — runs migrations against async PostgreSQL engine.
- **Key Functions:** `run_migrations_online()`, `run_async_migrations()`, `run_migrations_offline()`.
- **Dependencies:** `backend.db.base.Base.metadata`, `settings.database_url`.

#### `backend/db/migrations/versions/001_initial_phase2_schema.py`

- **Primary Purpose:** Creates `users`, `threads`, `messages`, `documents` tables with indexes and FK constraints.
- **Revision:** `001` (initial).

#### `backend/db/migrations/versions/002_supabase_user_id.py`

- **Primary Purpose:** Adds `supabase_user_id VARCHAR(36)` column + unique index to `users`.
- **Revision:** `002`.

#### `backend/db/migrations/versions/003_document_metadata.py`

- **Primary Purpose:** Adds `document_metadata JSONB` column to `documents` for Phase 1 ingestion metadata.
- **Revision:** `003`.

#### `backend/db/migrations/__init__.py` / `script.py.mako`

- **Primary Purpose:** Package marker and Alembic migration template.

---

### 3.7 RAG Engine Orchestrator

#### `backend/rag_engine.py`

- **Primary Purpose:** Central orchestrator for document ingestion and RAG querying. Manages per-user Chroma indexes, embedding, and the full 10-step pipeline.
- **Key Classes:**
  - `RAGEngine` — singleton orchestrator with thread-safe per-user index cache.
- **Key Methods:**
  - `warmup()` — validates API credentials, ensures data directories exist.
  - `initialize(user_id)` — creates/gets Chroma collection `user_{user_id}`, builds LlamaIndex `VectorStoreIndex`.
  - `ingest_file(file_path, user_id, force=False) -> dict` — public ingest API with OTEL span.
  - `_ingest_file_locked(path, user_id, force)` — core ingest logic:
    1. Compute SHA-256 hash
    2. Read index signature from Chroma (name→hash, hash→names maps)
    3. Return `unchanged` / `duplicate` / proceed to ingest
    4. Run `IngestionPipeline.run()`
    5. Delete old chunks if replacing same filename
    6. `_insert_nodes_resilient()` with batch embedding + retry
  - `query(question, top_k, user_id, document_filenames) -> dict` — public query API.
  - `_query_locked(...)` — runs QueryPipeline → RetrievalPipeline → GenerationPipeline → LLM synthesis → validation.
  - `_index_signature(chroma_collection)` — builds dedup maps from Chroma metadata.
  - `_delete_nodes_for_file(chroma_collection, file_name)` — deletes chunks by filename.
  - `delete_document(filename, user_id)` — removes vectors for one file.
  - `purge_user(user_id)` — deletes entire Chroma collection.
  - `_insert_nodes_resilient(nodes, index)` — batched embedding with exponential backoff on rate limits.
  - `_retry_with_backoff(fn, what)` — generic retry helper for Gemini rate limits.
- **Dependencies:** All `backend/rag/*` pipeline modules, ChromaDB, LlamaIndex, Gemini.
- **Pipeline Stage:** Orchestration (all stages).

#### `backend/rag/__init__.py`

- **Primary Purpose:** Package marker (empty).

#### `backend/rag/types.py`

- **Primary Purpose:** Shared dataclasses and enums used across all RAG pipeline stages.
- **Key Types:**
  - `QueryIntent` (enum) — `FACTUAL`, `SUMMARIZATION`, `COMPARISON`, `DEFINITION`, `LIST`, `GENERAL`, `CHITCHAT`, `OUT_OF_SCOPE`
  - `LoadedPage`, `LoadedDocument` — ingestion loader output
  - `ChunkMetadata` — per-chunk metadata stamped into Chroma (`file_name`, `content_hash`, `user_id`, etc.)
  - `DocumentMetadata` — document-level metadata (title, summary, keywords)
  - `DocumentCatalogEntry` — used for query routing
  - `QueryUnderstanding`, `QueryTransformation`, `RouteDecision`, `QueryPipelineResult`
- **Pipeline Stage:** Shared Types (all stages).

---

### 3.8 Phase 1: Ingestion (`backend/rag/ingestion/`)

#### `backend/rag/ingestion/loader.py`

- **Primary Purpose:** Loads PDF/TXT/MD files into normalized `LoadedDocument` objects; computes SHA-256 content hash.
- **Key Functions:**
  - `compute_content_hash(path: Path) -> str` — streamed SHA-256 hex digest of raw file bytes.
  - `load_document(path, content_hash=None) -> LoadedDocument` — dispatches to PDF (PyMuPDF), Markdown (heading split), or text loader.
  - `to_llamaindex_documents(loaded) -> list[Document]` — converts pages to LlamaIndex Document objects.
  - `_load_pdf_pages`, `_load_markdown_pages`, `_load_text_pages` — format-specific loaders.
- **Pipeline Stage:** SHA-256 Ingestion, Document Loading.

#### `backend/rag/ingestion/validator.py`

- **Primary Purpose:** Detects garbled/unreadable extracted text (scanned PDFs, encrypted files).
- **Key Functions:**
  - `looks_like_garbage(text) -> bool` — heuristics on space ratio, ASCII letter ratio.
  - `validate_loaded_document(loaded) -> None` — raises `ValueError` if text is garbage.
- **Pipeline Stage:** Ingestion Validation.

#### `backend/rag/ingestion/chunking.py`

- **Primary Purpose:** Splits loaded documents into chunks using configurable strategies.
- **Key Functions:**
  - `build_node_parser() -> NodeParser` — returns `SentenceSplitter`, `HierarchicalNodeParser`, or `TokenTextSplitter` based on `settings.chunking_strategy`.
  - `chunk_documents(documents, loaded) -> list[Node]` — splits into nodes, stamps `file_name`, `content_hash`, `chunking_strategy` metadata.
- **Pipeline Stage:** Chunking.

#### `backend/rag/ingestion/pipeline.py`

- **Primary Purpose:** Orchestrates Phase 1: load → validate → extract metadata → chunk → enrich.
- **Key Classes:**
  - `IngestionPipeline` — `run(file_path, user_id, content_hash=None) -> IngestionResult`
  - `IngestionResult` — dataclass with `nodes`, `loaded`, `document_metadata`, `content_hash`
- **Pipeline Stage:** Ingestion Orchestration.

#### `backend/rag/ingestion/__init__.py`

- **Primary Purpose:** Re-exports `compute_content_hash`, `load_document`, `IngestionPipeline`.

---

### 3.9 Phase 1: Metadata (`backend/rag/metadata/`)

#### `backend/rag/metadata/extractor.py`

- **Primary Purpose:** Extracts document-level metadata: title, summary, keywords, page/word counts.
- **Key Functions:** `extract_document_metadata(loaded: LoadedDocument) -> DocumentMetadata` — rule-based title detection, keyword extraction via token frequency, summary truncation.
- **Pipeline Stage:** Metadata Extraction.

#### `backend/rag/metadata/enricher.py`

- **Primary Purpose:** Stamps rich metadata onto every chunk node before vector indexing.
- **Key Functions:** `enrich_nodes(nodes, doc_meta, user_id) -> list` — creates `ChunkMetadata` per node including `user_id`, `content_hash`, `chunk_index`, `document_title`, `keywords`.
- **Pipeline Stage:** Metadata Enrichment, Multi-tenant Isolation.

#### `backend/rag/metadata/schema.py`

- **Primary Purpose:** Defines required/optional metadata field names for Chroma storage validation.
- **Pipeline Stage:** Metadata Schema.

#### `backend/rag/metadata/__init__.py`

- **Primary Purpose:** Package marker (empty).

---

### 3.10 Phase 2: Query Pipeline (`backend/rag/query/`)

#### `backend/rag/query/understanding.py`

- **Primary Purpose:** Step 3 — classifies query intent and extracts keywords/entities using rule-based patterns (optional LLM mode via `QUERY_USE_LLM_UNDERSTANDING`).
- **Key Functions:** `understand_query(query: str) -> QueryUnderstanding` — returns intent, keywords, entities, `requires_broad_search`, `skips_retrieval` flag for chitchat/out-of-scope.
- **Pipeline Stage:** Query Understanding.

#### `backend/rag/query/transformation.py`

- **Primary Purpose:** Step 4 — generates multiple retrieval query variants from the understood question.
- **Key Functions:**
  - `transform_query(understanding) -> QueryTransformation` — produces original query + keyword variant + intent-specific rephrase; optionally adds HyDE passage (`QUERY_USE_HYDE`).
  - `_generate_hyde_passage(understanding) -> str | None` — LLM-generated hypothetical document passage for embedding-based retrieval.
- **Pipeline Stage:** Query Transformation, HyDE.

#### `backend/rag/query/routing.py`

- **Primary Purpose:** Step 5 — selects target documents/sections based on metadata keyword overlap scoring.
- **Key Functions:**
  - `route_query(understanding, catalog, user_selected_filenames) -> RouteDecision` — scores documents by title/keyword/filename/section overlap; respects user-selected document scope.
  - `_score_document(entry, query_tokens, entities) -> float` — weighted overlap scoring.
- **Pipeline Stage:** Query Routing.

#### `backend/rag/query/catalog.py`

- **Primary Purpose:** Builds a document catalog from Chroma chunk metadata for routing decisions.
- **Key Functions:** `build_catalog_from_chroma(chroma_collection) -> list[DocumentCatalogEntry]` — aggregates unique files with titles, keywords, section titles.
- **Pipeline Stage:** Query Routing.

#### `backend/rag/query/filters.py`

- **Primary Purpose:** Builds LlamaIndex `MetadataFilters` combining tenant (`user_id`), filename, and section filters.
- **Key Functions:** `build_metadata_filters(filenames, sections, user_id) -> MetadataFilters | None` — AND-combines filter groups for defense-in-depth tenant isolation.
- **Pipeline Stage:** Multi-tenant Isolation, Query Routing.

#### `backend/rag/query/pipeline.py`

- **Primary Purpose:** Orchestrates Steps 3–5: understand → transform → route.
- **Key Classes:** `QueryPipeline.run(question, chroma_collection, user_selected_filenames) -> QueryPipelineResult`.
- **Pipeline Stage:** Query Pipeline Orchestration.

#### `backend/rag/query/__init__.py`

- **Primary Purpose:** Package marker (empty).

---

### 3.11 Phase 3: Retrieval (`backend/rag/retrieval/`)

#### `backend/rag/retrieval/hybrid.py`

- **Primary Purpose:** Step 6 — hybrid dense (Chroma vector) + sparse (BM25) retrieval fused with RRF.
- **Key Classes:**
  - `HybridRetriever` — manages per-user BM25 cache; `retrieve_multi_query(index, chroma_collection, user_id, queries, top_k, filters)`.
  - `hybrid_retrieve(index, bm25_index, query, top_k, filters)` — runs vector + BM25, fuses with RRF if BM25 returns results.
- **Pipeline Stage:** Hybrid Retrieval.

#### `backend/rag/retrieval/bm25.py`

- **Primary Purpose:** In-memory BM25 sparse index backed by `rank-bm25` library.
- **Key Classes:**
  - `BM25Index` — `rebuild(chroma_collection)`, `retrieve(query, top_k, filenames, sections, user_id)`.
  - `BM25Cache` — per-user cache with invalidation on ingest/delete.
- **Pipeline Stage:** BM25 Sparse Retrieval.

#### `backend/rag/retrieval/fusion.py`

- **Primary Purpose:** Reciprocal Rank Fusion (RRF) to merge multiple ranked result lists.
- **Key Functions:**
  - `reciprocal_rank_fusion(result_lists, rrf_k) -> list[NodeWithScore]` — standard RRF scoring.
  - `merge_query_results(per_query_results, top_k) -> list` — fuses multi-query results.
- **Pipeline Stage:** RRF Scoring.

#### `backend/rag/retrieval/reranker.py`

- **Primary Purpose:** Step 7 — FlashRank cross-encoder reranking of candidate chunks.
- **Key Functions:** `rerank_nodes(query, nodes, top_k) -> tuple[list, dict]` — loads FlashRank model, reranks passages, returns top_k with trace metadata.
- **Pipeline Stage:** FlashRank Reranking.

#### `backend/rag/retrieval/nodes.py`

- **Primary Purpose:** Loads LlamaIndex TextNodes from Chroma for BM25/reranking; metadata filter matching.
- **Key Functions:**
  - `load_nodes_from_chroma(chroma_collection, filenames, sections, user_id) -> list[TextNode]`
  - `_matches_metadata_filter(metadata, filenames, sections, user_ids) -> bool`
  - `parse_filter_targets(filters) -> tuple[filenames, sections, tenant_user_id]`
- **Pipeline Stage:** Multi-tenant Isolation, BM25.

#### `backend/rag/retrieval/pipeline.py`

- **Primary Purpose:** Orchestrates Steps 6–7: hybrid retrieval + reranking.
- **Key Classes:** `RetrievalPipeline.retrieve(index, chroma_collection, user_id, queries, original_query, top_k, filters) -> RetrievalResult`.
- **Pipeline Stage:** Retrieval Orchestration.

#### `backend/rag/retrieval/__init__.py`

- **Primary Purpose:** Package marker (empty).

---

### 3.12 Phase 4: Generation (`backend/rag/generation/`)

#### `backend/rag/generation/compression.py`

- **Primary Purpose:** Step 8 — deduplicates near-duplicate chunks (Jaccard overlap) and extractively compresses sentences by query relevance.
- **Key Functions:** `compress_nodes(source_nodes, question) -> tuple[list, dict]` — returns compressed nodes + trace dict.
- **Pipeline Stage:** Context Compression.

#### `backend/rag/generation/prompts.py`

- **Primary Purpose:** Step 9 — intent-aware prompt template construction for Gemini synthesis.
- **Key Functions:**
  - `build_prompt_template(intent) -> PromptTemplate` — selects instruction text per `QueryIntent`.
  - `build_prompt_metadata(intent) -> dict` — trace metadata about template used.
  - `non_rag_reply(intent) -> str` — canned replies for chitchat/out-of-scope (skips LLM call).
- **Pipeline Stage:** Prompt Construction.

#### `backend/rag/generation/validation.py`

- **Primary Purpose:** Step 10 — heuristic faithfulness/relevance validation with optional LLM judge.
- **Key Classes:** `ValidationResult` — `passed`, `faithfulness_score`, `relevance_score`, `action_taken`.
- **Key Functions:**
  - `validate_response(question, answer, contexts) -> ValidationResult`
  - `apply_validation_policy(answer, validation) -> tuple[str, str]` — appends disclaimer if validation fails.
  - `record_validation_span(validation)` — OTEL span attributes for Phoenix.
- **Pipeline Stage:** Response Validation.

#### `backend/rag/generation/pipeline.py`

- **Primary Purpose:** Orchestrates Steps 8–10: compress → prompt → validate.
- **Key Classes:**
  - `GenerationPipeline.prepare(question, source_nodes, intent) -> GenerationPrepareResult`
  - `GenerationPipeline.finalize(question, answer, contexts) -> tuple[str, ValidationResult]`
- **Pipeline Stage:** Generation Orchestration.

#### `backend/rag/generation/__init__.py`

- **Primary Purpose:** Package marker (empty).

---

### 3.13 Docker & Entrypoint

#### `backend/Dockerfile`

- **Primary Purpose:** Builds exclusive FastAPI backend image from repo root context.
- **Stages:** Python 3.12-slim → install requirements → copy backend + alembic → non-root `appuser` → healthcheck on `/health`.
- **Pipeline Stage:** Deployment.

#### `backend/docker-entrypoint.sh`

- **Primary Purpose:** Container startup script: waits for PostgreSQL → runs `alembic upgrade head` → exec Uvicorn.
- **Pipeline Stage:** Deployment.

## 4. Per-File Breakdown: Frontend (React)

The frontend is a React SPA (Single Page Application) built with Vite. It talks to the FastAPI backend over HTTP and handles Supabase authentication in the browser.

---

### 4.1 Entry & Configuration

#### `frontend/index.html`

- **Primary Purpose:** HTML shell; mounts React app at `#root`.
- **Pipeline Stage:** Frontend Bootstrap.

#### `frontend/src/main.tsx`

- **Primary Purpose:** React entry point — creates root, applies saved theme, wraps app in `QueryClientProvider`.
- **Key Objects:** `QueryClient` with 5s stale time.
- **Dependencies:** `App`, `storage`, `theme`, `index.css`.
- **Pipeline Stage:** Frontend Bootstrap.

#### `frontend/src/App.tsx`

- **Primary Purpose:** Top-level router configuration with auth-protected and guest routes.
- **Routes:** `/login`, `/signup`, `/forgot-password`, `/reset-password` (guest); `/` (chat), `/documents` (protected).
- **Dependencies:** `AuthProvider`, `AppProvider`, route pages, auth guards.
- **Pipeline Stage:** Frontend Routing.

#### `frontend/vite.config.ts`

- **Primary Purpose:** Vite dev server config; proxies `/api` → FastAPI backend URL.
- **Pipeline Stage:** Development Configuration.

#### `frontend/package.json`

- **Primary Purpose:** NPM dependencies: React, React Router, TanStack Query, Supabase JS client.
- **Pipeline Stage:** Build Configuration.

#### `frontend/tsconfig.json` / `tsconfig.app.json` / `tsconfig.node.json`

- **Primary Purpose:** TypeScript compiler configuration for app and Node tooling.
- **Pipeline Stage:** Build Configuration.

#### `frontend/src/vite-env.d.ts`

- **Primary Purpose:** TypeScript declarations for Vite `import.meta.env` variables.
- **Pipeline Stage:** Build Configuration.

#### `frontend/src/styles/index.css`

- **Primary Purpose:** Global CSS variables, dark/light theme tokens, layout styles.
- **Pipeline Stage:** UI Styling.

#### `frontend/nginx.conf`

- **Primary Purpose:** Nginx config for production Docker image — serves static SPA with fallback to `index.html`.
- **Pipeline Stage:** Deployment.

#### `frontend/Dockerfile`

- **Primary Purpose:** Multi-stage build: Node 22 builds SPA → Nginx serves static files. Bakes `VITE_BACKEND_URL` and Supabase keys at build time.
- **Pipeline Stage:** Deployment.

#### `frontend/.gitignore` / `frontend/.dockerignore`

- **Primary Purpose:** Ignore `node_modules`, `dist` from git/Docker context.
- **Pipeline Stage:** Build Configuration.

---

### 4.2 API Client Layer

#### `frontend/src/api/client.ts`

- **Primary Purpose:** Typed HTTP client for all backend API calls.
- **Key Functions:**
  - `request<T>(path, init, timeoutMs)` — generic fetch wrapper with JWT auth header, timeout, error handling.
  - `api.health()`, `api.listThreads()`, `api.createThread()`, `api.sendMessage()`, `api.uploadDocument()`, etc.
- **Dependencies:** `apiAuth.getApiAccessToken`, `api/types`.
- **Pipeline Stage:** API Client.

#### `frontend/src/api/types.ts`

- **Primary Purpose:** TypeScript interfaces matching backend Pydantic schemas.
- **Key Types:** `Thread`, `Message`, `MessageCreateResponse`, `Document`, `DocumentsListResponse`, `HealthResponse`, `UploadResponse`.
- **Pipeline Stage:** API Contract.

#### `frontend/src/lib/apiAuth.ts`

- **Primary Purpose:** In-memory store for the current Supabase access token used in API requests.
- **Key Functions:** `setApiAccessToken(token)`, `getApiAccessToken()`.
- **Pipeline Stage:** Auth Client.

#### `frontend/src/lib/supabase.ts`

- **Primary Purpose:** Creates Supabase JS client from `VITE_SUPABASE_URL` + `VITE_SUPABASE_ANON_KEY`.
- **Key Exports:** `authEnabled`, `getSupabase()`.
- **Pipeline Stage:** Auth Client.

---

### 4.3 Context & State

#### `frontend/src/context/AuthContext.tsx`

- **Primary Purpose:** React context providing authentication state and actions across the app.
- **Key Exports:** `AuthProvider`, `useAuth()` — exposes `signIn`, `signUp`, `signOut`, `resetPassword`, `updatePassword`, `session`, `user`.
- **Dependencies:** Supabase client, `apiAuth`, `storage`, `userProfile`.
- **Pipeline Stage:** Auth Client.

#### `frontend/src/context/AppContext.tsx`

- **Primary Purpose:** Global app state: theme mode, settings dialog, toast messages, sidebar state.
- **Key Exports:** `AppProvider`, `useApp()`.
- **Pipeline Stage:** UI State.

---

### 4.4 Custom Hooks

#### `frontend/src/hooks/useThreads.ts`

- **Primary Purpose:** Manages chat thread list, creation, deletion, pinning, and message sending with TanStack Query cache.
- **Key Exports:** `useThreads()` — returns threads, active thread, sendMessage, createThread, etc.
- **Pipeline Stage:** Chat UI Logic.

#### `frontend/src/hooks/useBackendHealth.ts`

- **Primary Purpose:** Polls `GET /health` to show backend online/starting/offline status banner.
- **Key Exports:** `useBackendHealth()` → `{ status, phoenixUrl }`.
- **Pipeline Stage:** Health Monitoring.

#### `frontend/src/hooks/useDelayedLoading.ts`

- **Primary Purpose:** Delays showing loading spinner by 250ms to avoid flicker on fast responses.
- **Pipeline Stage:** UI UX.

#### `frontend/src/hooks/useMediaQuery.ts`

- **Primary Purpose:** Responsive breakpoint detection hook.
- **Pipeline Stage:** UI UX.

---

### 4.5 Utility Libraries

#### `frontend/src/lib/constants.ts`

- **Primary Purpose:** App-wide constants: max upload size, thread title length, suggestion prompts, health retry config.
- **Pipeline Stage:** Configuration.

#### `frontend/src/lib/storage.ts`

- **Primary Purpose:** localStorage wrapper for theme mode, pinned threads, thread scopes, settings view state.
- **Key Exports:** `storage.getThemeMode()`, `storage.setPinnedThreads()`, etc.
- **Pipeline Stage:** Client Persistence.

#### `frontend/src/lib/theme.ts`

- **Primary Purpose:** Theme mode resolution (`system` / `light` / `dark`) and DOM class application.
- **Pipeline Stage:** UI Theming.

#### `frontend/src/lib/userProfile.ts`

- **Primary Purpose:** Display name validation, clamping, avatar initial generation.
- **Pipeline Stage:** User Profile.

#### `frontend/src/lib/threadScope.ts`

- **Primary Purpose:** Document scope model for chat threads — "all documents" vs specific document(s).
- **Key Types:** `ThreadScope`, `ScopedDocument`.
- **Key Functions:** `scopeFromDocument()`, `scopeDocumentIds()`, `scopeTitle()`, `scopeChatPlaceholder()`.
- **Pipeline Stage:** Document Scoping.

#### `frontend/src/lib/documentDisplay.ts`

- **Primary Purpose:** Document list filtering, sorting, file type icons, upload validation, date formatting.
- **Pipeline Stage:** Documents UI.

#### `frontend/src/lib/documentNames.ts`

- **Primary Purpose:** Filename normalization and duplicate detection helpers for upload UI.
- **Pipeline Stage:** Documents UI.

#### `frontend/src/lib/queryCache.ts`

- **Primary Purpose:** TanStack Query cache helpers — add/remove threads, documents, bump timestamps after mutations.
- **Pipeline Stage:** Cache Management.

---

### 4.6 Pages

#### `frontend/src/pages/ChatRoute.tsx`

- **Primary Purpose:** Route wrapper for the main chat page; connects `useThreads` hook to `ChatPage` component.
- **Pipeline Stage:** Chat UI.

#### `frontend/src/pages/DocumentsRoute.tsx`

- **Primary Purpose:** Route wrapper for document management page.
- **Pipeline Stage:** Documents UI.

#### `frontend/src/pages/LoginPage.tsx`

- **Primary Purpose:** Email/password login form using `useAuth().signIn`.
- **Pipeline Stage:** Auth UI.

#### `frontend/src/pages/SignupPage.tsx`

- **Primary Purpose:** Registration form with display name, email, password.
- **Pipeline Stage:** Auth UI.

#### `frontend/src/pages/ForgotPasswordPage.tsx`

- **Primary Purpose:** Password reset email request form.
- **Pipeline Stage:** Auth UI.

#### `frontend/src/pages/ResetPasswordPage.tsx`

- **Primary Purpose:** New password entry after Supabase reset link redirect.
- **Pipeline Stage:** Auth UI.

---

### 4.7 Components

#### `frontend/src/components/auth/AuthLayout.tsx`

- **Primary Purpose:** Shared layout wrapper for login/signup pages (title, subtitle, centered card).
- **Pipeline Stage:** Auth UI.

#### `frontend/src/components/auth/AuthLoadingScreen.tsx`

- **Primary Purpose:** Full-screen spinner shown while Supabase session is being restored.
- **Pipeline Stage:** Auth UI.

#### `frontend/src/components/auth/GuestRoute.tsx`

- **Primary Purpose:** Route guard — redirects authenticated users away from login/signup pages.
- **Pipeline Stage:** Auth UI.

#### `frontend/src/components/auth/ProtectedRoute.tsx`

- **Primary Purpose:** Route guard — redirects unauthenticated users to `/login`.
- **Pipeline Stage:** Auth UI.

#### `frontend/src/components/layout/AppShell.tsx`

- **Primary Purpose:** Main app layout with sidebar + content area `<Outlet />`.
- **Pipeline Stage:** UI Layout.

#### `frontend/src/components/layout/Sidebar.tsx`

- **Primary Purpose:** Left sidebar — thread list, new chat button, documents link, settings, user avatar.
- **Pipeline Stage:** UI Layout.

#### `frontend/src/components/chat/ChatPage.tsx`

- **Primary Purpose:** Main chat interface — message bubbles, input box, welcome screen, typing indicator.
- **Key Components:** `Welcome`, `MessageBubble`, `TypingIndicator`.
- **Pipeline Stage:** Chat UI.

#### `frontend/src/components/chat/DocumentScopeBar.tsx`

- **Primary Purpose:** Shows which document(s) the current thread is scoped to.
- **Pipeline Stage:** Document Scoping UI.

#### `frontend/src/components/chat/DocumentPathPicker.tsx`

- **Primary Purpose:** Modal for selecting document scope when starting a new chat thread.
- **Pipeline Stage:** Document Scoping UI.

#### `frontend/src/components/documents/DocumentsPage.tsx`

- **Primary Purpose:** Document upload, list, search, sort, delete UI.
- **Pipeline Stage:** Documents UI.

#### `frontend/src/components/documents/DocOption.tsx`

- **Primary Purpose:** Single document row in the document picker list.
- **Pipeline Stage:** Documents UI.

#### `frontend/src/components/settings/SettingsDialog.tsx`

- **Primary Purpose:** Settings modal with sub-pages: account, theme, backend/Phoenix status.
- **Pipeline Stage:** Settings UI.

#### `frontend/src/components/settings/AccountSettings.tsx`

- **Primary Purpose:** Account management — display name, email, password change, account deletion.
- **Pipeline Stage:** Settings UI.

#### `frontend/src/components/settings/ThemePicker.tsx`

- **Primary Purpose:** Light/dark/system theme selector.
- **Pipeline Stage:** Settings UI.

#### `frontend/src/components/settings/SettingsSection.tsx`

- **Primary Purpose:** Reusable settings section wrapper with title.
- **Pipeline Stage:** Settings UI.

#### `frontend/src/components/settings/SettingsNavRow.tsx`

- **Primary Purpose:** Clickable navigation row in settings menu.
- **Pipeline Stage:** Settings UI.

#### `frontend/src/components/common/Modal.tsx`

- **Primary Purpose:** Reusable modal dialog component.
- **Pipeline Stage:** UI Components.

#### `frontend/src/components/common/Spinner.tsx`

- **Primary Purpose:** Loading spinner with optional label.
- **Pipeline Stage:** UI Components.

#### `frontend/src/components/common/StatusBanner.tsx`

- **Primary Purpose:** Backend health status banner (online/starting/offline).
- **Pipeline Stage:** Health Monitoring UI.

#### `frontend/src/components/common/Toast.tsx`

- **Primary Purpose:** Temporary notification toast message.
- **Pipeline Stage:** UI Components.

## 5. Per-File Breakdown: Spring AI Backend (Java Port)

The `spring-ai-backend/` directory is a **parallel Java/Spring Boot implementation** of the same RAG pipeline. It mirrors the FastAPI backend's API contract and 10-step pipeline using Spring AI, Spring Data JPA, and Flyway migrations.

---

### 5.1 Application Entry

#### `spring-ai-backend/src/main/java/com/llmops/SpringAiBackendApplication.java`

- **Primary Purpose:** Spring Boot main class — bootstraps the application context.
- **Pipeline Stage:** Application Bootstrap.

#### `spring-ai-backend/pom.xml`

- **Primary Purpose:** Maven dependencies: Spring Boot, Spring AI, Spring Data JPA, Chroma vector store, Flyway, JWT, Phoenix OTEL.
- **Pipeline Stage:** Build Configuration.

---

### 5.2 Configuration (`config/`)

| File | Purpose | Pipeline Stage |
|------|---------|---------------|
| `AppProperties.java` | `@ConfigurationProperties` — mirrors FastAPI `Settings` (paths, chunk size, retrieval flags) | Configuration |
| `AiConfig.java` | Configures Spring AI `ChatClient` and embedding model (Gemini) | LLM Configuration |
| `DatabaseConfig.java` | JPA/Hibernate + PostgreSQL datasource setup | Persistence |
| `VectorStoreConfig.java` | Chroma vector store client configuration | Vector Store |
| `PhoenixTracingConfig.java` | OpenTelemetry + Phoenix tracing setup | Observability |
| `RateLimitConfig.java` | Request rate limiting (Bucket4j or similar) | Auth & Security |
| `StartupConfig.java` | Startup hooks: default user creation, directory setup | Bootstrap |
| `RagEngineWarmup.java` | Warms up RAG engine on application start | Bootstrap |
| `ChromaStartupValidator.java` | Validates Chroma connectivity at startup | Vector Store |
| `AuthConfigValidator.java` | Validates Supabase auth configuration | Auth & Security |

---

### 5.3 Controllers (HTTP API)

| File | Endpoints | Mirrors FastAPI |
|------|-----------|----------------|
| `HealthController.java` | `GET /health` | `main.py` health |
| `ThreadController.java` | `/threads/*` CRUD + messages | `routers/threads.py` |
| `DocumentController.java` | `/documents/*` upload/list/delete | `routers/documents.py` |
| `AccountController.java` | `DELETE /account` | `routers/account.py` |
| `DocsRedirectController.java` | Redirects to Swagger UI | — |

#### `spring-ai-backend/src/main/java/com/llmops/dto/ApiDtos.java`

- **Primary Purpose:** Java record classes for all API request/response DTOs (mirrors Pydantic schemas).
- **Pipeline Stage:** API Contract.

---

### 5.4 Entities & Repositories

| File | Purpose |
|------|---------|
| `UserEntity.java` | JPA entity for `users` table |
| `ThreadEntity.java` | JPA entity for `threads` table |
| `MessageEntity.java` | JPA entity for `messages` table |
| `DocumentEntity.java` | JPA entity for `documents` table |
| `UserRepository.java` | Spring Data JPA repository for users |
| `ThreadRepository.java` | Repository for threads |
| `MessageRepository.java` | Repository for messages |
| `DocumentRepository.java` | Repository for documents |

- **Pipeline Stage:** Persistence, Multi-tenant Isolation.

---

### 5.5 Security

| File | Purpose |
|------|---------|
| `SecurityConfig.java` | Spring Security filter chain — JWT auth, CORS, public endpoints |
| `JwtAuthFilter.java` | Servlet filter extracting and validating Bearer tokens |
| `SupabaseJwtValidator.java` | JWT validation logic (JWKS + HS256) — mirrors `auth_jwt.py` |
| `CurrentUser.java` | Utility to get authenticated user from security context |

- **Pipeline Stage:** Auth & Security.

---

### 5.6 RAG Engine & Services

#### `spring-ai-backend/src/main/java/com/llmops/service/rag/RagEngineService.java`

- **Primary Purpose:** Java equivalent of `backend/rag_engine.py` — orchestrates ingest and query with per-user locks.
- **Key Methods:** `ingestFile()`, `query()`, `deleteDocument()`, `purgeUser()`, `warmup()`.
- **Pipeline Stage:** Orchestration.

| File | Mirrors FastAPI Module |
|------|----------------------|
| `IngestionPipeline.java` | `rag/ingestion/pipeline.py` |
| `DocumentLoader.java` | `rag/ingestion/loader.py` |
| `DocumentValidator.java` | `rag/ingestion/validator.py` |
| `SentenceTextSplitter.java` | `rag/ingestion/chunking.py` |
| `DocumentMetadataExtractor.java` | `rag/metadata/extractor.py` |
| `ChunkEnricher.java` | `rag/metadata/enricher.py` |
| `QueryPipeline.java` | `rag/query/pipeline.py` |
| `QueryUnderstandingService.java` | `rag/query/understanding.py` |
| `QueryTransformationService.java` | `rag/query/transformation.py` |
| `QueryRoutingService.java` | `rag/query/routing.py` |
| `DocumentCatalogBuilder.java` | `rag/query/catalog.py` |
| `RetrievalPipeline.java` | `rag/retrieval/pipeline.py` |
| `HybridRetriever.java` | `rag/retrieval/hybrid.py` |
| `Bm25Index.java` / `Bm25Cache.java` / `Bm25Okapi.java` | `rag/retrieval/bm25.py` |
| `ReciprocalRankFusion.java` | `rag/retrieval/fusion.py` |
| `FlashRankOnnxReranker.java` / `PassageReranker.java` | `rag/retrieval/reranker.py` |
| `GenerationPipeline.java` | `rag/generation/pipeline.py` |
| `ContextCompressionService.java` | `rag/generation/compression.py` |
| `PromptBuilder.java` | `rag/generation/prompts.py` |
| `ResponseValidationService.java` | `rag/generation/validation.py` |
| `UserVectorStoreRegistry.java` | Per-user Chroma collection management |
| `VectorStoreBackfill.java` | Re-indexes documents from disk on startup |
| `IngestResult.java` / `RagQueryResult.java` | Result DTOs |
| `RagTypes.java` / `QueryIntent.java` / `ScoredChunk.java` | Shared types |
| `RagTextUtils.java` | Text utility helpers |

#### `spring-ai-backend/src/main/java/com/llmops/service/UserService.java`

- **Primary Purpose:** User CRUD — mirrors `users.py` logic for Supabase user linking.
- **Pipeline Stage:** Auth & Security.

#### `spring-ai-backend/src/main/java/com/llmops/service/AccountService.java`

- **Primary Purpose:** Account deletion orchestration.
- **Pipeline Stage:** Auth & Security.

---

### 5.7 Instrumentation

| File | Purpose |
|------|---------|
| `PhoenixInstrumentation.java` | OTEL TracerProvider registration |
| `RagTracingService.java` | Manual span creation for ingest/query/chat |
| `OpenInferenceAttributes.java` | OpenInference attribute constants |
| `OpenInferenceChatSpanEnricher.java` | Enriches chat spans for Phoenix UI |
| `OpenInferenceEmbeddingSpanEnricher.java` | Enriches embedding spans |
| `OpenInferenceVectorStoreSpanEnricher.java` | Enriches vector store spans |

- **Pipeline Stage:** Observability.

---

### 5.8 Exception Handling

| File | Purpose |
|------|---------|
| `ApiException.java` | Custom API exception with HTTP status |
| `GlobalExceptionHandler.java` | `@ControllerAdvice` — maps exceptions to JSON error responses |

---

### 5.9 Resources & Migrations

#### `spring-ai-backend/src/main/resources/application.properties`

- **Primary Purpose:** Spring Boot configuration — database URL, Gemini model names, chunk settings, auth flags. Loaded from `.env` via `DotenvLoader`.
- **Pipeline Stage:** Configuration.

#### `spring-ai-backend/src/main/resources/db/migration/V1__init_schema.sql`

- **Primary Purpose:** Flyway migration — creates `users`, `threads`, `messages`, `documents` tables (matches Alembic 001–003).
- **Pipeline Stage:** Persistence.

---

### 5.10 Tests

| File | Tests |
|------|-------|
| `SpringAiBackendApplicationTests.java` | Context loads successfully |
| `AuthConfigValidatorTest.java` | Auth config validation |
| `SupabaseJwtValidatorTest.java` | JWT validation logic |
| `UserServiceTest.java` | User service CRUD |
| `DocumentLoaderTest.java` | Document loading + hash |
| `Bm25OkapiTest.java` | BM25 scoring |
| `ReciprocalRankFusionTest.java` | RRF fusion logic |
| `TestAppProperties.java` | Test configuration helper |

---

### 5.11 Build & Deploy

| File | Purpose |
|------|---------|
| `spring-ai-backend/Dockerfile` | Spring Boot JAR container image |
| `spring-ai-backend/mvnw` / `mvnw.cmd` | Maven wrapper scripts |
| `spring-ai-backend/README.md` | Spring backend setup guide |
| `spring-ai-backend/INTELLIJ.md` | IntelliJ run configuration |
| `spring-ai-backend/HELP.md` | Spring Boot reference |
| `spring-ai-backend/.gitattributes` / `.gitignore` | Git config |

## 6. Per-File Breakdown: Evaluation, Root & Config

---

### 6.1 Evaluation Harness

#### `evaluation/ragas_core.py`

- **Primary Purpose:** Shared Ragas scoring used by FastAPI `/evaluation/ragas/*` and the CLI harness.
- **Key Functions:**
  - `build_ragas_judges()` — Gemini LLM + embeddings for Ragas judge.
  - `run_ragas(collected) -> dict[str, float]` — Faithfulness + Answer Relevance.
  - `collect_from_rag_engine(samples, user_id)` — in-process RAG collection.
  - `classify_hallucination_risk(faithfulness)` — maps faithfulness to low/medium/high risk.
  - `write_report(collected, scores)` — Markdown report under `evaluation/results/`.
- **Pipeline Stage:** Offline Evaluation (Ragas).

#### `evaluation/eval_pipeline.py`

- **Primary Purpose:** CLI entry for Ragas evaluation — in-process RAG by default; optional HTTP mode via `EVAL_USE_HTTP=true`.
- **Key Functions:**
  - `load_dataset(path)` — reads `test_dataset.json` (from `ragas_core`).
  - `collect_samples_http(samples)` — legacy HTTP collection via `/threads/{id}/messages`.
  - `collect_samples_inprocess(samples, user_id)` — direct RAG engine queries.
  - `main() -> int` — orchestrates full eval pipeline.
- **Dependencies:** `evaluation.ragas_core`, `backend.config.settings`, `requests` (HTTP mode only).
- **Pipeline Stage:** Offline Evaluation (Ragas).

#### `evaluation/__init__.py`

- **Primary Purpose:** Package marker (empty).

#### `evaluation/test_dataset.json`

- **Primary Purpose:** Seed evaluation dataset with `question` + `ground_truth` pairs for Ragas scoring.
- **Pipeline Stage:** Offline Evaluation.

---

### 6.2 Root Configuration & Scripts

| File | Purpose | Pipeline Stage |
|------|---------|---------------|
| `alembic.ini` | Alembic CLI config — points to `backend/db/migrations`, sets logging | Database Migrations |
| `requirements.txt` | Python pip dependencies (FastAPI, LlamaIndex, ChromaDB, Ragas, etc.) | Build Configuration |
| `docker-compose.yml` | Local full stack: Postgres + Phoenix + backend + frontend | Deployment |
| `.env.example` | Template for all environment variables with comments | Configuration |
| `.dockerignore` | Excludes `.venv`, `data/`, `.git` from Docker build context | Build Configuration |
| `.gitignore` | Ignores secrets, data dirs, build artifacts | Version Control |
| `run.sh` | Local dev script: alembic migrate → uvicorn → vite dev server | Development |
| `stop.sh` | Kills processes on ports 8000, 8501, 6006 | Development |
| `README.md` | Project overview, quick start, architecture diagram, feature list | Documentation |
| `DOCKER.md` | Docker deployment guide for split-cloud backend/frontend images | Documentation |
| `backend_deep_dive.md` | Detailed Spring backend architecture guide | Documentation |
| `backend_deep_dive_fastapi.md` | Detailed FastAPI backend architecture guide | Documentation |

---

## 7. Flow A: Document Ingestion & Storage Lifecycle

This traces **exactly what happens** when a user uploads a PDF through the UI.

### Step-by-step execution trace

```
┌─────────────────────────────────────────────────────────────────────────┐
│ 1. FRONTEND: User selects file in DocumentsPage                        │
│    frontend/src/components/documents/DocumentsPage.tsx                  │
│    → validateUploadFile() checks extension + size                     │
│    → api.uploadDocument(file)                                         │
│       frontend/src/api/client.ts                                        │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ POST /documents/upload (multipart/form-data)
                                │ Authorization: Bearer <supabase_jwt>
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 2. FASTAPI ROUTING                                                      │
│    backend/main.py → app includes documents_router                      │
│    SlowAPIMiddleware checks rate limit (5/minute)                       │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 3. AUTH DEPENDENCY                                                      │
│    backend/users.py → get_current_user()                              │
│    ├─ AUTH_REQUIRED=false → _get_or_create_default_user()             │
│    └─ AUTH_REQUIRED=true  → auth_jwt.verify_supabase_access_token()  │
│       → _get_or_create_supabase_user() → User ORM row                 │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 4. UPLOAD HANDLER                                                       │
│    backend/routers/documents.py → upload_document()                    │
│    ├─ _validate_upload(file) → check .pdf/.txt/.md extension          │
│    ├─ dest = settings.user_upload_path(user_id) / filename            │
│    ├─ shutil.copyfileobj() → save bytes to disk                       │
│    ├─ size check: reject empty or > max_upload_bytes (20MB)           │
│    └─ Start OTEL span "llmops.ingest"                                 │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ asyncio.to_thread(get_rag_engine().ingest_file(...))
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 5. RAG ENGINE: INGEST                                                   │
│    backend/rag_engine.py → ingest_file() → _ingest_file_locked()      │
│    ├─ initialize(user_id) → Chroma collection "user_{uuid}"           │
│    ├─ content_hash = compute_content_hash(path)                        │
│    │   backend/rag/ingestion/loader.py (SHA-256 streamed)             │
│    ├─ _index_signature(chroma_collection)                              │
│    │   → reads all chunk metadatas → name_to_hash, hash_to_names maps  │
│    ├─ DEDUP CHECK (per-user scope only):                               │
│    │   same name + same hash → return status="unchanged"               │
│    │   new name + same hash  → return status="duplicate" (unless force)│
│    └─ Proceed to ingestion pipeline ↓                                  │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 6. INGESTION PIPELINE (Phase 1)                                         │
│    backend/rag/ingestion/pipeline.py → IngestionPipeline.run()         │
│    ├─ loader.load_document(path) → LoadedDocument (pages, raw_text)  │
│    ├─ validator.validate_loaded_document() → reject garbled text       │
│    ├─ extractor.extract_document_metadata() → title, keywords, summary │
│    ├─ chunking.chunk_documents() → list of LlamaIndex Nodes            │
│    └─ enricher.enrich_nodes() → stamp user_id, content_hash, etc.      │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 7. VECTOR EMBEDDING & STORAGE                                           │
│    backend/rag_engine.py                                               │
│    ├─ _delete_nodes_for_file() if replacing same filename              │
│    ├─ _insert_nodes_resilient(nodes, index)                            │
│    │   ├─ Batch nodes (embed_batch_size=16)                           │
│    │   ├─ index.insert_nodes(batch) → Gemini embedding API call       │
│    │   └─ _retry_with_backoff() on 429 rate limits                    │
│    ├─ ChromaDB stores vectors in collection "user_{uuid}"              │
│    └─ _retrieval_pipeline.invalidate_user(user_id) → clears BM25 cache │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 8. POSTGRESQL METADATA                                                  │
│    backend/routers/documents.py (back in async handler)                │
│    ├─ SELECT existing Document WHERE user_id + filename                │
│    ├─ INSERT or UPDATE Document row:                                     │
│    │   user_id, filename, storage_path, chroma_collection,              │
│    │   chunk_count, document_metadata (JSONB)                          │
│    └─ db.flush() → get_db() auto-commits on success                    │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 9. RESPONSE                                                             │
│    Return JSON: { status, id, filename, chunks_added, duplicate_of }   │
│    OTEL span annotated with status + chunks_added                      │
│    Phoenix receives trace via OpenInference instrumentation            │
└─────────────────────────────────────────────────────────────────────────┘
```

### Database tables touched during upload

| Table | Operation | When |
|-------|-----------|------|
| `users` | SELECT (auth) | Step 3 — resolve current user |
| `documents` | INSERT or UPDATE | Step 8 — save metadata after successful ingest |

### Files on disk after upload

| Path | Content |
|------|---------|
| `data/uploads/{user_id}/{filename}` | Original uploaded file bytes |
| `data/chroma/` (Chroma persistent store) | Embedded vectors in collection `user_{user_id}` |

---

## 8. Flow B: Query & RAG Generation Lifecycle

This traces **exactly what happens** when a user sends a chat message.

### Step-by-step execution trace

```
┌─────────────────────────────────────────────────────────────────────────┐
│ 1. FRONTEND: User types question in ChatPage                           │
│    frontend/src/hooks/useThreads.ts → sendMessage(content, docIds)     │
│    → api.sendMessage(threadId, content, documentIds)                   │
│       POST /threads/{thread_id}/messages                                │
│       Body: { content, use_history: true, document_ids?: [...] }     │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 2. AUTH + THREAD OWNERSHIP                                              │
│    backend/users.py → get_current_user()                               │
│    backend/routers/threads.py → _get_owned_thread()                    │
│    ├─ Load chat history (last N messages if use_history=true)          │
│    ├─ Resolve document_ids → filenames (scoped retrieval)              │
│    └─ _build_history_prompt(history, question) if history exists       │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ asyncio.to_thread(get_rag_engine().query(...))
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 3. RAG ENGINE: QUERY ENTRY                                              │
│    backend/rag_engine.py → query() → _query_locked()                   │
│    OTEL span "llmops.rag.query" + "llmops.chat" (from router)         │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 4. PHASE 2: QUERY PIPELINE (Steps 3–5)                                  │
│    backend/rag/query/pipeline.py → QueryPipeline.run()                 │
│    ├─ [Step 3] understanding.understand_query(question)                │
│    │   → intent (FACTUAL/SUMMARIZATION/CHITCHAT/etc.)                  │
│    │   → keywords, entities, skips_retrieval flag                      │
│    ├─ IF chitchat/out_of_scope → short-circuit with canned reply       │
│    │   backend/rag/generation/prompts.py → non_rag_reply()             │
│    ├─ [Step 4] transformation.transform_query(understanding)           │
│    │   → multiple retrieval queries (original + keyword + rephrase)    │
│    │   → optional HyDE passage (QUERY_USE_HYDE=true)                    │
│    ├─ [Step 5] catalog.build_catalog_from_chroma()                     │
│    │   routing.route_query(understanding, catalog, user_filenames)     │
│    │   → target_filenames, target_sections, search_all flag            │
│    └─ filters.build_metadata_filters(filenames, sections, user_id)     │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 5. PHASE 3: RETRIEVAL (Steps 6–7)                                       │
│    backend/rag/retrieval/pipeline.py → RetrievalPipeline.retrieve()    │
│    ├─ [Step 6] HybridRetriever.retrieve_multi_query()                  │
│    │   ├─ Vector search: index.as_retriever(filters) → Chroma dense   │
│    │   ├─ BM25 search: Bm25Cache.get_or_build(user_id) → sparse       │
│    │   │   backend/rag/retrieval/bm25.py                               │
│    │   ├─ RRF fusion: reciprocal_rank_fusion([vector, bm25])          │
│    │   │   backend/rag/retrieval/fusion.py                             │
│    │   └─ merge_query_results() across multiple transformed queries    │
│    └─ [Step 7] reranker.rerank_nodes(original_query, candidates, top_k)│
│        FlashRank cross-encoder reordering                               │
│        backend/rag/retrieval/reranker.py                               │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 6. PHASE 4: GENERATION PREPARE (Steps 8–9)                              │
│    backend/rag/generation/pipeline.py → GenerationPipeline.prepare()   │
│    ├─ [Step 8] compression.compress_nodes(source_nodes, question)      │
│    │   → dedupe near-duplicate chunks (Jaccard)                        │
│    │   → extractive sentence compression by query relevance            │
│    └─ [Step 9] prompts.build_prompt_template(intent)                   │
│        → intent-aware PromptTemplate for Gemini                        │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 7. LLM SYNTHESIS (Gemini)                                               │
│    backend/rag_engine.py → _synthesize_response()                      │
│    ├─ get_response_synthesizer(response_mode="compact")                │
│    ├─ synthesizer.synthesize(question, compressed_nodes)               │
│    │   → Gemini API call (LlamaIndex auto-traced by OpenInference)     │
│    └─ Extract answer text + source contexts from response              │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 8. VALIDATION (Step 10)                                                 │
│    backend/rag/generation/pipeline.py → GenerationPipeline.finalize()  │
│    ├─ validation.validate_response(question, answer, contexts)         │
│    │   → faithfulness_score (answer tokens in contexts?)               │
│    │   → relevance_score (question keywords in answer?)                │
│    ├─ apply_validation_policy() → append disclaimer if failed          │
│    └─ record_validation_span() → OTEL attributes for Phoenix           │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 9. SAVE MESSAGES + RESPONSE                                             │
│    backend/routers/threads.py                                          │
│    ├─ INSERT Message(role="user", content=question)                    │
│    ├─ INSERT Message(role="assistant", content=answer, contexts=...)  │
│    ├─ UPDATE Thread.updated_at                                         │
│    └─ Return MessageCreateResponse with query_trace + validation       │
└───────────────────────────────┬─────────────────────────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 10. OBSERVABILITY OUTPUT                                                │
│     Arize Phoenix receives OpenTelemetry spans:                         │
│     ├─ llmops.chat (router span: input=question, output=answer)        │
│     ├─ llmops.rag.query (engine span: intent, source_count)            │
│     ├─ LlamaIndex auto-spans (embedding, retrieval, synthesis)         │
│     └─ validation span attributes (faithfulness, relevance scores)     │
│     View at: http://localhost:6006                                     │
└─────────────────────────────────────────────────────────────────────────┘
```

### Offline Ragas evaluation (separate from live query flow)

```
Option A — FastAPI (recommended):
  POST /evaluation/ragas/run  or  POST /evaluation/ragas/score
  → RAG engine in-process (user-scoped)
  → Ragas evaluate (faithfulness + answer_relevancy)
  → JSON response + optional report in evaluation/results/

Option B — CLI:
  python -m evaluation.eval_pipeline          # in-process (default)
  EVAL_USE_HTTP=true python -m evaluation.eval_pipeline  # HTTP client mode
```

---

## 9. Environment & Deployment Configuration

### `requirements.txt`

Lists all Python packages for the FastAPI backend:

| Category | Packages |
|----------|----------|
| Web framework | `fastapi`, `uvicorn`, `slowapi` |
| Database | `sqlalchemy[asyncio]`, `asyncpg`, `alembic` |
| Auth | `PyJWT`, `certifi` |
| RAG | `llama-index`, `llama-index-llms-gemini`, `llama-index-embeddings-gemini`, `llama-index-vector-stores-chroma`, `chromadb` |
| PDF parsing | `pymupdf` |
| Retrieval | `rank-bm25`, `flashrank` |
| Tracing | `arize-phoenix`, `openinference-instrumentation-llama-index`, `opentelemetry-api` |
| Evaluation | `ragas` (<0.5), `langchain-community` (<0.4), `langchain-google-genai`, `requests` |
| Config | `python-dotenv`, `pydantic-settings` |

### `alembic.ini` + `backend/db/migrations/`

- **`alembic.ini`** — tells Alembic where migration scripts live (`backend/db/migrations`) and configures logging.
- **`env.py`** — connects Alembic to the async PostgreSQL engine using `settings.database_url`.
- **Migration versions:**
  - `001` — creates all 4 tables (users, threads, messages, documents)
  - `002` — adds `supabase_user_id` to users
  - `003` — adds `document_metadata JSONB` to documents
- **Run locally:** `alembic upgrade head` (also called by `run.sh` and `docker-entrypoint.sh`).

### `backend/Dockerfile`

```
Python 3.12-slim → apt install curl/build-essential → pip install requirements
→ copy alembic.ini + backend/ + evaluation/ → non-root user → EXPOSE 8000
→ ENTRYPOINT: docker-entrypoint.sh (wait DB → migrate → uvicorn)
```

Build from **repo root**:
```bash
docker build -f backend/Dockerfile -t llmops-backend:latest .
```

### `frontend/Dockerfile`

```
Node 22-alpine → npm ci → npm run build (with VITE_BACKEND_URL baked in)
→ nginx:alpine serves dist/ on port 80
```

Build from **frontend/** directory:
```bash
docker build -t llmops-frontend:latest \
  --build-arg VITE_BACKEND_URL=http://localhost:8000 .
```

### `docker-compose.yml`

Orchestrates 4 services for local development:

| Service | Image | Port | Role |
|---------|-------|------|------|
| `db` | `postgres:16-alpine` | 5433→5432 | PostgreSQL database |
| `phoenix` | `arizephoenix/phoenix:latest` | 6006 | Tracing UI + OTLP collector |
| `backend` | Built from `backend/Dockerfile` | 8000 | FastAPI API |
| `frontend` | Built from `frontend/Dockerfile` | 8501→80 | React SPA |

Volumes: `llmops_pgdata`, `llmops_data` (uploads + chroma), `llmops_phoenix`.

Start: `docker compose up --build`

### `run.sh` (local dev without Docker)

1. Activates `.venv`
2. Sources `.env`
3. Runs `alembic upgrade head`
4. Starts Uvicorn with `--reload` on port 8000
5. Starts Vite dev server on port 8501 (proxies `/api` → backend)

### `stop.sh`

Kills processes on ports 8000 (API), 8501 (frontend), 6006 (Phoenix).

### Key environment variables (`.env.example`)

| Variable | Purpose |
|----------|---------|
| `GEMINI_API_KEY` | Google Gemini API key (required) |
| `LLM_MODEL` | Chat model (default: `models/gemini-2.5-flash`) |
| `EMBEDDING_MODEL` | Embedding model (default: `models/gemini-embedding-001`) |
| `DATABASE_URL` | PostgreSQL connection string (`postgresql+asyncpg://...`) |
| `AUTH_REQUIRED` | `true` = Supabase JWT required; `false` = default dev user |
| `SUPABASE_URL` / `SUPABASE_JWT_SECRET` | Supabase auth configuration |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | Document chunking parameters |
| `HYBRID_RETRIEVAL_ENABLED` | Enable BM25 + vector hybrid search |
| `RERANK_ENABLED` / `RERANK_MODEL` | FlashRank reranking configuration |
| `PHOENIX_LAUNCH_LOCAL` | Auto-launch embedded Phoenix UI |
| `EVALUATION_ENABLED` | Enable `POST /evaluation/ragas/*` endpoints (default: `true`) |
| `VITE_BACKEND_URL` | Frontend → API URL (build-time for Docker) |
| `VITE_SUPABASE_URL` / `VITE_SUPABASE_ANON_KEY` | Frontend Supabase client |

---

*Generated for the LLMOps RAG Pipeline repository. Covers all source files excluding build artifacts (`target/`, `dist/`, `__pycache__/`, `.idea/`, compiled `.class` files).*
