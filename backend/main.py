from __future__ import annotations

import logging
import socket
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy.exc import DBAPIError, OperationalError

from backend.config import settings
from backend.db.session import database_health, verify_database
from backend.instrumentation import ensure_tracing, tracing_status
from backend.logging_config import setup_logging
from backend.rate_limit import limiter
from backend.rag_engine import get_rag_engine
from backend.routers.account import router as account_router
from backend.routers.documents import router as documents_router
from backend.routers.evaluation import router as evaluation_router
from backend.routers.threads import router as threads_router
from backend.schemas.health import HealthResponse
from backend.users import ensure_default_user

setup_logging()
logger = logging.getLogger("llmops.api")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    ensure_tracing()
    try:
        db = await verify_database()
        logger.info("PostgreSQL ready (%s).", db["host"])
        await ensure_default_user()
    except Exception as exc:  # noqa: BLE001
        logger.error("PostgreSQL unavailable at startup: %s", exc)

    try:
        get_rag_engine().warmup()
        logger.info("RAG engine ready.")
    except Exception as exc:  # noqa: BLE001
        logger.warning("RAG engine deferred until first use: %s", exc)

    yield


app = FastAPI(
    title="LLMOps RAG API",
    description="Threads + documents RAG (LlamaIndex, ChromaDB, Gemini).",
    version="2.0.0",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(threads_router)
app.include_router(documents_router)
app.include_router(account_router)
app.include_router(evaluation_router)


@app.exception_handler(OperationalError)
@app.exception_handler(DBAPIError)
@app.exception_handler(ConnectionError)
@app.exception_handler(socket.gaierror)
async def database_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.warning("Database request failed: %s", exc)
    return JSONResponse(
        status_code=503,
        content={"detail": "Database unavailable. Check network and DATABASE_URL."},
    )


@app.get("/")
def root() -> dict[str, str]:
    return {
        "service": "LLMOps RAG API",
        "version": "2.0.0",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    db = await database_health()
    try:
        index_status: dict[str, Any] = {
            **get_rag_engine().status(),
            "phoenix": tracing_status(),
            "database": db,
        }
    except Exception as exc:  # noqa: BLE001
        index_status = {
            "error": str(exc),
            "phoenix": tracing_status(),
            "database": db,
        }
    return HealthResponse(
        status="ok" if db.get("ok") else "degraded",
        backend_url=settings.backend_url,
        phoenix_ui_url=settings.phoenix_ui_url,
        index=index_status,
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host=settings.backend_host,
        port=settings.backend_port,
        reload=False,
        loop="asyncio",
        log_level="warning",
        access_log=False,
    )
