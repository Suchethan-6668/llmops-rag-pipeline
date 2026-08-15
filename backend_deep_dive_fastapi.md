# FastAPI Backend — Deep Architectural Guide

> A mentor-style walkthrough of every moving part in `backend/` (the **canonical** LLMOps Advanced RAG API).
> Stack: **Python 3.10+**, **FastAPI**, **LlamaIndex**, **ChromaDB**, **Google Gemini**, **PostgreSQL (SQLAlchemy async + Alembic)**, **Arize Phoenix / OpenTelemetry**.
>
> **Status note (post-audit hardening):** non-RAG intent short-circuit (`chitchat` / `out_of_scope`), defense-in-depth `user_id` metadata filters on dense + BM25 paths, always-on FlashRank when enabled, configurable chunking (`sentence` | `recursive` | `token`), stronger online validation (raised thresholds, empty-context guard, sentence grounding gate), and documented HyDE / validation knobs in `.env.example`.

---

## How to read this guide

Each major subsystem follows the same four-part lesson:

1. **THE "WHY" (THE CONCEPT)** — intuition and real-world analogy  
2. **THE ARCHITECTURAL COMPONENT** — libraries chosen and why they beat naive alternatives  
3. **THE STEP-BY-STEP DATA LIFE CYCLE** — exact request/data flow through modules  
4. **CODEBASE MAPPING** — files you can open and study  

**Project root for this backend:** `backend/`

**Big-picture request journey:**

```
Browser / React (frontend/)
        │
        ▼
┌───────────────────┐
│  FastAPI app      │  lifespan: tracing + DB verify + RAG warmup
│  (main.py)        │
└─────────┬─────────┘
          ▼
┌───────────────────┐
│  SlowAPI limits   │  30/min chat · 5/min upload (by remote address)
└─────────┬─────────┘
          ▼
┌───────────────────┐
│  Auth wall        │  users.get_current_user → Supabase JWT (JWKS/HS256)
└─────────┬─────────┘
          ▼
┌───────────────────┐
│  Routers          │  /threads · /documents · /account · /health
└─────────┬─────────┘
          ▼
┌───────────────────┐
│  RAGEngine        │  Per-user locks · Ingest OR 10-step Query pipeline
└─────────┬─────────┘
          ▼
   ┌──────┴──────┐
   ▼             ▼
PostgreSQL    ChromaDB collection user_{uuid}
(app data)    (embeddings + chunk metadata)
          │
          ▼
   Arize Phoenix (OTLP traces)
```

---

# Table of Contents

