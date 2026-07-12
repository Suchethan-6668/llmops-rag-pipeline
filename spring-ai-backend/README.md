# spring-ai-backend

Spring Initializr project (Boot **3.5.16**, Java **21**, Spring AI **1.1.8**) with the full LLMOps Advanced RAG API ported from the FastAPI backend.

## Run

### 1. Start ChromaDB (default vector store)

Spring uses Chroma via HTTP (same technology as Python’s embedded `PersistentClient` at `data/chroma`):

```bash
docker run -d --name llmops-chroma -p 8100:8000 \
  -v "$(pwd)/data/chroma:/chroma/chroma" \
  ghcr.io/chroma-core/chroma:latest
```

Use `CHROMA_PORT=8100` so it does not conflict with FastAPI on port 8000.

Spring AI 1.1.x talks to Chroma's **v2 HTTP API** (collection UUIDs). The backend sets `initializeImmediately=true` so the collection ID is resolved before upsert. If uploads fail, add `spring.http.client.factory=simple` (already set in `application.properties`).

**Fallback:** set `VECTOR_STORE_TYPE=simple` to use file-backed `SimpleVectorStore` under `data/chroma/` without Docker.

### 2. Start the API

```bash
cd spring-ai-backend
./mvnw spring-boot:run
```

Or run `com.llmops.SpringAiBackendApplication` from IntelliJ.

- API: http://localhost:8081
- Swagger: http://localhost:8081/swagger-ui.html
- Health: http://localhost:8081/health

Load env from the repo root `.env` (DotenvLoader reads it automatically): `GEMINI_API_KEY`, `DATABASE_URL`, `AUTH_REQUIRED`, `SUPABASE_*`.

### Local without Chroma / without auth

```bash
export AUTH_REQUIRED=false
export VECTOR_STORE_TYPE=simple
# or keep chroma and start Docker; CHROMA_REQUIRE_AVAILABLE=true fails fast if Chroma is down
./mvnw spring-boot:run
```

Optional hardening env vars: `CORS_ALLOWED_ORIGINS`, `SWAGGER_PUBLIC=false`, `TRUST_FORWARDED_HEADERS=true` (only behind a trusted proxy), `CHROMA_REQUIRE_AVAILABLE`.

For local auth-off:

```bash
export AUTH_REQUIRED=false
./mvnw spring-boot:run
```

Point the frontend with `VITE_BACKEND_URL=http://localhost:8081`.

## Parity with FastAPI backend

| Capability | FastAPI | Spring AI |
|------------|---------|-----------|
| 10-step RAG pipeline | ✓ | ✓ |
| ChromaDB per-user collections | ✓ | ✓ (`user_{uuid}`) |
| BM25 + vector hybrid + RRF | ✓ | ✓ |
| FlashRank reranking (ms-marco ONNX) | ✓ | ✓ (inference4j) |
| Phoenix OTLP tracing | ✓ | ✓ |
| Rate limits (30/min chat, 5/min upload) | ✓ | ✓ |
| PDF / TXT / MD ingestion | ✓ | ✓ |

## Key dependencies

- `spring-ai-starter-vector-store-chroma` — ChromaDB HTTP client
- `inference4j-core` — FlashRank ONNX cross-encoder
- `spring-ai-starter-model-google-genai` — Gemini LLM + embeddings

## Layout

```text
spring-ai-backend/
├── mvnw / mvnw.cmd / .mvn/
├── Dockerfile
├── pom.xml
└── src/main/java/com/llmops/
    ├── SpringAiBackendApplication.java
    ├── controller/
    ├── service/rag/          # 10-step pipeline
    ├── instrumentation/      # Phoenix OTLP spans
    ├── config/
    └── ...
```

See **HELP.md** for Spring Initializr notes.
