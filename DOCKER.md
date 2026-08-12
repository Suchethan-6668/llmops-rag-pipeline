# Docker — exclusive backend & frontend images

Backend and frontend are **independent images**. Deploy them to different clouds (API on Render/Fly/Cloud Run, UI on Vercel/Netlify/S3+CDN, etc.). `docker-compose.yml` is only for local full-stack convenience.

---

## Image layout

| Piece | Path | Build context | Couples to |
|-------|------|---------------|------------|
| Backend | `backend/Dockerfile` | **repo root** | Postgres (+ optional Phoenix) via env |
| Frontend | `frontend/Dockerfile` | **`frontend/`** | Backend **URL only** (build arg) |

Root `Dockerfile` was removed on purpose — do not put a shared image at the repo root.

---

## Backend only (any cloud)

```bash
# from repo root
docker build -f backend/Dockerfile -t llmops-backend:latest .

docker run --rm -p 8000:8000 \
  -e GEMINI_API_KEY=... \
  -e DATABASE_URL=postgresql+asyncpg://USER:PASS@HOST:5432/DB \
  -e AUTH_REQUIRED=false \
  -e PHOENIX_LAUNCH_LOCAL=false \
  llmops-backend:latest
```

Push example:

```bash
docker tag llmops-backend:latest YOUR_REGISTRY/llmops-backend:latest
docker push YOUR_REGISTRY/llmops-backend:latest
```

**Required env:** `DATABASE_URL`, `GEMINI_API_KEY` or `GOOGLE_API_KEY`  
**Useful env:** `AUTH_REQUIRED`, `SUPABASE_*`, `RERANK_MODEL`, `PHOENIX_COLLECTOR_ENDPOINT`, volume for `/app/data`

Health: `GET http://HOST:8000/health`  
Docs: `http://HOST:8000/docs`

Entrypoint runs Alembic migrations then Uvicorn.

---

## Frontend only (any cloud)

Bake the **public API origin** at build time (browser calls it directly; no nginx→backend proxy):

```bash
cd frontend

docker build -t llmops-frontend:latest \
  --build-arg VITE_BACKEND_URL=https://api.your-backend.example.com \
  .

# optional auth
#   --build-arg VITE_SUPABASE_URL=https://xxx.supabase.co \
#   --build-arg VITE_SUPABASE_ANON_KEY=...

docker run --rm -p 8501:80 llmops-frontend:latest
```

From repo root:

```bash
docker build -f frontend/Dockerfile -t llmops-frontend:latest \
  --build-arg VITE_BACKEND_URL=https://api.your-backend.example.com \
  ./frontend
```

Push example:

```bash
docker tag llmops-frontend:latest YOUR_REGISTRY/llmops-frontend:latest
docker push YOUR_REGISTRY/llmops-frontend:latest
```

**CORS:** FastAPI currently allows all origins (`backend/main.py`). For production lock-down, restrict `allow_origins` to your frontend domain.

---

## Local full stack (optional)

```bash
cp .env.example .env   # set GEMINI_API_KEY / GOOGLE_API_KEY
docker compose up --build
```

| URL | Service |
|-----|---------|
| http://localhost:8501 | Frontend |
| http://localhost:8000 | Backend |
| http://localhost:8000/docs | OpenAPI |
| http://localhost:6006 | Phoenix |
| localhost:5433 | Postgres (host map) |

Compose builds:

- `backend` → `backend/Dockerfile` (context `.`)
- `frontend` → `frontend/Dockerfile` with `VITE_BACKEND_URL=http://localhost:8000`

Stop: `docker compose down` · wipe: `docker compose down -v`

---

## Split-cloud checklist

1. Provision managed Postgres; set `DATABASE_URL` on the **backend** service only.  
2. Deploy **backend** image; note its HTTPS URL.  
3. Rebuild **frontend** with `--build-arg VITE_BACKEND_URL=<that HTTPS URL>`.  
4. Deploy frontend image / static hosting.  
5. Confirm `curl https://API/health` and UI chat/upload.  
6. (Optional) Point `PHOENIX_COLLECTOR_ENDPOINT` at a Phoenix host; set `PHOENIX_LAUNCH_LOCAL=false`.

---

## Smoke tests

```bash
# Backend
curl -s https://API_HOST/health | jq .status

# Frontend talks to API (browser network tab) OR:
THREAD=$(curl -s -X POST https://API_HOST/threads \
  -H 'Content-Type: application/json' -d '{"title":"t"}' | jq -r .id)
curl -s -X POST "https://API_HOST/threads/$THREAD/messages" \
  -H 'Content-Type: application/json' \
  -d '{"content":"hello","use_history":false}' | jq .query_trace.intent
```

Local compose: see earlier guide sections in git history / README quick start.

---

## Troubleshooting

| Issue | Fix |
|-------|-----|
| Frontend calls wrong host | Rebuild with correct `VITE_BACKEND_URL` (Vite inlines at build) |
| CORS errors in browser | Allow frontend origin on FastAPI |
| Backend DB refused | Check `DATABASE_URL` host from container/cloud network |
| Rerank fails | `RERANK_MODEL=ms-marco-TinyBERT-L-2-v2` |
| Old root Dockerfile | Removed — use `backend/Dockerfile` / `frontend/Dockerfile` only |
