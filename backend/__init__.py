"""Backend package: FastAPI API layer for the LLMOps RAG pipeline.

Contains:
    - config:           environment + path configuration (single source of truth)
    - instrumentation:  Arize Phoenix / OpenInference tracing bootstrap
    - rag_engine:       LlamaIndex + ChromaDB + Gemini orchestration
    - main:             FastAPI application exposing /upload and /query
"""

__all__ = ["config", "instrumentation", "rag_engine", "main"]
__version__ = "1.0.0"
