from __future__ import annotations

import logging
import socket
import ssl
from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

import certifi
from sqlalchemy import text

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from backend.config import settings

logger = logging.getLogger("llmops.db")

_engine: AsyncEngine | None = None
async_session_factory: async_sessionmaker[AsyncSession] | None = None

_CONNECT_TIMEOUT_SEC = 15
_COMMAND_TIMEOUT_SEC = 30

_SUPABASE_CA_PATH = Path(__file__).resolve().parent / "certs" / "supabase-prod-ca-2021.pem"


def _is_supabase_host(host: str) -> bool:
    lowered = host.lower()
    return "supabase.com" in lowered or "supabase.co" in lowered


def _build_ssl_context(*, verify: bool, host: str = "") -> ssl.SSLContext:
    if not verify:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        logger.warning(
            "DATABASE_SSL_VERIFY=false: connecting without TLS certificate verification."
        )
        return ctx

    ctx = ssl.create_default_context(cafile=certifi.where())
    if _is_supabase_host(host) and _SUPABASE_CA_PATH.is_file():
        # Supabase pooler certs chain to a private root not in Mozilla's CA bundle.
        ctx.load_verify_locations(cafile=str(_SUPABASE_CA_PATH))
        if hasattr(ssl, "VERIFY_X509_STRICT"):
            # Python 3.13+ rejects Supabase's root CA without keyUsage extension.
            ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return ctx


def database_host(raw_url: str | None = None) -> str:
    host = urlparse(raw_url or settings.database_url).hostname or ""
    if not host:
        raise ValueError("DATABASE_URL is missing a hostname.")
    return host


def _preflight_dns(host: str) -> None:
    try:
        socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ConnectionError(
            f"Cannot resolve database host {host!r}. Check network/DNS or DATABASE_URL."
        ) from exc


def prepare_database_url(raw_url: str) -> tuple[str, dict]:
    parsed = urlparse(raw_url)
    query = parse_qs(parsed.query, keep_blank_values=False)

    ssl_mode = (query.pop("sslmode", [""])[0] or "").lower()
    ssl_param = (query.pop("ssl", [""])[0] or "").lower()
    host = (parsed.hostname or "").lower()

    needs_ssl = (
        "neon.tech" in host
        or "supabase.com" in host
        or "supabase.co" in host
        or ssl_mode in {"require", "verify-ca", "verify-full", "prefer"}
        or ssl_param in {"require", "true", "1", "yes"}
    )

    clean_query = urlencode({k: v[-1] for k, v in query.items()})
    clean_url = urlunparse(parsed._replace(query=clean_query))

    connect_args: dict = {
        "timeout": _CONNECT_TIMEOUT_SEC,
        "command_timeout": _COMMAND_TIMEOUT_SEC,
    }
    if needs_ssl:
        connect_args["ssl"] = _build_ssl_context(
            verify=settings.database_ssl_verify,
            host=host,
        )

    engine_kwargs: dict = {
        "echo": False,
        "pool_pre_ping": True,
        "pool_timeout": _CONNECT_TIMEOUT_SEC,
        "connect_args": connect_args,
    }
    return clean_url, engine_kwargs


def get_db_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        db_url, engine_kwargs = prepare_database_url(settings.database_url)
        host = database_host(db_url)
        _preflight_dns(host)
        logger.info("PostgreSQL → %s", host)
        _engine = create_async_engine(db_url, **engine_kwargs)
    return _engine


async def verify_database() -> dict[str, str | bool]:
    host = database_host()
    engine = get_db_engine()
    async with engine.connect() as conn:
        value = (await conn.execute(text("SELECT 1"))).scalar_one()
    return {"ok": value == 1, "host": host}


async def database_health() -> dict[str, str | bool]:
    try:
        return await verify_database()
    except Exception as exc:  # noqa: BLE001
        host = database_host()
        return {"ok": False, "host": host, "error": str(exc)}


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global async_session_factory
    if async_session_factory is None:
        async_session_factory = async_sessionmaker(
            get_db_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return async_session_factory


async def get_db() -> AsyncIterator[AsyncSession]:
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
