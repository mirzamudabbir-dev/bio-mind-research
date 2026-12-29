"""Unit tests for secure single-use Gmail invite links and anti-squatting checks."""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from apps.api.app.main import create_app
from biomind.auth import AuthenticatedUser, AuthenticationError, SupabaseTokenVerifier
from biomind.email import GmailInviteMailer, InviteEmailConfig, build_invite_url
from biomind.persistence.workspace import (
    PostgresWorkspaceStore,
    generate_invite_token,
    hash_invite_token,
)


@dataclass
class _FakeResp:
    status_code: int = 200
    payload: dict[str, Any] | None = None

    def json(self) -> dict[str, Any]:
        return self.payload or {}


class _FakeAuthVerifier(SupabaseTokenVerifier):
    def __init__(self, users: dict[str, AuthenticatedUser]) -> None:
        super().__init__(supabase_url="https://example.supabase.co", publishable_key="pk_test")
        self._users = users

    def verify_token(self, access_token: str) -> AuthenticatedUser:
        if access_token not in self._users:
            raise AuthenticationError("Invalid token")
        return self._users[access_token]


class _FakeMailer:
    def __init__(self, *, configured: bool = True, fail: bool = False) -> None:
        self.configured = configured
        self.fail = fail
        self.sent: list[dict[str, Any]] = []

    def build_invite_url(self, raw_token: str) -> str:
        return build_invite_url(raw_token, app_url="https://biomind-lab.pages.dev")

    def send_project_invite(self, **kwargs: Any) -> dict[str, Any]:
        if not self.configured:
            return {"sent": False, "error": "Gmail SMTP is not configured."}
        if self.fail:
            return {"sent": False, "error": "SMTPAuthenticationError: bad app password"}
        self.sent.append(kwargs)
        return {"sent": True, "error": None}


