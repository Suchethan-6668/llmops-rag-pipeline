"""Validate Supabase-issued JWT access tokens for FastAPI."""

from __future__ import annotations

import logging
from typing import Any

import jwt
from fastapi import HTTPException, status
from jwt import PyJWKClient

from backend.config import settings

logger = logging.getLogger("llmops.auth")

_HS256 = "HS256"
_ASYMMETRIC_ALGS = ("ES256", "RS256", "EdDSA")

_jwk_client: PyJWKClient | None = None
_jwk_client_url: str | None = None


def _decode_options() -> dict[str, Any]:
    return {"require": ["sub", "exp"]}


def _jwks_url() -> str:
    base = settings.supabase_url.strip().rstrip("/")
    if not base:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SUPABASE_URL is not configured on the server.",
        )
    return f"{base}/auth/v1/.well-known/jwks.json"


def _get_jwk_client() -> PyJWKClient:
    global _jwk_client, _jwk_client_url
    url = _jwks_url()
    if _jwk_client is None or _jwk_client_url != url:
        _jwk_client = PyJWKClient(url, cache_keys=True)
        _jwk_client_url = url
    return _jwk_client


def _verify_hs256(token: str) -> dict[str, Any]:
    secret = settings.supabase_jwt_secret.strip()
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SUPABASE_JWT_SECRET is not configured on the server.",
        )
    return jwt.decode(
        token,
        secret,
        algorithms=[_HS256],
        audience="authenticated",
        options=_decode_options(),
    )


def _verify_jwks(token: str, *, algorithms: list[str]) -> dict[str, Any]:
    client = _get_jwk_client()
    signing_key = client.get_signing_key_from_jwt(token)
    return jwt.decode(
        token,
        signing_key.key,
        algorithms=algorithms,
        audience="authenticated",
        options=_decode_options(),
    )


def _raise_auth_error(exc: Exception) -> None:
    if isinstance(exc, jwt.ExpiredSignatureError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please sign in again.",
        ) from exc
    logger.debug("JWT validation failed: %s", exc)
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired access token.",
    ) from exc


def verify_supabase_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a Supabase Auth JWT (ES256 via JWKS or legacy HS256)."""
    if not settings.supabase_url.strip() and not settings.supabase_jwt_secret.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured on the server.",
        )

    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        _raise_auth_error(exc)

    alg = header.get("alg") or ""

    try:
        if alg == _HS256:
            return _verify_hs256(token)

        if alg in _ASYMMETRIC_ALGS and settings.supabase_url.strip():
            return _verify_jwks(token, algorithms=[alg])

        # Fallback: try JWKS (new Supabase projects), then HS256 (legacy).
        if settings.supabase_url.strip():
            try:
                return _verify_jwks(token, algorithms=list(_ASYMMETRIC_ALGS))
            except jwt.PyJWTError:
                pass

        if settings.supabase_jwt_secret.strip():
            return _verify_hs256(token)

        raise jwt.InvalidTokenError(f"Unsupported JWT algorithm: {alg or 'unknown'}")
    except HTTPException:
        raise
    except jwt.PyJWTError as exc:
        _raise_auth_error(exc)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired access token.",
    )
