# LLMOps RAG Pipeline

Decoupled RAG stack: FastAPI backend, React frontend, Ragas evaluation.

```
.
├── backend/       # FastAPI API
├── frontend/      # React + Vite UI
├── evaluation/    # Ragas harness
├── data/          # uploads, chroma, phoenix (git-ignored)
├── run.sh         # start backend + frontend
└── stop.sh
```

## Architecture

```
┌──────────────┐      HTTP /api      ┌─────────────────────────────┐
│   React UI   │ ──────────────────▶│      FastAPI backend        │
│  (frontend/) │ ◀──────────────────│  LlamaIndex + ChromaDB      │
└──────────────┘                    │  Gemini LLM + embeddings    │
                                    └──────────────┬──────────────┘
                                                   ▼
                                          Arize Phoenix :6006
```

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Set GEMINI_API_KEY from https://aistudio.google.com/app/apikey
```

PostgreSQL: set `DATABASE_URL` in `.env` (see `.env.example`). Supabase pooler URI uses `postgresql+asyncpg://`. Schema is managed with Alembic; `./run.sh` runs `alembic upgrade head` before the API starts.

Supabase Auth: set `SUPABASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, `AUTH_REQUIRED=true`. For account deletion in Settings, also set `SUPABASE_SERVICE_ROLE_KEY` on the backend (server only). Add redirect `http://localhost:8501/reset-password` in Supabase dashboard.

`AUTH_REQUIRED=false` skips login for local dev.

## Launch

```bash
./run.sh    # migrations + API :8000, UI http://localhost:8501
./stop.sh
```

Deploy: run `alembic upgrade head` once per release before starting new app instances (release command / CI step — not inside every worker).

Manual:

```bash
alembic upgrade head
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload --reload-dir backend --loop asyncio
cd frontend && npm install && BACKEND_URL=http://localhost:8000 npm run dev -- --port 8501
```

## API

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | Health + index status |
| GET/POST | `/threads` | List / create chats |
| GET/POST | `/threads/{id}/messages` | Messages / RAG chat |
| GET | `/documents` | List indexed files |
| POST | `/documents/upload` | Upload + index |
| DELETE | `/documents/{id}` | Remove a document |

### Upload deduplication

`/documents/upload` fingerprints every file with a SHA-256 content hash (stored in each
chunk's metadata) so re-uploads are handled intelligently instead of stacking
duplicate vectors. The response `status` tells you what happened:

| Situation | `status` | Behavior |
| --------- | -------- | -------- |
| Same name, **identical content** | `unchanged` | Skipped — no re-embedding (saves Gemini quota) |
| Same name, **edited content** | `reindexed` | Old chunks dropped, new ones indexed (clean replace) |
| **New name, identical content** | `duplicate` | **Held — not indexed.** Returns `duplicate_of` so the client can ask the user |
| Brand-new document | `indexed` | Indexed normally |

To index a held duplicate anyway, re-send the request with the form field
`force=true`.

Ragas eval: `AUTH_REQUIRED=false python -m evaluation.eval_pipeline` (local only)
