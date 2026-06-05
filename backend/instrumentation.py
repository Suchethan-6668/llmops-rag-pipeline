"""Arize Phoenix / OpenInference tracing bootstrap.

This module MUST be imported before any LlamaIndex modules are loaded (see the
first line of ``backend/main.py``). Importing it registers an OpenTelemetry
``TracerProvider`` pointed at a local Arize Phoenix collector and instruments
LlamaIndex so that every embedding call, retrieval, and LLM completion is
streamed to the Phoenix UI (http://localhost:6006) as a structured trace.

Design notes
------------
* ``initialize_tracing`` is idempotent: it is safe to call multiple times and
  will only perform the (expensive) registration / instrumentation once.
* If Phoenix or the OpenInference instrumentor are not installed, the backend
  degrades gracefully: tracing is skipped with a warning rather than crashing
  the API. Observability should never take the primary service down.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from backend.config import settings

logger = logging.getLogger("llmops.instrumentation")
logging.basicConfig(level=logging.INFO)

# Module-level guards so repeated imports/calls do not double-instrument.
_TRACER_PROVIDER: Optional[Any] = None
_INSTRUMENTED: bool = False
_PHOENIX_SESSION: Optional[Any] = None


def _is_port_open(host: str, port: int, timeout: float = 0.75) -> bool:
    """Return True if *something* is already listening on ``host:port``.

    Used to detect a Phoenix instance that is already running in another process
    (e.g. a prior ``uvicorn --reload`` worker, or a standalone ``phoenix serve``)
    so we don't try to bind the same ports twice and crash startup.
    """
    import socket

    target = "127.0.0.1" if host in {"0.0.0.0", "::", ""} else host
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        try:
            return sock.connect_ex((target, port)) == 0
        except OSError:
            return False


def _phoenix_ui_port() -> int:
    """Best-effort parse of the Phoenix UI port from the configured endpoint."""
    try:
        from urllib.parse import urlparse

        parsed = urlparse(settings.phoenix_ui_url)
        return parsed.port or 6006
    except Exception:  # noqa: BLE001
        return 6006


def _maybe_launch_local_phoenix() -> None:
    """Launch an embedded Phoenix app if configured and not already running.

    Running ``phoenix serve`` in a separate terminal is the recommended
    production pattern, but for a turnkey local developer experience we can also
    spin up an in-process collector. This is made reload-safe: if a Phoenix
    instance is already listening (another reload worker / standalone server),
    we reuse it instead of trying to bind ports 6006 / 4317 again. Failures here
    are always non-fatal -- observability must never take down the API.
    """
    global _PHOENIX_SESSION

    if not settings.phoenix_launch_local:
        logger.info(
            "PHOENIX_LAUNCH_LOCAL is disabled; expecting an external Phoenix "
            "collector at %s",
            settings.phoenix_collector_endpoint,
        )
        return

    # Reload-safe guard: if Phoenix (or anything) already holds the UI port, do
    # NOT relaunch -- just export traces to the already-running collector.
    ui_port = _phoenix_ui_port()
    if _is_port_open("127.0.0.1", ui_port):
        logger.info(
            "Detected an existing service on port %d; reusing it as the Phoenix "
            "collector instead of launching a new embedded instance.",
            ui_port,
        )
        return

    try:
        import phoenix as px

        # If a session already exists in this process, reuse it.
        active = getattr(px, "active_session", lambda: None)()
        if active is not None:
            _PHOENIX_SESSION = active
            logger.info("Reusing already-active local Phoenix session.")
            return

        _PHOENIX_SESSION = px.launch_app()
        logger.info(
            "Launched embedded Arize Phoenix UI at %s",
            getattr(_PHOENIX_SESSION, "url", settings.phoenix_ui_url),
        )
    except Exception as exc:  # noqa: BLE001 - observability must not crash API
        logger.warning(
            "Could not launch an embedded Phoenix instance (%s). The backend "
            "will still try to export traces to %s. Start Phoenix manually with "
            "`phoenix serve` if needed.",
            exc,
            settings.phoenix_collector_endpoint,
        )


def initialize_tracing() -> Optional[Any]:
    """Register a Phoenix ``TracerProvider`` and instrument LlamaIndex.

    Returns
    -------
    Optional[Any]
        The configured OpenTelemetry ``TracerProvider``, or ``None`` if tracing
        could not be initialized (dependencies missing / collector unavailable).
    """
    global _TRACER_PROVIDER, _INSTRUMENTED

    if _INSTRUMENTED and _TRACER_PROVIDER is not None:
        return _TRACER_PROVIDER

    # 1) Optionally bring up a local Phoenix collector/UI.
    _maybe_launch_local_phoenix()

    # 2) Register an OTel TracerProvider that exports to the Phoenix collector.
    try:
        from phoenix.otel import register

        _TRACER_PROVIDER = register(
            project_name=settings.phoenix_project_name,
            endpoint=f"{settings.phoenix_collector_endpoint.rstrip('/')}/v1/traces",
            # We instrument LlamaIndex explicitly below for clarity / control.
            auto_instrument=False,
            set_global_tracer_provider=True,
        )
        logger.info(
            "Registered Phoenix TracerProvider for project '%s' -> %s",
            settings.phoenix_project_name,
            settings.phoenix_collector_endpoint,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Failed to register Phoenix TracerProvider (%s). Continuing without "
            "distributed tracing.",
            exc,
        )
        _TRACER_PROVIDER = None

    # 3) Instrument LlamaIndex via the OpenInference instrumentor.
    try:
        from openinference.instrumentation.llama_index import LlamaIndexInstrumentor

        if _TRACER_PROVIDER is not None:
            LlamaIndexInstrumentor().instrument(tracer_provider=_TRACER_PROVIDER)
        else:
            LlamaIndexInstrumentor().instrument()
        _INSTRUMENTED = True
        logger.info("LlamaIndex instrumentation enabled (OpenInference).")
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Could not instrument LlamaIndex (%s). RAG calls will run but will "
            "not emit OpenInference spans.",
            exc,
        )

    return _TRACER_PROVIDER


# Initialize tracing at import time so simply importing this module on line 1 of
# ``main.py`` is sufficient to wire up observability before LlamaIndex loads.
tracer_provider: Optional[Any] = initialize_tracing()
