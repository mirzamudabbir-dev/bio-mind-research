"""Supabase Auth token verification for BioMind FastAPI endpoints.

Calls Supabase Auth's `/auth/v1/user` endpoint with the user's Bearer token
and the project publishable key. This works safely with both legacy HS256 and
newer asymmetric ES256/RS256 Supabase signing keys with zero extra libraries.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Callable


class AuthenticationError(PermissionError):
    """Raised when a login token is missing, invalid, or expired."""


@dataclass(frozen=True)
class AuthenticatedUser:
    """Verified Supabase Auth identity for the current API request."""

    user_id: str
    email: str
    display_name: str | None = None
    email_verified: bool = True


class SupabaseTokenVerifier:
    """Verifies Bearer JWTs against Supabase Auth (injectable for offline tests)."""

    def __init__(
        self,
        *,
        supabase_url: str | None = None,
        publishable_key: str | None = None,
        timeout_seconds: float = 10.0,
        http_get: Callable[..., Any] | None = None,
    ) -> None:
        self.supabase_url = (supabase_url or os.environ.get("SUPABASE_URL", "")).strip().rstrip("/")
        self.publishable_key = (
            publishable_key
            or os.environ.get("SUPABASE_PUBLISHABLE_KEY", "")
            or os.environ.get("VITE_SUPABASE_PUBLISHABLE_KEY", "")
        ).strip()
        self.timeout_seconds = timeout_seconds
        self._http_get = http_get

    def verify_bearer_header(self, authorization: str | None) -> AuthenticatedUser:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise AuthenticationError("Please sign in first (missing login token).")
        token = authorization.split(" ", 1)[1].strip()
        if not token:
            raise AuthenticationError("Login token is empty.")
        return self.verify_token(token)

    def verify_token(self, access_token: str) -> AuthenticatedUser:
        if not self.supabase_url or not self.publishable_key:
            raise AuthenticationError(
                "Server auth is not configured (set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY)."
            )
        import requests

        get_fn = self._http_get or requests.get
        resp = get_fn(
            f"{self.supabase_url}/auth/v1/user",
            headers={
                "Authorization": f"Bearer {access_token}",
                "apikey": self.publishable_key,
            },
            timeout=self.timeout_seconds,
        )
        status = getattr(resp, "status_code", 200)
        if status in {401, 403}:
            raise AuthenticationError("Your login session expired or is invalid. Please sign in again.")
        if status >= 400:
            raise AuthenticationError(f"Could not verify login token (HTTP {status}).")

        payload = resp.json()
        user_id = str(payload.get("id") or "").strip()
        email = str(payload.get("email") or "").strip().lower()
        meta = payload.get("user_metadata") or {}
        display_name = str(meta.get("display_name") or "").strip() or None
        email_verified = bool(payload.get("email_confirmed_at") or payload.get("confirmed_at"))
        if not user_id or not email:
            raise AuthenticationError("Login response did not include user ID and email.")
        return AuthenticatedUser(
            user_id=user_id,
            email=email,
            display_name=display_name,
            email_verified=email_verified,
        )
