# LLMOps RAG Pipeline

A completely **decoupled, enterprise-grade Retrieval-Augmented Generation (RAG)** stack.

- **Backend (`backend/`)** — FastAPI service owning all AI logic: LlamaIndex
  orchestration, ChromaDB persistence, Google Gemini (LLM + embeddings), and
  Arize Phoenix tracing.
- **Frontend (`frontend/`)** — Streamlit UI that talks to the backend purely
  over HTTP. Zero AI code lives here.
- **Evaluation (`evaluation/`)** — A Ragas harness that queries the live backend
  and scores **Faithfulness** and **Answer Relevance**.

```
.
├── requirements.txt
├── .env.example          # documented config template
├── .env                  # your local secrets (git-ignored)
├── run.sh                # launches backend + frontend together
├── backend/
│   ├── __init__.py
│   ├── config.py         # env + path configuration (single source of truth)
│   ├── instrumentation.py# Arize Phoenix / OpenInference tracing bootstrap
│   ├── rag_engine.py     # LlamaIndex chunking, indexing, querying
│   └── main.py           # FastAPI app: /upload, /query, /documents (list/delete)
├── frontend/
│   └── app.py            # Streamlit dashboard
└── evaluation/
    ├── __init__.py
    ├── test_dataset.json # 5 seed questions + ground truths
    └── eval_pipeline.py  # Ragas Faithfulness + Answer Relevance
```

## Architecture

```
┌──────────────┐      HTTP       ┌─────────────────────────────┐
│  Streamlit   │  /upload /query │        FastAPI backend      │
│  frontend    │ ───────────────▶│  ┌───────────────────────┐  │
│ (frontend/)  │ ◀─────────────── │  │   LlamaIndex engine   │  │
└──────────────┘   JSON answer   │  │  Gemini LLM + Embeds  │  │
        ▲                        │  │  SentenceSplitter     │  │
        │                        │  └──────────┬────────────┘  │
        │                        │             ▼               │
┌──────────────┐                 │      ┌─────────────┐        │
│ Ragas eval   │  /query (HTTP)  │      │  ChromaDB   │        │
│ (evaluation/)│ ───────────────▶│      │ (persistent)│        │
└──────────────┘                 └──────┴──────┬──────┴────────┘
                                    OpenInference│ spans
                                                 ▼
                                       ┌──────────────────┐
                                       │  Arize Phoenix   │
                                       │  :6006 (tracing) │
                                       └──────────────────┘
```

## 1. Setup

```bash
# From the project root
python3 -m venv .venv
source .venv/bin/activate

pip install --upgrade pip
pip install -r requirements.txt

# Configure secrets
cp .env.example .env
# then edit .env and set GEMINI_API_KEY (or GOOGLE_API_KEY) from
# https://aistudio.google.com/app/apikey
```

> **Env compatibility:** `backend/config.py` accepts both naming conventions —
> `GEMINI_API_KEY` / `GOOGLE_API_KEY`, `MODEL_NAME` / `LLM_MODEL`,
> `EMBEDDING_MODEL_NAME` / `EMBEDDING_MODEL`, `UPLOAD_DIRECTORY` / `UPLOAD_DIR`,
> etc. Default models are `models/gemini-2.5-flash` and
> `models/gemini-embedding-001`.

## 2. Launch (the exact execution script)

### Option A — one command (recommended)

```bash
./run.sh
```

This starts the FastAPI backend (which auto-launches an embedded Phoenix UI)
and then the Streamlit frontend, and tears both down on `Ctrl+C`.

### Option B — separate terminals (full control)

```bash
# Terminal 1 — (optional) standalone Phoenix collector + UI
source .venv/bin/activate
phoenix serve            # serves the tracing UI at http://localhost:6006

# Terminal 2 — FastAPI backend (Uvicorn)
source .venv/bin/activate
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 3 — Streamlit frontend
source .venv/bin/activate
streamlit run frontend/app.py --server.port 8501
```

Then open:
- Streamlit UI: http://localhost:8501
- FastAPI docs: http://localhost:8000/docs
- Phoenix tracing: http://localhost:6006

> If you run Phoenix standalone (Option B, Terminal 1), set
> `PHOENIX_LAUNCH_LOCAL="false"` in `.env` so the backend does not also try to
> launch an embedded instance.

## 3. Usage

1. Open the Streamlit UI and upload a PDF/TXT/MD in the sidebar.
2. Ask questions in the chat box — answers are grounded in retrieved context.
3. Watch every embedding / retrieval / LLM call appear as a trace in Phoenix.

## 4. Evaluation (Ragas)

With the backend running and a relevant document indexed (the seed dataset is
about the *"Attention Is All You Need"* Transformer paper):

```bash
source .venv/bin/activate
python -m evaluation.eval_pipeline
```

This calls the live `/query` endpoint for each seed question, computes
**Faithfulness** and **Answer Relevance** with Ragas (using Gemini as the judge),
and writes a Markdown report to `evaluation/results/evaluation_report_<ts>.md`.

## Endpoints

| Method | Path                      | Body / Form              | Description                                      |
| ------ | ------------------------- | ------------------------ | ------------------------------------------------ |
| GET    | `/health`                 | —                        | Liveness + index status                          |
| GET    | `/documents`              | —                        | List all indexed documents (all sessions)        |
| DELETE | `/documents/{file_name}`  | —                        | Remove a document from the index + disk          |
| POST   | `/upload`                 | multipart `file` (+ optional `force`) | Save + index a document. Content-hashed dedup (see below). |
| POST   | `/query`                  | `{ "question": "..." }`  | RAG answer + retrieved contexts                  |

### Upload deduplication

`/upload` fingerprints every file with a SHA-256 content hash (stored in each
chunk's metadata) so re-uploads are handled intelligently instead of stacking
duplicate vectors. The response `status` tells you what happened:

| Situation | `status` | Behavior |
| --------- | -------- | -------- |
| Same name, **identical content** | `unchanged` | Skipped — no re-embedding (saves Gemini quota) |
| Same name, **edited content** | `reindexed` | Old chunks dropped, new ones indexed (clean replace) |
| **New name, identical content** | `duplicate` | **Held — not indexed.** Returns `duplicate_of` so the client can ask the user |
| Brand-new document | `indexed` | Indexed normally |

To index a held duplicate anyway, re-send the request with the form field
`force=true`. In the Streamlit UI this is surfaced as an **"Index anyway / Cancel"**
prompt. The `duplicate_of` array lists any existing documents that share the same
content.