class _InMemoryInviteStore:
    """Mimics PostgresWorkspaceStore's exact hashed single-use invite semantics."""

    def __init__(self) -> None:
        self.profiles: dict[str, dict[str, Any]] = {}
        self.projects: dict[int, dict[str, Any]] = {}
        self.members: dict[int, list[dict[str, Any]]] = {}
        self._next_pid = 1
        self._next_mid = 1

    def get_or_upsert_profile(self, *, user_id: str, email: str, display_name: str | None = None):
        prof = self.profiles.setdefault(
            user_id,
            {"id": user_id, "email": email.lower(), "display_name": display_name or email.split("@")[0]},
        )
        # Crucially: does NOT auto-link pending project invites by email!
        return prof

    def create_project(self, *, owner_id: str, owner_email: str, name: str, description: str | None = None):
        pid = self._next_pid
        self._next_pid += 1
        self.projects[pid] = {"id": pid, "name": name, "description": description, "owner_id": owner_id}
        mid = self._next_mid
        self._next_mid += 1
        self.members[pid] = [
            {
                "id": mid,
                "email": owner_email.lower(),
                "role": "owner",
                "status": "active",
                "user_id": owner_id,
                "invite_token_hash": None,
                "invite_expires_at": None,
            }
        ]
        return {**self.projects[pid], "role": "owner"}

    def get_user_project_role(self, *, project_id: int, user_id: str):
        for m in self.members.get(project_id, []):
            if m["user_id"] == user_id and m["status"] == "active":
                return m["role"]
        return None

    def get_project_detail(self, *, project_id: int, user_id: str):
        role = self.get_user_project_role(project_id=project_id, user_id=user_id)
        if role is None:
            return None
        return {
            **self.projects[project_id],
            "role": role,
            "members": [
                {
                    "id": m["id"],
                    "email": m["email"],
                    "role": m["role"],
                    "status": m["status"],
                    "user_id": m["user_id"],
                    "display_name": None,
                    "expires_at": m["invite_expires_at"].isoformat() if m["invite_expires_at"] else None,
                }
                for m in self.members[project_id]
            ],
            "sessions": [],
            "documents": [],
        }

    def invite_member(self, *, project_id: int, inviter_user_id: str, email: str, role: str = "editor"):
        if role not in {"editor", "viewer"}:
            raise ValueError("Invited role must be 'editor' or 'viewer'.")
        if self.get_user_project_role(project_id=project_id, user_id=inviter_user_id) not in {"owner", "editor"}:
            raise PermissionError("Forbidden")
        if project_id not in self.projects:
            raise LookupError("Project not found.")
        clean_email = email.strip().lower()
        for m in self.members[project_id]:
            if m["email"] == clean_email:
                if m["status"] == "active":
                    if m["role"] == "owner":
                        raise ValueError("Cannot change owner role.")
                    m["role"] = role
                    return {
                        "id": m["id"],
                        "email": m["email"],
                        "role": m["role"],
                        "status": m["status"],
                        "user_id": m["user_id"],
                        "project_name": self.projects[project_id]["name"],
                        "expires_at": None,
                        "already_active": True,
                        "_raw_token": None,
                    }
                raw = generate_invite_token()
                exp = datetime.now(timezone.utc) + timedelta(days=7)
                m["role"] = role
                m["invite_token_hash"] = hash_invite_token(raw)
                m["invite_expires_at"] = exp
                return {
                    "id": m["id"],
                    "email": m["email"],
                    "role": m["role"],
                    "status": "invited",
                    "user_id": None,
                    "project_name": self.projects[project_id]["name"],
                    "expires_at": exp.isoformat(),
                    "already_active": False,
                    "_raw_token": raw,
                }
        raw = generate_invite_token()
        exp = datetime.now(timezone.utc) + timedelta(days=7)
        mid = self._next_mid
        self._next_mid += 1
        entry = {
            "id": mid,
            "email": clean_email,
            "role": role,
            "status": "invited",
            "user_id": None,
            "invite_token_hash": hash_invite_token(raw),
            "invite_expires_at": exp,
        }
        self.members[project_id].append(entry)
        return {
            "id": mid,
            "email": clean_email,
            "role": role,
            "status": "invited",
            "user_id": None,
            "project_name": self.projects[project_id]["name"],
            "expires_at": exp.isoformat(),
            "already_active": False,
            "_raw_token": raw,
        }

    def resend_invite(self, *, project_id: int, inviter_user_id: str, member_id: int):
        if self.get_user_project_role(project_id=project_id, user_id=inviter_user_id) not in {"owner", "editor"}:
            raise PermissionError("Forbidden")
        for m in self.members.get(project_id, []):
            if m["id"] == member_id:
                if m["status"] != "invited":
                    raise ValueError("Already joined.")
                raw = generate_invite_token()
                exp = datetime.now(timezone.utc) + timedelta(days=7)
                m["invite_token_hash"] = hash_invite_token(raw)
                m["invite_expires_at"] = exp
                return {
                    "id": m["id"],
                    "email": m["email"],
                    "role": m["role"],
                    "status": "invited",
                    "user_id": None,
                    "project_name": self.projects[project_id]["name"],
                    "expires_at": exp.isoformat(),
                    "already_active": False,
                    "_raw_token": raw,
                }
        raise LookupError("Invite not found.")

    def _find_by_token(self, raw_token: str):
        th = hash_invite_token(raw_token.strip())
        for pid, mems in self.members.items():
            for m in mems:
                if m["status"] == "invited" and m["invite_token_hash"] == th:
                    return pid, m
        return None, None

    def get_invite_preview(self, raw_token: str):
        pid, m = self._find_by_token(raw_token)
        if m is None or pid is None:
            return None
        exp = m["invite_expires_at"]
        return {
            "project_name": self.projects[pid]["name"],
            "invited_email": m["email"],
            "role": m["role"],
            "expires_at": exp.isoformat(),
            "expired": exp < datetime.now(timezone.utc),
        }

    def accept_invite(self, *, raw_token: str, user_id: str, user_email: str, email_verified: bool):
        if not email_verified:
            raise PermissionError("Please confirm your email address first.")
        pid, m = self._find_by_token(raw_token)
        if m is None or pid is None:
            raise LookupError("Invalid or used invite link.")
        if m["invite_expires_at"] < datetime.now(timezone.utc):
            raise ValueError("Expired invite link.")
        if not hmac.compare_digest(user_email.strip().lower(), m["email"]):
            raise PermissionError(f"This invitation is locked to {m['email']}.")
        m["user_id"] = user_id
        m["status"] = "active"
        m["invite_token_hash"] = None
        m["invite_expires_at"] = None
        return {
            "project_id": pid,
            "project_name": self.projects[pid]["name"],
            "role": m["role"],
            "status": "active",
        }


