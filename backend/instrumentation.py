from __future__ import annotations

import logging
import os
import socket
import time
from typing import Any
from urllib.parse import urlparse

from backend.config import settings

logger = logging.getLogger("llmops.instrumentation")

_TRACER_PROVIDER: Any | None = None
_INSTRUMENTED = False
_PHOENIX_SESSION: Any | None = None
_COLLECTOR_ENDPOINT: str | None = None


def _is_port_open(host: str, port: int, timeout: float = 0.75) -> bool:
    target = "127.0.0.1" if host in {"0.0.0.0", "::", ""} else host
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        try:
            return sock.connect_ex((target, port)) == 0
        except OSError:
            return False


def _wait_for_port(port: int, timeout_sec: float = 30.0) -> bool:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if _is_port_open("127.0.0.1", port):
            return True
        time.sleep(0.25)
    return False


def _phoenix_ui_port() -> int:
    try:
        parsed = urlparse(settings.phoenix_ui_url)
        return parsed.port or 6006
    except Exception:  # noqa: BLE001
        return 6006


def _collector_endpoint() -> str:
    if _COLLECTOR_ENDPOINT:
        return _COLLECTOR_ENDPOINT
    base = settings.phoenix_collector_endpoint.rstrip("/")
    return f"{base}/v1/traces"


def _maybe_launch_local_phoenix() -> str | None:
    global _PHOENIX_SESSION

    if not settings.phoenix_launch_local:
        return None

    ui_port = _phoenix_ui_port()
    if _is_port_open("127.0.0.1", ui_port):
        return f"http://127.0.0.1:{ui_port}"

    # Avoid Phoenix warning: embedded app + PHOENIX_COLLECTOR_ENDPOINT in env.
    os.environ.pop("PHOENIX_COLLECTOR_ENDPOINT", None)

    try:
        import phoenix as px

        active = getattr(px, "active_session", lambda: None)()
        if active is not None:
            _PHOENIX_SESSION = active
        else:
            _PHOENIX_SESSION = px.launch_app()
            if not _wait_for_port(ui_port):
                logger.warning("Phoenix UI did not open on port %d in time.", ui_port)
                return None

        url = getattr(_PHOENIX_SESSION, "url", None) or settings.phoenix_ui_url
        logger.info("Phoenix UI at %s", url)
        parsed = urlparse(str(url))
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or ui_port
        return f"http://{host}:{port}"
    except Exception as exc:  # noqa: BLE001
        logger.warning("Embedded Phoenix unavailable (%s).", exc)
        return None


def ensure_tracing() -> Any | None:
    """Idempotent: launch Phoenix (optional) and wire OpenTelemetry + LlamaIndex."""
    global _TRACER_PROVIDER, _INSTRUMENTED, _COLLECTOR_ENDPOINT

    if _INSTRUMENTED:
        return _TRACER_PROVIDER

    launched_base = _maybe_launch_local_phoenix()
    if launched_base:
        _COLLECTOR_ENDPOINT = f"{launched_base.rstrip('/')}/v1/traces"
    else:
        ui_port = _phoenix_ui_port()
        if not _is_port_open("127.0.0.1", ui_port):
            logger.info(
                "Phoenix not reachable on port %d; tracing disabled. "
                "Set PHOENIX_LAUNCH_LOCAL=true or run `phoenix serve`.",
                ui_port,
            )
            return None
        _COLLECTOR_ENDPOINT = _collector_endpoint()

    try:
        from phoenix.otel import register

        _TRACER_PROVIDER = register(
            project_name=settings.phoenix_project_name,
            endpoint=_COLLECTOR_ENDPOINT,
            batch=True,
            auto_instrument=False,
            set_global_tracer_provider=True,
            verbose=False,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Phoenix TracerProvider failed (%s).", exc)
        _TRACER_PROVIDER = None
        return None

    try:
        from openinference.instrumentation.llama_index import LlamaIndexInstrumentor

        if _TRACER_PROVIDER is not None:
            LlamaIndexInstrumentor().instrument(tracer_provider=_TRACER_PROVIDER)
        else:
            LlamaIndexInstrumentor().instrument()
        _INSTRUMENTED = True
        logger.info(
            "Phoenix tracing connected (project=%s, endpoint=%s).",
            settings.phoenix_project_name,
            _COLLECTOR_ENDPOINT,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("LlamaIndex instrumentation failed (%s).", exc)

    return _TRACER_PROVIDER


def tracing_status() -> dict[str, Any]:
    ui_port = _phoenix_ui_port()
    reachable = _is_port_open("127.0.0.1", ui_port)
    return {
        "enabled": _INSTRUMENTED,
        "ui_reachable": reachable,
        "ui_url": settings.phoenix_ui_url,
        "collector_endpoint": _COLLECTOR_ENDPOINT,
        "project": settings.phoenix_project_name if _INSTRUMENTED else None,
    }
