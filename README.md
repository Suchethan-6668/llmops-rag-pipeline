# LLMOps RAG Pipeline

Production-style **Advanced RAG** stack: FastAPI backend, React frontend, 10-step retrieval pipeline, Arize Phoenix tracing, and Ragas evaluation.

Deep architectural guide (FastAPI): `[backend_deep_dive_fastapi.md](./backend_deep_dive_fastapi.md)`  
(Spring AI port guide: `[backend_deep_dive.md](./backend_deep_dive.md)`)  
**Run / test / Docker guide:** `[DOCKER.md](./DOCKER.md)`

```
.
├── backend/
│   ├── Dockerfile        # exclusive API image (build from repo root)
│   ├── rag/              # Advanced RAG modules (ingestion → validation)
│   │   ├── ingestion/    # Phase 1: load, validate, chunk
│   │   ├── metadata/     # Phase 1: document & chunk metadata
│   │   ├── query/        # Phase 2: understand, transform, route
│   │   ├── retrieval/    # Phase 3: BM25 + vector hybrid, reranking
│   │   └── generation/   # Phase 4: compression, prompts, validation
│   ├── routers/          # FastAPI routes
│   ├── db/               # PostgreSQL models + Alembic migrations
│   └── rag_engine.py     # Orchestrates the full pipeline
├── frontend/             # React UI + exclusive Dockerfile (build from frontend/)
├── evaluation/           # Ragas offline eval harness
├── data/                 # uploads, chroma, phoenix (git-ignored)
├── docker-compose.yml    # optional local full stack only
├── run.sh                # local start backend + frontend
└── stop.sh
```

## Quick start (Docker)

Independent images (recommended for cloud):

```bash
# Backend only
docker build -f backend/Dockerfile -t llmops-backend:latest .

# Frontend only (point at your deployed API)
docker build -f frontend/Dockerfile -t llmops-frontend:latest \
  --build-arg VITE_BACKEND_URL=https://YOUR_API_HOST \
  ./frontend
```

Local all-in-one:

```bash
cp .env.example .env   # set GEMINI_API_KEY or GOOGLE_API_KEY
docker compose up --build
```