- [Chapter 1: The Request Lifecycle & API Layer](#chapter-1-the-request-lifecycle--api-layer)
- [Chapter 2: The Security Wall](#chapter-2-the-security-wall)
- [Chapter 3: Enterprise Data Discipline](#chapter-3-enterprise-data-discipline)
- [Chapter 4: The 10-Step Advanced RAG Pipeline](#chapter-4-the-10-step-advanced-rag-pipeline)
- [Chapter 5: Hybrid Retrieval Math & Reranking](#chapter-5-hybrid-retrieval-math--reranking)
- [Chapter 6: Production Observability & Eval](#chapter-6-production-observability--eval)
- [Appendix A: 10-Step Advanced RAG Audit Report](#appendix-a-10-step-advanced-rag-audit-report)
- [Appendix B: Post-Audit Hardening Changelog](#appendix-b-post-audit-hardening-changelog)
- [Appendix C: Dependency Inventory](#appendix-c-dependency-inventory)
- [Appendix D: Config Knobs Cheat Sheet](#appendix-d-config-knobs-cheat-sheet)

---

# Chapter 1: The Request Lifecycle & API Layer

## 1.1 Routers — the reception desk

### 1. THE "WHY"

HTTP clients should not touch RAG math or SQL directly. Routers parse input, enforce auth ownership, call services, and return typed JSON.

### 2. THE ARCHITECTURAL COMPONENT

| Library | Role |
|---------|------|
| **FastAPI** | ASGI app, OpenAPI at `/docs`, dependency injection |
| **Pydantic / schemas** | Request/response contracts (`backend/schemas/`) |
| **Uvicorn** | ASGI server (`asyncio` loop) |
| **SlowAPI** | Per-route rate limits |

### 3. THE STEP-BY-STEP DATA LIFE CYCLE

```
HTTP → CORSMiddleware → SlowAPIMiddleware → route handler
  → Depends(get_current_user) → Depends(get_db)
  → service / RAGEngine (often via asyncio.to_thread)
  → Pydantic response model → JSON
```

| Router | Base path | Job |
|--------|-----------|-----|
| `routers/threads.py` | `/threads` | Chat threads + RAG message send |
| `routers/documents.py` | `/documents` | List / upload / delete |
| `routers/account.py` | `/account` | Delete authenticated account |
| `routers/evaluation.py` | `/evaluation` | Ragas offline eval (`/ragas/run`, `/ragas/score`) |
| `main.py` | `/`, `/health` | Liveness + dependency status |

**Chat send path (`POST /threads/{id}/messages`):**

1. Auth + ownership check on the thread.  
2. Optional history folded into the question via `_build_history_prompt`.  
3. Optional `document_ids` resolved to filenames owned by the user.  
4. `RAGEngine.query(...)` on a worker thread.  
5. Persist user + assistant `Message` rows (contexts JSONB).  
6. Return answer + contexts + `query_trace` + `validation`.

### 4. CODEBASE MAPPING

| File | What to read |
|------|----------------|
| `backend/main.py` | lifespan, middleware, `/health` |
| `backend/routers/threads.py` | history prompt + RAG call |
| `backend/routers/documents.py` | upload + SHA-256 ingest statuses |
| `backend/schemas/threads.py` | `MessageCreate` contract |

---

## 1.2 Schemas — the shared language with the frontend

DTOs live under `backend/schemas/`. Field names are snake_case to match the React client. Important inbound fields on chat:

- `content` — user question  
- `top_k` — retrieval depth  
- `use_history` — prepend prior turns  
- `document_ids` — optional document scope  

---

# Chapter 2: The Security Wall

## 2.1 Supabase JWT verification

### 1. THE "WHY"

The API never trusts the browser. Every protected route must prove the caller is a real Supabase session (`sub` + `exp`, audience `authenticated`).

### 2. THE ARCHITECTURAL COMPONENT

| Piece | Role |
|-------|------|
| `auth_jwt.py` | ES256/RS256/EdDSA via JWKS, or legacy HS256 |
| `users.py` | `get_current_user` FastAPI dependency; maps JWT → local `User` row |
| `AUTH_REQUIRED` | `false` allows local anonymous default user |

### 3. DATA LIFE CYCLE

```
Authorization: Bearer <access_token>
        │
        ▼
verify_supabase_access_token()
  ├─ JWKS from {SUPABASE_URL}/auth/v1/.well-known/jwks.json
  └─ or HS256 with SUPABASE_JWT_SECRET
        │
        ▼
get_or_create User by supabase_user_id / email
        │
        ▼
route handler receives SQLAlchemy User
```

### 4. CODEBASE MAPPING

| File | Notes |
|------|-------|
| `backend/auth_jwt.py` | JWT decode options require `sub`, `exp` |
| `backend/users.py` | auth dependency + default local user |
| `backend/config.py` | `auth_enabled` property |

---

## 2.2 Rate limiting

SlowAPI limiter keyed by remote address:

- Chat: `30/minute` on `POST /threads/{id}/messages`  
- Upload: `5/minute` on `POST /documents/upload`  

Configured in `backend/rate_limit.py` and applied as decorators on routers.

---

# Chapter 3: Enterprise Data Discipline

## 3.1 PostgreSQL schema

| Table | Purpose |
|-------|---------|
| `users` | Local identity + optional `supabase_user_id` |
| `threads` | Chat sessions per user |
| `messages` | Turns with optional `contexts` JSONB |
| `documents` | Upload registry + `document_metadata` JSONB + `chroma_collection` |

Migrations: Alembic under `backend/db/migrations/versions/` (`001` schema, `002` supabase id, `003` document metadata).

Async engine: SQLAlchemy 2.0 + `asyncpg` (`backend/db/session.py`).

## 3.2 Multi-tenant vector isolation

Two layers (defense-in-depth after audit):

1. **Collection isolation** — `settings.user_chroma_collection(user_id)` → `user_{uuid}`  
2. **Metadata filter** — every retrieval AND-filters `user_id == <tenant>` on dense (LlamaIndex `MetadataFilters`) and sparse (BM25 post-filter)

Chunk metadata also stores `file_name`, `content_hash`, `page_label`, `section_title`, `document_title`, `keywords`, `ingested_at`.

---

# Chapter 4: The 10-Step Advanced RAG Pipeline

Orchestrator: `backend/rag_engine.py` (`RAGEngine`).

```
Upload → [1 Ingestion] → [2 Metadata] → Chroma + PostgreSQL
                                              ↓
User question → [3 Understand] → [4 Transform] → [5 Route]
                      ↓                    (or non-RAG short-circuit)
              [6 Hybrid retrieve] → [7 Rerank]
                      ↓
              [8 Compress] → [9 Prompt] → Gemini → [10 Validate] → Answer
```

---

## Step 1 — Ingestion

### WHY
Raw bytes are not searchable. Parse, reject garbage, hash for dedup, then chunk.

### COMPONENTS
- PyMuPDF for PDF, custom MD section split, UTF-8 text  
- `SentenceSplitter` / hierarchical / `TokenTextSplitter` via `CHUNKING_STRATEGY`  
- SHA-256 streamed hash  

### LIFE CYCLE
`load_document` → `validate_loaded_document` → `extract_document_metadata` → `chunk_documents` → `enrich_nodes` → embed insert with retry/backoff.

Dedup statuses from `RAGEngine.ingest_file`: `unchanged` | `duplicate` | `reindexed` | `indexed`.

### MAPPING
`rag/ingestion/{loader,validator,chunking,pipeline}.py`, `rag_engine.py` (`ingest_file`).

---

## Step 2 — Metadata Extraction & Tagging

### WHY
Routing and filtering need structured tags, not just opaque vectors.

### COMPONENTS
Heuristic title / keywords / extractive summary / language hint → `DocumentMetadata` in Postgres JSONB and flattened onto every Chroma chunk (incl. `user_id`).

### MAPPING
`rag/metadata/{extractor,enricher,schema}.py`, `db/models.py` (`Document.document_metadata`).

---

## Step 3 — Query Understanding

### WHY
Different questions need different retrieval breadth and prompts. Some should **not** retrieve at all.

### COMPONENTS
Rule-based classifier (+ optional LLM via `QUERY_USE_LLM_UNDERSTANDING`).

Intents: `factual`, `summarization`, `comparison`, `definition`, `list`, `general`, **`chitchat`**, **`out_of_scope`**.

`QueryIntent.skips_retrieval` short-circuits in `RAGEngine.query` with `non_rag_reply(...)` — no hybrid/rerank/LLM cost for greetings or off-topic asks.

### MAPPING
`rag/query/understanding.py`, `rag/types.py`, `rag/generation/prompts.py` (`non_rag_reply`).

---

## Step 4 — Query Transformation

### WHY
One phrasing often misses relevant chunks. Expand the query.

### COMPONENTS
- Always (when not non-RAG): original + keyword variant + intent rephrase (capped by `QUERY_MULTI_QUERY_COUNT`)  
- Optional HyDE paragraph when `QUERY_USE_HYDE=true`  

### MAPPING
`rag/query/transformation.py`.

---

## Step 5 — Query Routing

### WHY
Searching every chunk is wasteful and noisy. Prefer documents whose metadata matches the question.

### COMPONENTS
Catalog built from Chroma chunk metadata → score titles/keywords/filenames/sections → `MetadataFilters` for `file_name` / `section_title` **and** `user_id`.

User-selected `document_ids` force an exact file list (`reason=user_selected_documents`).

### MAPPING
`rag/query/{routing,catalog,filters}.py`.

---

## Step 6 — Hybrid Retrieval

### WHY
Dense embeddings miss exact tokens; BM25 misses paraphrase. Fuse both.

### COMPONENTS
Chroma dense retriever + in-memory `BM25Okapi` (`rank-bm25`) + Reciprocal Rank Fusion (`hybrid_rrf_k`, default 60). Per-user BM25 cache invalidated on ingest/delete.

### MAPPING
`rag/retrieval/{hybrid,bm25,fusion,pipeline}.py`.

---

## Step 7 — Reranking

### WHY
First-stage recall is noisy. A cross-encoder reorders by query–passage relevance.

### COMPONENTS
FlashRank (`ms-marco-TinyBERT-L-2-v2` by default; must match FlashRank’s published model keys). **Always runs when `RERANK_ENABLED=true`**, even if candidate count ≤ `top_k`.

### MAPPING
`rag/retrieval/reranker.py`.

---

## Step 8 — Context Compression

### WHY
Long contexts burn tokens and dilute attention. Keep relevant sentences only.

### COMPONENTS
Jaccard near-dupe removal + extractive sentence scoring vs query under `CONTEXT_MAX_CHARS`.

### MAPPING
`rag/generation/compression.py`.

---

## Step 9 — Prompt Construction

### WHY
The LLM must be instructed to stay grounded and match the intent style.

### COMPONENTS
Base template: *Answer ONLY using the context… Do not invent facts.*  
Intent-specific instructions; chat history prepended in `routers/threads.py`.  
Synthesis via LlamaIndex `get_response_synthesizer` + Gemini.

### MAPPING
`rag/generation/prompts.py`, `rag_engine.py` (`_synthesize_response`), `routers/threads.py`.

---

## Step 10 — Validation & Guardrails

### WHY
Generation can still hallucinate. Gate answers before the user trusts them.

### COMPONENTS (online)
- Token-overlap faithfulness + stopword-aware relevance  
- Sentence grounding warnings (fail when ≥2 severe)  
- Empty-context guard (fail invented answers with no retrieval)  
- Optional LLM judge (`VALIDATION_USE_LLM`)  
- Policy: `disclaimer` | `reject` | `warn_only`  
- Phoenix span attributes  

### COMPONENTS (offline)
Ragas evaluation via **`POST /evaluation/ragas/run`** and **`POST /evaluation/ragas/score`** (`routers/evaluation.py` + `evaluation/ragas_core.py`), plus CLI `python -m evaluation.eval_pipeline`. Faithfulness is the primary hallucination detector. Not on the live hot path (latency/cost).

### MAPPING
`rag/generation/validation.py`, `routers/evaluation.py`, `evaluation/ragas_core.py`, `evaluation/eval_pipeline.py`.

---

# Chapter 5: Hybrid Retrieval Math & Reranking

## RRF

For each document id appearing in ranked list \(i\) at rank \(r\) (0-based):

\[
\mathrm{score}(d) = \sum_i \frac{1}{k + r + 1}
\]

Default \(k = 60\) (`HYBRID_RRF_K`). Implemented in `rag/retrieval/fusion.py`. Multi-query results are fused the same way via `merge_query_results`.

## Candidate expansion

`HYBRID_CANDIDATE_MULTIPLIER` widens first-stage recall before FlashRank truncates back to `top_k`.

---

# Chapter 6: Production Observability & Eval

| Concern | Implementation |
|---------|----------------|
| Tracing | `instrumentation.py` — OpenInference LlamaIndex + Phoenix collector; **OTEL context is attached across `asyncio.to_thread`** so RAG spans nest under `llmops.chat` / `llmops.rag.query` (not fragmented roots) |
| Health | `/health` includes DB, index, Phoenix status |
| Retries | Exponential backoff on Gemini 429 / quota in `rag_engine._retry_with_backoff` |
| Offline quality | `POST /evaluation/ragas/run` or `python -m evaluation.eval_pipeline` |

---

# Appendix A: 10-Step Advanced RAG Audit Report

> Scope: **FastAPI `backend/` only** (Spring port excluded).  
> Method: static code review of ingestion → validation modules + post-hardening verification.

## A.1 Summary audit table (post-hardening)

| Step # | Pipeline Stage | Implementation Status | File Location(s) |
| :--- | :--- | :--- | :--- |
| 1 | Ingestion | **Fully** | `rag/ingestion/{loader,chunking,validator,pipeline}.py`, `rag_engine.py` |
| 2 | Metadata Extraction & Tagging | **Fully** | `rag/metadata/*`, `db/models.py`, `query/filters.py` |
| 3 | Query Understanding | **Fully** | `rag/query/understanding.py`, `rag/types.py` (incl. non-RAG divert) |
| 4 | Query Transformation | **Fully** | `rag/query/transformation.py` (HyDE config-gated) |
| 5 | Query Routing | **Fully** | `rag/query/{routing,catalog,filters}.py` + per-user collections |
| 6 | Hybrid Retrieval | **Fully** | `rag/retrieval/{hybrid,bm25,fusion}.py` |
| 7 | Reranking | **Fully** | `rag/retrieval/reranker.py` |
| 8 | Context Compression | **Fully** | `rag/generation/compression.py` |
| 9 | Prompt Construction | **Fully** | `rag/generation/prompts.py`, `routers/threads.py` |
| 10 | Validation & Guardrails | **Fully*** | `rag/generation/validation.py`; Ragas via `routers/evaluation.py` + `evaluation/` |

\*Step 10 online path is heuristic (+ optional LLM judge). Ragas remains an offline eval harness by design (latency/cost), not a live per-request wrapper.

**Pre-hardening snapshot (for history):** Steps 3 and 10 were scored **Partially** (no non-RAG divert; weaker online gates / Ragas-only offline). Steps 1–2/5/7 had noted depth gaps (SentenceSplitter-only, collection-only tenancy, rerank skip when ≤ top_k).

## A.2 Deep-dive findings (what was already strong)

1. **Ingestion** — SHA-256 dedup before embed; garbled-text rejection; configurable chunk size/overlap.  
2. **Metadata** — Rich chunk + Postgres document tags; filename/section filters used in search.  
3. **Transformation** — Multi-query + optional HyDE.  
4. **Hybrid** — Dense + BM25Okapi + RRF with per-user BM25 cache.  
5. **Compression / prompts** — Extractive budget + strict grounding templates + history.  
6. **Observability** — `query_trace` on every chat response + Phoenix OTLP.

## A.3 Gaps found in the original audit

| Gap | Step | Severity | Disposition |
|-----|------|----------|-------------|
| No chitchat / out-of-scope short-circuit | 3 | High | **Fixed** (P1) |
| Tenant privacy collection-only (no `user_id` AND filter) | 2/5 | High | **Fixed** (P2) |
| FlashRank skipped when candidates ≤ top_k | 7 | Medium | **Fixed** (P3) |
| Chunking not recursive/token-aware | 1 | Medium | **Fixed** (P4) — `CHUNKING_STRATEGY` |
| Weak online validation thresholds / no empty-context guard | 10 | Medium | **Fixed** (P5) |
| HyDE / validation knobs under-documented | 4/10 | Low | **Fixed** (P6) |
| Ragas not in live finalize path | 10 | Info | **Accepted** — keep offline for cost/latency |

## A.4 Residual / accepted limitations

- Scanned PDFs still rejected (no OCR pipeline).  
- Default HyDE remains off (enable for demos/evals via `QUERY_USE_HYDE=true`).  
- Live LLM faithfulness judge remains opt-in (`VALIDATION_USE_LLM`).  
- Rate limiter keys by IP, not user id (acceptable for local/single-tenant demos).

---

# Appendix B: Post-Audit Hardening Changelog

| ID | Change | Primary files |
|----|--------|---------------|
| **P1** | `CHITCHAT` / `OUT_OF_SCOPE` intents; `skips_retrieval`; deterministic `non_rag_reply`; short-circuit before empty-index and retrieval | `types.py`, `understanding.py`, `transformation.py`, `routing.py`, `prompts.py`, `rag_engine.py` |
| **P2** | `build_metadata_filters(..., user_id=)`; BM25 + node loaders honor `user_id` | `filters.py`, `nodes.py`, `bm25.py`, `hybrid.py`, `rag_engine.py` |
| **P3** | Always FlashRank when enabled | `reranker.py` |
| **P4** | `CHUNKING_STRATEGY=sentence\|recursive\|token` | `chunking.py`, `config.py` |
| **P5** | Defaults faithfulness≥0.35, relevance≥0.20; sentence grounding threshold; empty-context guard; multi-sentence fail gate | `validation.py`, `config.py` |
| **P6** | Documented knobs in `.env.example` + README pipeline table | `.env.example`, `README.md` |

---

# Appendix C: Dependency Inventory

From `requirements.txt` (selected):

| Area | Packages |
|------|----------|
| API | `fastapi`, `uvicorn`, `slowapi`, `pydantic-settings` |
| DB | `sqlalchemy[asyncio]`, `asyncpg`, `alembic` |
| Auth | `PyJWT` (+ JWKS client) |
| RAG | `llama-index`, Gemini LLM/embeddings, `chromadb` |
| Sparse / rerank | `rank-bm25`, `flashrank` |
| PDF | `pymupdf` |
| Observability | `arize-phoenix`, OpenInference / OpenTelemetry |
| Eval | `ragas` (<0.5), `langchain-community` (<0.4), `langchain-google-genai` |

---

# Appendix D: Config Knobs Cheat Sheet

| Variable | Default | Effect |
|----------|---------|--------|
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | 512 / 50 | Chunk budgets |
| `CHUNKING_STRATEGY` | `sentence` | `sentence` \| `recursive` \| `token` |
| `QUERY_PIPELINE_ENABLED` | true | Steps 3–5 master switch |
| `QUERY_USE_LLM_UNDERSTANDING` | false | LLM intent/entities |
| `QUERY_USE_HYDE` | false | HyDE passage as extra retrieval query |
| `QUERY_MULTI_QUERY_COUNT` | 3 | Cap on transformed queries |
| `QUERY_ROUTING_*` | enabled / 0.15 / 3 | Metadata routing |
| `HYBRID_RETRIEVAL_ENABLED` | true | BM25 + RRF |
| `HYBRID_RRF_K` | 60 | RRF constant |
| `RERANK_ENABLED` | true | FlashRank |
| `CONTEXT_COMPRESSION_ENABLED` | true | Step 8 |
| `CONTEXT_MAX_CHARS` | 8000 | Context budget |
| `VALIDATION_ENABLED` | true | Step 10 |
| `VALIDATION_MIN_FAITHFULNESS` | 0.35 | Pass gate |
| `VALIDATION_MIN_RELEVANCE` | 0.20 | Pass gate |
| `VALIDATION_MIN_SENTENCE_GROUNDING` | 0.25 | Per-sentence warning threshold |
| `VALIDATION_USE_LLM` | false | Blend LLM judge score |
| `VALIDATION_FAIL_ACTION` | `disclaimer` | `disclaimer` \| `reject` \| `warn_only` |
| `AUTH_REQUIRED` | true | Enforce Supabase JWT |

---

## Related docs

- Product/setup overview: `README.md`  
- Spring AI port deep dive: `backend_deep_dive.md`  
- Interactive audit canvas (IDE): workspace canvases `fastapi-10-step-rag-audit.canvas.tsx`
