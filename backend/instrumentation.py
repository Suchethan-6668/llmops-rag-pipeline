from __future__ import annotations

import logging
import os
import socket
import time
from collections.abc import Callable
from typing import Any, TypeVar
from urllib.parse import urlparse

from backend.config import settings

logger = logging.getLogger("llmops.instrumentation")

_TRACER_PROVIDER: Any | None = None
_INSTRUMENTED = False
_PHOENIX_SESSION: Any | None = None
_COLLECTOR_ENDPOINT: str | None = None

T = TypeVar("T")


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


def get_tracer(name: str = "llmops"):
    """Return an OpenTelemetry tracer (no-op until provider is registered)."""
    from opentelemetry import trace

    return trace.get_tracer(name)


_OI_MAX_IO = 8000


def _truncate_oi(value: str, limit: int = _OI_MAX_IO) -> str:
    text = value if isinstance(value, str) else str(value)
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 3)] + "..."


def annotate_openinference_span(
    span: Any,
    *,
    kind: str = "CHAIN",
    input_value: str | None = None,
    output_value: str | None = None,
    status_ok: bool | None = None,
) -> None:
    """Attach OpenInference attrs so Phoenix shows Kind / Input / Output.

    Plain OTEL attributes (e.g. ``rag.question``) do not populate Phoenix's
    Input/Output columns — those read ``input.value`` / ``output.value`` and
    ``openinference.span.kind``.
    """
    if span is None:
        return
    try:
        span.set_attribute("openinference.span.kind", kind.upper())
        if input_value is not None:
            span.set_attribute("input.value", _truncate_oi(input_value))
            span.set_attribute("input.mime_type", "text/plain")
        if output_value is not None:
            span.set_attribute("output.value", _truncate_oi(output_value))
            span.set_attribute("output.mime_type", "text/plain")
        if status_ok is not None:
            from opentelemetry.trace import Status, StatusCode

            span.set_status(Status(StatusCode.OK if status_ok else StatusCode.ERROR))
    except Exception:  # noqa: BLE001
        logger.debug("Failed to annotate OpenInference span attributes.", exc_info=True)


def attach_current_otel_context(fn: Callable[[], T]) -> Callable[[], T]:
    """Capture the current OTEL context and re-attach it when ``fn`` runs.

    Required for ``asyncio.to_thread``: ContextVars (and OTEL spans) do not
    cross thread boundaries unless explicitly attached. Without this, LlamaIndex
    spans become orphan root spans in Phoenix (``parent_id is None``).
    """
    from opentelemetry import context as otel_context

    parent_ctx = otel_context.get_current()

    def _runner() -> T:
        token = otel_context.attach(parent_ctx)
        try:
            return fn()
        finally:
            otel_context.detach(token)

    return _runner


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
        configured = settings.phoenix_collector_endpoint.strip()
        ui_port = _phoenix_ui_port()
        local_ui_up = _is_port_open("127.0.0.1", ui_port)

        if configured and not settings.phoenix_launch_local:
            # Sidecar / Docker Compose Phoenix (e.g. http://phoenix:6006).
            _COLLECTOR_ENDPOINT = f"{configured.rstrip('/')}/v1/traces"
            logger.info(
                "Using external Phoenix collector at %s",
                _COLLECTOR_ENDPOINT,
            )
        elif local_ui_up:
            _COLLECTOR_ENDPOINT = _collector_endpoint()
        else:
            logger.info(
                "Phoenix not reachable on port %d; tracing disabled. "
                "Set PHOENIX_LAUNCH_LOCAL=true or run `phoenix serve` / Compose phoenix service.",
                ui_port,
            )
            return None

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

        instrumentor = LlamaIndexInstrumentor()
        if getattr(instrumentor, "is_instrumented_by_opentelemetry", False):
            try:
                instrumentor.uninstrument()
            except Exception:  # noqa: BLE001
                pass

        if _TRACER_PROVIDER is not None:
            instrumentor.instrument(tracer_provider=_TRACER_PROVIDER)
        else:
            instrumentor.instrument()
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
    if not reachable and _COLLECTOR_ENDPOINT:
        try:
            parsed = urlparse(_COLLECTOR_ENDPOINT)
            host = parsed.hostname or ""
            port = parsed.port or 6006
            if host and host not in {"127.0.0.1", "localhost"}:
                reachable = _is_port_open(host, port)
        except Exception:  # noqa: BLE001
            reachable = _INSTRUMENTED
    return {
        "enabled": _INSTRUMENTED,
        "ui_reachable": reachable or _INSTRUMENTED,
        "ui_url": settings.phoenix_ui_url,
        "collector_endpoint": _COLLECTOR_ENDPOINT,
        "project": settings.phoenix_project_name if _INSTRUMENTED else None,
    }
