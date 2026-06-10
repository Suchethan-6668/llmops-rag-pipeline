from __future__ import annotations

import logging

import requests
from fastapi import HTTPException, status

from backend.config import settings

logger = logging.getLogger("llmops.supabase_admin")


def delete_supabase_auth_user(supabase_user_id: str) -> None:
    base_url = settings.supabase_url.strip().rstrip("/")
    service_key = settings.supabase_service_role_key.strip()
    if not base_url or not service_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Account deletion is not configured. Set SUPABASE_URL and "
                "SUPABASE_SERVICE_ROLE_KEY on the server."
            ),
        )

    url = f"{base_url}/auth/v1/admin/users/{supabase_user_id}"
    headers = {
        "Authorization": f"Bearer {service_key}",
        "apikey": service_key,
    }
    try:
        response = requests.delete(url, headers=headers, timeout=30)
    except requests.RequestException as exc:
        logger.exception("Supabase admin delete failed for user %s", supabase_user_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not reach Supabase to delete the auth account.",
        ) from exc

    if response.status_code not in (200, 204):
        detail = "Could not delete the auth account."
        try:
            payload = response.json()
            if isinstance(payload, dict) and payload.get("msg"):
                detail = str(payload["msg"])
        except ValueError:
            pass
        logger.warning(
            "Supabase admin delete returned %s for user %s: %s",
            response.status_code,
            supabase_user_id,
            response.text[:300],
        )
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail)