| Service | URL                                                      |
| ------- | -------------------------------------------------------- |
| UI      | [http://localhost:8501](http://localhost:8501)           |
| API     | [http://localhost:8000](http://localhost:8000)           |
| Docs    | [http://localhost:8000/docs](http://localhost:8000/docs) |
| Phoenix | [http://localhost:6006](http://localhost:6006)           |


Full split-cloud + smoke tests: `[DOCKER.md](./DOCKER.md)`.

## Architecture

```
┌──────────────┐      HTTP       ┌──────────────────────────────────────────────┐
│   React UI   │ ──────────────▶ │              FastAPI backend                 │
│  (frontend/) │ ◀────────────── │  LlamaIndex + ChromaDB + Gemini              │
└──────────────┘                 │  PostgreSQL (threads, messages, documents)   │
                                 └────────────────────┬─────────────────────────┘
                                                      ▼
                                             Arize Phoenix :6006
```

### Advanced RAG pipeline (10 steps)

Every chat message runs through this pipeline:


| Step | Name                     | Module            | Description                                                                                                                     |
| ---- | ------------------------ | ----------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| 1    | **Ingestion**            | `rag/ingestion/`  | PDF (PyMuPDF), Markdown, TXT loading; garbled-text detection; SHA-256 dedup; `CHUNKING_STRATEGY` = sentence / recursive / token |
| 2    | **Metadata**             | `rag/metadata/`   | Title, keywords, summary, per-chunk metadata → Chroma + PostgreSQL; `user_id` stamped on every chunk                            |
| 3    | **Query understanding**  | `rag/query/`      | Intent classification (incl. chitchat / out_of_scope short-circuit) + keyword/entity extraction                                 |
| 4    | **Query transformation** | `rag/query/`      | Multi-query expansion; optional HyDE (`QUERY_USE_HYDE`)                                                                         |
| 5    | **Query routing**        | `rag/query/`      | Per-user Chroma collection + metadata scoring; defense-in-depth `user_id` metadata filter                                       |
| 6    | **Hybrid retrieval**     | `rag/retrieval/`  | Dense (Chroma) + sparse (BM25) fused with RRF                                                                                   |
| 7    | **Reranking**            | `rag/retrieval/`  | FlashRank cross-encoder (always when enabled)                                                                                   |
| 8    | **Context compression**  | `rag/generation/` | Dedupe + extractive sentence compression                                                                                        |
| 9    | **Prompt construction**  | `rag/generation/` | Intent-aware prompt templates + chat history                                                                                    |
| 10   | **Validation**           | `rag/generation/` | Faithfulness/relevance gates + empty-context guard; Phoenix span attributes; Ragas offline via `/evaluation/ragas/*` |


```
Upload → [1 Ingestion] → [2 Metadata] → ChromaDB + PostgreSQL
                                              ↓
User question → [3 Understand] → [4 Transform] → [5 Route]
                      ↓
              [6 Hybrid retrieve] → [7 Rerank]
                      ↓
              [8 Compress] → [9 Prompt] → Gemini LLM → [10 Validate] → Answer
```

## Features

- **Per-user isolation** — separate Chroma collections, upload dirs, and PostgreSQL rows per user
- **Document upload** — PDF, TXT, MD with SHA-256 deduplication (unchanged / reindexed / duplicate / indexed)
- **Conversational RAG** — threaded chat with optional history and document scoping
- **Supabase Auth** — email/password signup, login, password reset (optional; skippable for local dev)
- **Observability** — embedded Arize Phoenix UI with OpenTelemetry tracing
- **Offline evaluation** — Ragas API endpoints + CLI harness (Faithfulness, Answer Relevance, hallucination risk)
- **API traceability** — every chat response includes `query_trace` and `validation` metadata

## Setup

### Prerequisites

- Python 3.10+
- Node.js 18+
- PostgreSQL (local or Supabase)
- [Gemini API key](https://aistudio.google.com/app/apikey)

### Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env — see Configuration below
```

### PostgreSQL

Local example:

```bash
# In psql as superuser:
CREATE USER llmops WITH PASSWORD 'llmops';
CREATE DATABASE llmops OWNER llmops;
```

Set in `.env`:

```bash
DATABASE_URL=postgresql+asyncpg://llmops:llmops@localhost:5432/llmops
```

Run migrations:

```bash
alembic upgrade head
```

Migrations: `001` initial schema, `002` Supabase user linkage, `003` document metadata JSONB.

### Frontend

```bash
cd frontend && npm install && cd ..
```

## Configuration

Copy `.env.example` → `.env`. Key variables:


| Variable                 | Required  | Purpose                                              |
| ------------------------ | --------- | ---------------------------------------------------- |
| `GEMINI_API_KEY`         | Yes       | Gemini LLM + embeddings                              |
| `DATABASE_URL`           | Yes       | PostgreSQL (`postgresql+asyncpg://...`)              |
| `AUTH_REQUIRED`          | No        | `false` = skip login for local dev (default backend) |
| `VITE_SUPABASE_URL`      | Auth only | Supabase project URL (frontend)                      |
| `VITE_SUPABASE_ANON_KEY` | Auth only | Supabase anon key (frontend)                         |
| `SUPABASE_URL`           | Auth only | Same URL (backend JWT verification)                  |


### Local dev without login

```bash
AUTH_REQUIRED=false
# Comment out or remove VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY
```

If `VITE_SUPABASE_*` are set (even placeholders), the UI shows login/signup. Remove them to go straight into the app.

### Production auth (Supabase)

```bash
AUTH_REQUIRED=true
SUPABASE_URL=https://YOUR_PROJECT.supabase.co
VITE_SUPABASE_URL=https://YOUR_PROJECT.supabase.co
VITE_SUPABASE_ANON_KEY=your_anon_key
```

In Supabase dashboard → Authentication → URL Configuration, add:

- Site URL: `http://localhost:8501`
- Redirect: `http://localhost:8501/reset-password`

For account deletion in Settings, also set `SUPABASE_SERVICE_ROLE_KEY` (server only).

### Pipeline tuning

All advanced RAG settings are in `.env.example` under Phase 1–4 comments. Defaults are production-ready; override as needed:

- **Phase 1:** `INGESTION_SUMMARY_MAX_CHARS`
- **Phase 2:** `QUERY_PIPELINE_ENABLED`, `QUERY_USE_HYDE`, `QUERY_ROUTING_MIN_SCORE`
- **Phase 3:** `HYBRID_RETRIEVAL_ENABLED`, `RERANK_ENABLED`, `RERANK_MODEL`
- **Phase 4:** `CONTEXT_MAX_CHARS`, `VALIDATION_MIN_FAITHFULNESS`, `VALIDATION_FAIL_ACTION`

## Launch

```bash
chmod +x run.sh stop.sh   # first time only
./run.sh                  # migrations + API :8000, UI :8501, Phoenix :6006
```


| Service  | URL                                                      |
| -------- | -------------------------------------------------------- |
| UI       | [http://localhost:8501](http://localhost:8501)           |
| API      | [http://localhost:8000](http://localhost:8000)           |
| API docs | [http://localhost:8000/docs](http://localhost:8000/docs) |
| Phoenix  | [http://localhost:6006](http://localhost:6006)           |


Stop: `./stop.sh` or `Ctrl+C`.

### Manual start

```bash
# Terminal 1
source .venv/bin/activate
alembic upgrade head
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload --reload-dir backend --loop asyncio

# Terminal 2
cd frontend
BACKEND_URL=http://localhost:8000 npm run dev -- --port 8501 --strictPort
```

Deploy: run `alembic upgrade head` once per release before starting new app instances.

## API


| Method   | Path                     | Purpose                                |
| -------- | ------------------------ | -------------------------------------- |
| GET      | `/health`                | Health + index status                  |
| GET/POST | `/threads`               | List / create chats                    |
| GET/POST | `/threads/{id}/messages` | Messages / RAG chat                    |
| GET      | `/documents`             | List indexed files (includes metadata) |
| POST     | `/documents/upload`      | Upload + index                         |
| DELETE   | `/documents/{id}`        | Remove a document                      |
| DELETE   | `/account`               | Delete account (auth required)         |


### Chat response fields

`POST /threads/{id}/messages` returns:

```json
{
  "answer": "...",
  "contexts": ["..."],
  "source_count": 4,
  "query_trace": {
    "intent": "factual",
    "retrieval_queries": ["..."],
    "routed_filenames": ["doc.pdf"],
    "retrieval": { "hybrid": { "method": "hybrid_rrf" }, "rerank": { "method": "flashrank" } },
    "generation": { "compression": { "chars_saved": 1200 }, "validation": { "passed": true } }
  },
  "validation": {
    "passed": true,
    "faithfulness_score": 0.72,
    "relevance_score": 0.45
  }
}
```

### Upload deduplication

`/documents/upload` fingerprints every file with SHA-256. Response `status`:


| Situation                    | `status`    | Behavior                      |
| ---------------------------- | ----------- | ----------------------------- |
| Same name, identical content | `unchanged` | Skipped — no re-embedding     |
| Same name, edited content    | `reindexed` | Old chunks replaced           |
| New name, identical content  | `duplicate` | Held — returns `duplicate_of` |
| Brand-new document           | `indexed`   | Indexed normally              |


Re-send with `force=true` to index a held duplicate.

## Evaluation

Ragas measures answer quality offline using **Faithfulness** (grounding in retrieved contexts — primary hallucination signal) and **Answer Relevance**. It is **not** on the live chat hot path (latency/cost); use Step 10 heuristics for per-request gates.

### API (FastAPI)

With the backend running and a relevant document indexed:

```bash
# Full seed dataset (evaluation/test_dataset.json)
curl -s -X POST http://localhost:8000/evaluation/ragas/run \
  -H "Content-Type: application/json" \
  -d '{"write_report": true}' | jq

# Single question — run RAG then score with Ragas
curl -s -X POST http://localhost:8000/evaluation/ragas/score \
  -H "Content-Type: application/json" \
  -d '{"question":"What is multi-head attention?","run_rag": true}' | jq
```

Responses include `hallucination.hallucination_risk` (`low` / `medium` / `high`) derived from aggregate **faithfulness**. Low faithfulness means the answer contains claims not supported by retrieved chunks — a common hallucination pattern.

OpenAPI docs: [http://localhost:8000/docs](http://localhost:8000/docs) → **evaluation** tag.

Set `EVALUATION_ENABLED=false` to disable endpoints in production. Rate limits: `3/hour` (dataset run), `20/hour` (single score).

`ragas` 0.4.3 still imports VertexAI from `langchain-community` at import time. Keep `langchain-community>=0.3,<0.4` (see `requirements.txt`) until Ragas ships a lazy import. Otherwise scoring fails with `No module named 'langchain_community.chat_models.vertexai'`.

### CLI

In-process (default — uses RAG engine directly, no HTTP):

```bash
source .venv/bin/activate
AUTH_REQUIRED=false python -m evaluation.eval_pipeline
```

HTTP mode (legacy — hits live API like an external client):

```bash
EVAL_USE_HTTP=true AUTH_REQUIRED=false python -m evaluation.eval_pipeline
```

Upload a relevant document first. Reports are written to `evaluation/results/`.

## Tech stack


| Layer            | Technology                                    |
| ---------------- | --------------------------------------------- |
| API              | FastAPI, Uvicorn, SQLAlchemy (async), Alembic |
| RAG              | LlamaIndex, ChromaDB, Google Gemini           |
| Sparse retrieval | rank-bm25                                     |
| Reranking        | FlashRank                                     |
| PDF parsing      | PyMuPDF                                       |
| Database         | PostgreSQL                                    |
| Auth             | Supabase (JWT / JWKS)                         |
| Frontend         | React, Vite, TanStack Query                   |
| Tracing          | Arize Phoenix, OpenTelemetry                  |
| Eval             | Ragas, langchain-community (<0.4), langchain-google-genai |