def test_supabase_verifier_sets_email_verified_flag() -> None:
    unverified = SupabaseTokenVerifier(
        supabase_url="https://example.supabase.co",
        publishable_key="pk",
        http_get=lambda url, headers, timeout: _FakeResp(
            payload={"id": "u1", "email": "bob@gmail.com", "email_confirmed_at": None}
        ),
    ).verify_bearer_header("Bearer t1")
    assert unverified.email_verified is False

    verified = SupabaseTokenVerifier(
        supabase_url="https://example.supabase.co",
        publishable_key="pk",
        http_get=lambda url, headers, timeout: _FakeResp(
            payload={"id": "u1", "email": "bob@gmail.com", "email_confirmed_at": "2026-12-29T00:00:00Z"}
        ),
    ).verify_bearer_header("Bearer t2")
    assert verified.email_verified is True


def test_workspace_store_upsert_does_not_auto_link_invites() -> None:
    executed_sql: list[str] = []

    class _FakeCur:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params=None):
            executed_sql.append(sql)

        def fetchone(self):
            return ("u-1", "bob@gmail.com", "Bob", None, "2026-12-29T00:00:00Z")

    class _FakeConn:
        def cursor(self):
            return _FakeCur()

        def commit(self):
            pass

    store = PostgresWorkspaceStore(_FakeConn())
    store.get_or_upsert_profile(user_id="u-1", email="bob@gmail.com", display_name="Bob")
    assert all("project_members" not in q for q in executed_sql)


def test_gmail_mailer_escapes_html_and_strips_header_newlines() -> None:
    cfg = InviteEmailConfig(
        smtp_user="sender@gmail.com",
        smtp_password="abcd efgh ijkl mnop",
        from_name="BioMind\r\nBcc: evil@attacker.com",
        app_url="https://biomind-lab.pages.dev",
        smtp_port=465,
    )
    mailer = GmailInviteMailer(cfg)
    assert mailer.is_configured

    fake_smtp = MagicMock()
    with patch("biomind.email.smtplib.SMTP_SSL") as mock_ssl:
        mock_ssl.return_value.__enter__.return_value = fake_smtp
        res = mailer.send_project_invite(
            to_email="bob@gmail.com",
            project_name="<script>alert(1)</script> Lab\r\nCc: bad@x.com",
            role="editor",
            inviter_name="Dr. Alice",
            invite_url="https://biomind-lab.pages.dev/#/invite/tok123",
            expires_at="2027-01-05T12:00:00+00:00",
        )
    assert res["sent"] is True
    sent_msg = fake_smtp.send_message.call_args[0][0]
    assert "\n" not in sent_msg["Subject"] and "\r" not in sent_msg["Subject"]
    assert "\n" not in sent_msg["From"] and "\r" not in sent_msg["From"]
    html_part = sent_msg.get_body(preferencelist=("html",)).get_content()
    assert "<script>" not in html_part
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_part


def test_invite_link_end_to_end_security_and_single_use() -> None:
    alice = AuthenticatedUser("u-alice", "alice@gmail.com", "Alice", email_verified=True)
    bob_verified = AuthenticatedUser("u-bob", "bob@gmail.com", "Bob", email_verified=True)
    bob_unverified = AuthenticatedUser("u-bob", "bob@gmail.com", "Bob", email_verified=False)
    mallory = AuthenticatedUser("u-mal", "mallory@gmail.com", "Mallory", email_verified=True)

    store = _InMemoryInviteStore()
    mailer = _FakeMailer(configured=True)
    app = create_app(
        workspace_store=store,
        auth_verifier=_FakeAuthVerifier(
            {
                "tok-alice": alice,
                "tok-bob": bob_verified,
                "tok-bob-unv": bob_unverified,
                "tok-mal": mallory,
            }
        ),
        email_mailer=mailer,
    )
    client = TestClient(app)

    proj = client.post(
        "/api/v1/projects",
        json={"name": "BRCA1 Study"},
        headers={"Authorization": "Bearer tok-alice"},
    ).json()

    # Alice invites bob@gmail.com -> email sent, raw invite_url withheld from API response!
    inv = client.post(
        f"/api/v1/projects/{proj['id']}/members",
        json={"email": "bob@gmail.com", "role": "editor"},
        headers={"Authorization": "Bearer tok-alice"},
    )
    assert inv.status_code == 201
    body = inv.json()
    assert body["status"] == "invited"
    assert body["email_sent"] is True
    assert body["invite_url"] is None
    assert "_raw_token" not in body
    assert len(mailer.sent) == 1
    first_token = mailer.sent[0]["invite_url"].split("/#/invite/")[1]

    # Merely calling /api/v1/me as Bob does NOT auto-join the project!
    client.get("/api/v1/me", headers={"Authorization": "Bearer tok-bob"})
    assert client.get(f"/api/v1/projects/{proj['id']}", headers={"Authorization": "Bearer tok-bob"}).status_code == 404

    # Public preview returns minimal info with no has_account enumeration field
    preview = client.get(f"/api/v1/invites/{first_token}")
    assert preview.status_code == 200
    assert preview.json()["project_name"] == "BRCA1 Study"
    assert preview.json()["invited_email"] == "bob@gmail.com"
    assert "has_account" not in preview.json()

    # Resend rotates token -> old link immediately stops working
    resent = client.post(
        f"/api/v1/projects/{proj['id']}/members/{body['id']}/resend",
        headers={"Authorization": "Bearer tok-alice"},
    )
    assert resent.status_code == 200 and resent.json()["email_sent"] is True
    second_token = mailer.sent[1]["invite_url"].split("/#/invite/")[1]
    assert second_token != first_token
    assert client.get(f"/api/v1/invites/{first_token}").status_code == 404

    # Mallory cannot accept Bob's link
    assert client.post(
        f"/api/v1/invites/{second_token}/accept",
        headers={"Authorization": "Bearer tok-mal"},
    ).status_code == 403

    # Unverified Bob cannot accept link
    assert client.post(
        f"/api/v1/invites/{second_token}/accept",
        headers={"Authorization": "Bearer tok-bob-unv"},
    ).status_code == 403

    # Verified Bob accepts -> active, and link is single-use
    acc = client.post(
        f"/api/v1/invites/{second_token}/accept",
        headers={"Authorization": "Bearer tok-bob"},
    )
    assert acc.status_code == 200
    assert acc.json()["status"] == "active"
    assert client.get(f"/api/v1/projects/{proj['id']}", headers={"Authorization": "Bearer tok-bob"}).status_code == 200
    assert client.get(f"/api/v1/invites/{second_token}").status_code == 404
    assert client.post(
        f"/api/v1/invites/{second_token}/accept",
        headers={"Authorization": "Bearer tok-bob"},
    ).status_code == 404

    # Updating an already-active member's role does NOT send a redundant invite email
    upd = client.post(
        f"/api/v1/projects/{proj['id']}/members",
        json={"email": "bob@gmail.com", "role": "viewer"},
        headers={"Authorization": "Bearer tok-alice"},
    )
    assert upd.status_code == 201
    assert upd.json()["already_active"] is True
    assert upd.json()["role"] == "viewer"
    assert upd.json()["email_sent"] is False
    assert len(mailer.sent) == 2

    # Expired invite returns 410 Gone
    inv2 = client.post(
        f"/api/v1/projects/{proj['id']}/members",
        json={"email": "carol@gmail.com", "role": "viewer"},
        headers={"Authorization": "Bearer tok-alice"},
    )
    carol_token = mailer.sent[2]["invite_url"].split("/#/invite/")[1]
    for m in store.members[proj["id"]]:
        if m["email"] == "carol@gmail.com":
            m["invite_expires_at"] = datetime.now(timezone.utc) - timedelta(minutes=5)
    assert client.get(f"/api/v1/invites/{carol_token}").status_code == 410
    assert client.post(
        f"/api/v1/invites/{carol_token}/accept",
        headers={"Authorization": "Bearer tok-mal"},
    ).status_code == 410
    assert inv2.status_code == 201


def test_invite_returns_fallback_url_when_gmail_not_configured() -> None:
    alice = AuthenticatedUser("u-alice", "alice@gmail.com", "Alice", email_verified=True)
    store = _InMemoryInviteStore()
    app = create_app(
        workspace_store=store,
        auth_verifier=_FakeAuthVerifier({"tok-alice": alice}),
        email_mailer=_FakeMailer(configured=False),
    )
    client = TestClient(app)
    proj = client.post(
        "/api/v1/projects",
        json={"name": "Dev Study"},
        headers={"Authorization": "Bearer tok-alice"},
    ).json()

    inv = client.post(
        f"/api/v1/projects/{proj['id']}/members",
        json={"email": "dave@gmail.com", "role": "editor"},
        headers={"Authorization": "Bearer tok-alice"},
    )
    assert inv.status_code == 201
    body = inv.json()
    assert body["email_sent"] is False
    assert body["invite_url"] is not None and "/#/invite/" in body["invite_url"]
