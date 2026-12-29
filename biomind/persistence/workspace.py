"""PostgreSQL persistence for user profiles, collaborative projects, and access checks."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

INVITE_TTL_DAYS = 7
_EMAIL_RE = re.compile(r"^[^@\s\r\n]+@[^@\s\r\n]+\.[^@\s\r\n]+$")


def generate_invite_token() -> str:
    """Return a 256-bit URL-safe single-use invite token."""
    return secrets.token_urlsafe(32)


def hash_invite_token(raw_token: str) -> str:
    """Hash a raw invite token with SHA-256 before storing or looking up in Postgres."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class PostgresWorkspaceStore:
    """Manages profiles, team projects, member invites, and scoped research/document lists."""

    def __init__(self, connection: Any) -> None:
        self._conn = connection

    # ------------------------------------------------------------------
    # Profiles
    # ------------------------------------------------------------------
    def get_or_upsert_profile(
        self, *, user_id: str, email: str, display_name: str | None = None
    ) -> dict[str, Any]:
        clean_email = email.strip().lower()
        fallback_name = display_name or clean_email.split("@", 1)[0]
        with self._conn.cursor() as cur:
            cur.execute(
                """
                insert into public.profiles (id, email, display_name)
                values (%s, %s, %s)
                on conflict (id) do update
                set email = excluded.email,
                    updated_at = now()
                returning id, email, display_name, institution, created_at;
                """,
                (user_id, clean_email, fallback_name),
            )
            row = cur.fetchone()
        self._conn.commit()
        return {
            "id": str(row[0]),
            "email": row[1],
            "display_name": row[2],
            "institution": row[3],
            "created_at": str(row[4]),
        }

    def update_profile(
        self, *, user_id: str, display_name: str | None = None, institution: str | None = None
    ) -> dict[str, Any] | None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                update public.profiles
                set display_name = coalesce(%s, display_name),
                    institution = coalesce(%s, institution),
                    updated_at = now()
                where id = %s
                returning id, email, display_name, institution, created_at;
                """,
                (
                    display_name.strip() if isinstance(display_name, str) and display_name.strip() else None,
                    institution.strip() if isinstance(institution, str) else None,
                    user_id,
                ),
            )
            row = cur.fetchone()
        self._conn.commit()
        if row is None:
            return None
        return {
            "id": str(row[0]),
            "email": row[1],
            "display_name": row[2],
            "institution": row[3],
            "created_at": str(row[4]),
        }

    # ------------------------------------------------------------------
    # Team Projects
    # ------------------------------------------------------------------
    def create_project(
        self, *, owner_id: str, owner_email: str, name: str, description: str | None = None
    ) -> dict[str, Any]:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Project name cannot be empty.")
        with self._conn.cursor() as cur:
            cur.execute(
                """
                insert into public.projects (name, description, owner_id)
                values (%s, %s, %s)
                returning id, name, description, owner_id, created_at;
                """,
                (clean_name, (description or "").strip() or None, owner_id),
            )
            row = cur.fetchone()
            project_id = int(row[0])
            cur.execute(
                """
                insert into public.project_members (project_id, user_id, invited_email, role, status)
                values (%s, %s, %s, 'owner', 'active')
                on conflict (project_id, invited_email) do nothing;
                """,
                (project_id, owner_id, owner_email.strip().lower()),
            )
        self._conn.commit()
        return {
            "id": project_id,
            "name": row[1],
            "description": row[2],
            "owner_id": str(row[3]),
            "role": "owner",
            "created_at": str(row[4]),
        }

    def list_user_projects(self, user_id: str) -> list[dict[str, Any]]:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                select p.id, p.name, p.description, p.owner_id, pm.role, p.created_at,
                       (select count(*) from public.project_members m where m.project_id = p.id) as member_count,
                       (select count(*) from public.research_sessions rs where rs.project_id = p.id) as session_count,
                       (select count(*) from public.documents d where d.project_id = p.id) as document_count
                from public.projects p
                join public.project_members pm on pm.project_id = p.id
                where pm.user_id = %s and pm.status = 'active'
                order by p.updated_at desc, p.id desc;
                """,
                (user_id,),
            )
            rows = cur.fetchall()
        return [
            {
                "id": int(r[0]),
                "name": r[1],
                "description": r[2],
                "owner_id": str(r[3]),
                "role": r[4],
                "created_at": str(r[5]),
                "member_count": int(r[6]),
                "session_count": int(r[7]),
                "document_count": int(r[8]),
            }
            for r in rows
        ]

    def get_user_project_role(self, *, project_id: int, user_id: str) -> str | None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                select role from public.project_members
                where project_id = %s and user_id = %s and status = 'active'
                limit 1;
                """,
                (project_id, user_id),
            )
            row = cur.fetchone()
        return str(row[0]) if row else None

    def get_project_detail(self, *, project_id: int, user_id: str) -> dict[str, Any] | None:
        role = self.get_user_project_role(project_id=project_id, user_id=user_id)
        if role is None:
            return None
        with self._conn.cursor() as cur:
            cur.execute(
                "select id, name, description, owner_id, created_at from public.projects where id = %s;",
                (project_id,),
            )
            prow = cur.fetchone()
            if prow is None:
                return None
            cur.execute(
                """
                select pm.id, pm.invited_email, pm.role, pm.status, pm.user_id,
                       pr.display_name, pm.invite_expires_at
                from public.project_members pm
                left join public.profiles pr on pr.id = pm.user_id
                where pm.project_id = %s
                order by pm.id asc;
                """,
                (project_id,),
            )
            members = [
                {
                    "id": int(m[0]),
                    "email": m[1],
                    "role": m[2],
                    "status": m[3],
                    "user_id": str(m[4]) if m[4] else None,
                    "display_name": m[5],
                    "expires_at": m[6].isoformat() if hasattr(m[6], "isoformat") else (str(m[6]) if m[6] else None),
                }
                for m in cur.fetchall()
            ]
        return {
            "id": int(prow[0]),
            "name": prow[1],
            "description": prow[2],
            "owner_id": str(prow[3]),
            "role": role,
            "created_at": str(prow[4]),
            "members": members,
            "sessions": self.list_research_sessions(user_id=user_id, project_id=project_id),
            "documents": self.list_accessible_documents(user_id=user_id, project_id=project_id),
        }

    def invite_member(
        self, *, project_id: int, inviter_user_id: str, email: str, role: str = "editor"
    ) -> dict[str, Any]:
        """Create or refresh a pending invite with a single-use hashed token.

        Never auto-activates membership solely by matching an email address:
        the invitee must open the emailed invite link and accept with a verified account.
        If the user is already an active non-owner member, updates their role in place.
        """
        if role not in {"editor", "viewer"}:
            raise ValueError("Invited role must be 'editor' or 'viewer'.")
        inviter_role = self.get_user_project_role(project_id=project_id, user_id=inviter_user_id)
        if inviter_role not in {"owner", "editor"}:
            raise PermissionError("Only project owners or editors can invite teammates.")

        clean_email = email.strip().lower()
        if not clean_email or not _EMAIL_RE.match(clean_email):
            raise ValueError("Please enter a valid teammate email address.")

        with self._conn.cursor() as cur:
            cur.execute("select name from public.projects where id = %s;", (project_id,))
            prow = cur.fetchone()
            if prow is None:
                raise LookupError("Project not found.")
            project_name = str(prow[0])

            cur.execute(
                """
                select id, role, status, user_id
                from public.project_members
                where project_id = %s and lower(invited_email) = %s
                limit 1;
                """,
                (project_id, clean_email),
            )
            existing = cur.fetchone()
            if existing is not None and existing[2] == "active":
                if existing[1] == "owner":
                    raise ValueError("The project owner's role cannot be changed via invite.")
                cur.execute(
                    """
                    update public.project_members
                    set role = %s
                    where id = %s and project_id = %s
                    returning id, invited_email, role, status, user_id;
                    """,
                    (role, int(existing[0]), project_id),
                )
                row = cur.fetchone()
                self._conn.commit()
                return {
                    "id": int(row[0]),
                    "email": row[1],
                    "role": row[2],
                    "status": row[3],
                    "user_id": str(row[4]) if row[4] else None,
                    "project_name": project_name,
                    "expires_at": None,
                    "already_active": True,
                    "_raw_token": None,
                }

            raw_token = generate_invite_token()
            token_hash = hash_invite_token(raw_token)
            expires_at = datetime.now(timezone.utc) + timedelta(days=INVITE_TTL_DAYS)

            if existing is not None:
                cur.execute(
                    """
                    update public.project_members
                    set role = %s,
                        status = 'invited',
                        user_id = null,
                        invite_token_hash = %s,
                        invite_expires_at = %s,
                        invited_by = %s,
                        accepted_at = null
                    where id = %s and project_id = %s
                    returning id, invited_email, role, status, user_id, invite_expires_at;
                    """,
                    (role, token_hash, expires_at, inviter_user_id, int(existing[0]), project_id),
                )
            else:
                cur.execute(
                    """
                    insert into public.project_members (
                        project_id, user_id, invited_email, role, status,
                        invite_token_hash, invite_expires_at, invited_by, accepted_at
                    )
                    values (%s, null, %s, %s, 'invited', %s, %s, %s, null)
                    returning id, invited_email, role, status, user_id, invite_expires_at;
                    """,
                    (project_id, clean_email, role, token_hash, expires_at, inviter_user_id),
                )
            row = cur.fetchone()
        self._conn.commit()
        exp_val = row[5]
        return {
            "id": int(row[0]),
            "email": row[1],
            "role": row[2],
            "status": row[3],
            "user_id": str(row[4]) if row[4] else None,
            "project_name": project_name,
            "expires_at": exp_val.isoformat() if hasattr(exp_val, "isoformat") else str(exp_val),
            "already_active": False,
            "_raw_token": raw_token,
        }

    def resend_invite(
        self, *, project_id: int, inviter_user_id: str, member_id: int
    ) -> dict[str, Any]:
        """Rotate the single-use invite token and extend expiry for a pending member."""
        inviter_role = self.get_user_project_role(project_id=project_id, user_id=inviter_user_id)
        if inviter_role not in {"owner", "editor"}:
            raise PermissionError("Only project owners or editors can resend invitations.")

        raw_token = generate_invite_token()
        token_hash = hash_invite_token(raw_token)
        expires_at = datetime.now(timezone.utc) + timedelta(days=INVITE_TTL_DAYS)

        with self._conn.cursor() as cur:
            cur.execute("select name from public.projects where id = %s;", (project_id,))
            prow = cur.fetchone()
            if prow is None:
                raise LookupError("Project not found.")
            project_name = str(prow[0])

            cur.execute(
                """
                select id, invited_email, role, status
                from public.project_members
                where id = %s and project_id = %s;
                """,
                (member_id, project_id),
            )
            existing = cur.fetchone()
            if existing is None:
                raise LookupError("Project invite not found.")
            if existing[3] != "invited":
                raise ValueError("This teammate has already joined the project.")

            cur.execute(
                """
                update public.project_members
                set invite_token_hash = %s,
                    invite_expires_at = %s,
                    invited_by = %s
                where id = %s and project_id = %s
                returning id, invited_email, role, status, user_id, invite_expires_at;
                """,
                (token_hash, expires_at, inviter_user_id, member_id, project_id),
            )
            row = cur.fetchone()
        self._conn.commit()
        exp_val = row[5]
        return {
            "id": int(row[0]),
            "email": row[1],
            "role": row[2],
            "status": row[3],
            "user_id": str(row[4]) if row[4] else None,
            "project_name": project_name,
            "expires_at": exp_val.isoformat() if hasattr(exp_val, "isoformat") else str(exp_val),
            "already_active": False,
            "_raw_token": raw_token,
        }

    def get_invite_preview(self, raw_token: str) -> dict[str, Any] | None:
        """Return minimal non-sensitive metadata for a pending invite token."""
        clean_token = raw_token.strip()
        if not clean_token:
            return None
        token_hash = hash_invite_token(clean_token)
        with self._conn.cursor() as cur:
            cur.execute(
                """
                select p.name, pm.invited_email, pm.role, pm.invite_expires_at
                from public.project_members pm
                join public.projects p on p.id = pm.project_id
                where pm.invite_token_hash = %s
                  and pm.status = 'invited'
                limit 1;
                """,
                (token_hash,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        expires_at = row[3]
        if isinstance(expires_at, datetime):
            exp_utc = expires_at if expires_at.tzinfo is not None else expires_at.replace(tzinfo=timezone.utc)
            expired = exp_utc < datetime.now(timezone.utc)
            expires_iso = exp_utc.isoformat()
        else:
            expired = False
            expires_iso = str(expires_at) if expires_at is not None else None
        return {
            "project_name": str(row[0]),
            "invited_email": str(row[1]),
            "role": str(row[2]),
            "expires_at": expires_iso,
            "expired": expired,
        }

    def accept_invite(
        self,
        *,
        raw_token: str,
        user_id: str,
        user_email: str,
        email_verified: bool,
    ) -> dict[str, Any]:
        """Consume a single-use invite token and activate membership for the verified email owner."""
        if not email_verified:
            raise PermissionError(
                "Please confirm your email address first before accepting this project invitation."
            )
        clean_token = raw_token.strip()
        if not clean_token:
            raise LookupError("This invite link is invalid.")
        token_hash = hash_invite_token(clean_token)
        clean_user_email = user_email.strip().lower()

        with self._conn.cursor() as cur:
            cur.execute(
                """
                select pm.id, pm.project_id, p.name, pm.invited_email, pm.role,
                       pm.status, pm.invite_expires_at
                from public.project_members pm
                join public.projects p on p.id = pm.project_id
                where pm.invite_token_hash = %s
                  and pm.status = 'invited'
                for update of pm;
                """,
                (token_hash,),
            )
            row = cur.fetchone()
            if row is None:
                raise LookupError(
                    "This invite link is invalid, was already used, or has been revoked."
                )
            member_id = int(row[0])
            project_id = int(row[1])
            project_name = str(row[2])
            invited_email = str(row[3]).strip().lower()
            role = str(row[4])
            expires_at = row[6]

            if isinstance(expires_at, datetime):
                exp_utc = expires_at if expires_at.tzinfo is not None else expires_at.replace(tzinfo=timezone.utc)
                if exp_utc < datetime.now(timezone.utc):
                    raise ValueError(
                        "This invite link has expired. Ask the project owner to send a new invitation."
                    )

            if not hmac.compare_digest(clean_user_email, invited_email):
                raise PermissionError(
                    f"This invitation is locked to {invited_email}. Please sign in with that exact email address."
                )

            cur.execute(
                """
                update public.project_members
                set user_id = %s,
                    status = 'active',
                    invite_token_hash = null,
                    invite_expires_at = null,
                    accepted_at = now()
                where id = %s and project_id = %s and status = 'invited';
                """,
                (user_id, member_id, project_id),
            )
        self._conn.commit()
        return {
            "project_id": project_id,
            "project_name": project_name,
            "role": role,
            "status": "active",
        }

    def remove_member(
        self, *, project_id: int, actor_user_id: str, member_id: int
    ) -> dict[str, Any]:
        """Remove a non-owner member or pending invite from a project (owner only)."""
        actor_role = self.get_user_project_role(project_id=project_id, user_id=actor_user_id)
        if actor_role != "owner":
            raise PermissionError("Only the project owner can remove teammates.")

        with self._conn.cursor() as cur:
            cur.execute(
                """
                select id, invited_email, role, user_id
                from public.project_members
                where id = %s and project_id = %s;
                """,
                (member_id, project_id),
            )
            row = cur.fetchone()
            if row is None:
                raise LookupError("Project member not found.")
            if row[2] == "owner" or (row[3] is not None and str(row[3]) == actor_user_id):
                raise ValueError("The project owner cannot be removed from the project.")
            cur.execute(
                "delete from public.project_members where id = %s and project_id = %s;",
                (member_id, project_id),
            )
        self._conn.commit()
        return {"deleted": True, "member_id": int(row[0]), "email": row[1]}

    # ------------------------------------------------------------------
    # Research sessions (personal + shared in projects)
    # ------------------------------------------------------------------
    def list_research_sessions(
        self, *, user_id: str, project_id: int | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        with self._conn.cursor() as cur:
            if project_id is not None:
                role = self.get_user_project_role(project_id=project_id, user_id=user_id)
                if role is None:
                    raise PermissionError("You do not have access to this project.")
                cur.execute(
                    """
                    select s.research_id, s.input_type, s.research_question, s.status,
                           s.project_id, p.name, s.user_id, pr.display_name,
                           s.request_payload, s.created_at, s.updated_at
                    from public.research_sessions s
                    left join public.projects p on p.id = s.project_id
                    left join public.profiles pr on pr.id = s.user_id
                    where s.project_id = %s
                    order by s.created_at desc
                    limit %s;
                    """,
                    (project_id, limit),
                )
            else:
                cur.execute(
                    """
                    select s.research_id, s.input_type, s.research_question, s.status,
                           s.project_id, p.name, s.user_id, pr.display_name,
                           s.request_payload, s.created_at, s.updated_at
                    from public.research_sessions s
                    left join public.projects p on p.id = s.project_id
                    left join public.profiles pr on pr.id = s.user_id
                    where s.user_id = %s
                       or s.project_id in (
                           select pm.project_id from public.project_members pm
                           where pm.user_id = %s and pm.status = 'active'
                       )
                    order by s.created_at desc
                    limit %s;
                    """,
                    (user_id, user_id, limit),
                )
            rows = cur.fetchall()
        return [
            {
                "research_id": r[0],
                "input_type": r[1],
                "research_question": r[2],
                "status": r[3],
                "project_id": int(r[4]) if r[4] is not None else None,
                "project_name": r[5],
                "owner_id": str(r[6]) if r[6] is not None else None,
                "owner_name": r[7],
                "request_payload": r[8] if isinstance(r[8], dict) else json.loads(r[8] or "{}"),
                "created_at": str(r[9]),
                "updated_at": str(r[10]),
            }
            for r in rows
        ]

    def can_view_research(self, *, research_id: str, user_id: str) -> bool:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                select s.user_id, s.project_id
                from public.research_sessions s
                where s.research_id = %s;
                """,
                (research_id,),
            )
            row = cur.fetchone()
        if row is None:
            return False
        owner_id = str(row[0]) if row[0] is not None else None
        project_id = int(row[1]) if row[1] is not None else None
        if owner_id == user_id:
            return True
        if project_id is not None:
            return self.get_user_project_role(project_id=project_id, user_id=user_id) is not None
        return False

    def get_active_project_ids(self, user_id: str) -> list[int]:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                select project_id from public.project_members
                where user_id = %s and status = 'active';
                """,
                (user_id,),
            )
            return [int(r[0]) for r in cur.fetchall()]

    # ------------------------------------------------------------------
    # Knowledge base documents (shared samples + shared_all + personal + multi-project)
    # ------------------------------------------------------------------
    def _load_document_shares(self, doc_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
        if not doc_ids:
            return {}
        with self._conn.cursor() as cur:
            cur.execute(
                """
                select dps.document_id, dps.project_id, p.name
                from public.document_project_shares dps
                join public.projects p on p.id = dps.project_id
                where dps.document_id = any(%s)
                order by p.name asc, dps.project_id asc;
                """,
                (doc_ids,),
            )
            rows = cur.fetchall()
        shares: dict[int, list[dict[str, Any]]] = {}
        for r in rows:
            shares.setdefault(int(r[0]), []).append({"id": int(r[1]), "name": str(r[2])})
        return shares

    def list_accessible_documents(
        self, *, user_id: str, project_id: int | None = None
    ) -> list[dict[str, Any]]:
        active_roles: dict[int, str] = {}
        with self._conn.cursor() as cur:
            cur.execute(
                """
                select project_id, role from public.project_members
                where user_id = %s and status = 'active';
                """,
                (user_id,),
            )
            for pid, role in cur.fetchall():
                active_roles[int(pid)] = str(role)

            if project_id is not None:
                if project_id not in active_roles:
                    raise PermissionError("You do not have access to this project.")
                cur.execute(
                    """
                    select d.id, d.source_key, d.source_type, d.title, d.ingestion_status,
                           d.chunk_count, d.project_id, p.name, d.is_shared_sample,
                           d.error_message, d.created_at, d.user_id, d.access_scope
                    from public.documents d
                    left join public.projects p on p.id = d.project_id
                    where d.is_shared_sample = true
                       or d.access_scope = 'shared_all'
                       or d.project_id = %s
                       or exists (
                           select 1 from public.document_project_shares dps
                           where dps.document_id = d.id and dps.project_id = %s
                       )
                    order by d.is_shared_sample asc, d.created_at desc;
                    """,
                    (project_id, project_id),
                )
            else:
                cur.execute(
                    """
                    select d.id, d.source_key, d.source_type, d.title, d.ingestion_status,
                           d.chunk_count, d.project_id, p.name, d.is_shared_sample,
                           d.error_message, d.created_at, d.user_id, d.access_scope
                    from public.documents d
                    left join public.projects p on p.id = d.project_id
                    where d.is_shared_sample = true
                       or d.access_scope = 'shared_all'
                       or d.user_id = %s
                       or d.project_id in (
                           select pm.project_id from public.project_members pm
                           where pm.user_id = %s and pm.status = 'active'
                       )
                       or exists (
                           select 1 from public.document_project_shares dps
                           join public.project_members pm on pm.project_id = dps.project_id
                           where dps.document_id = d.id
                             and pm.user_id = %s
                             and pm.status = 'active'
                       )
                    order by d.is_shared_sample asc, d.created_at desc;
                    """,
                    (user_id, user_id, user_id),
                )
            rows = cur.fetchall()

        doc_ids = [int(r[0]) for r in rows]
        shares_map = self._load_document_shares(doc_ids)
        out: list[dict[str, Any]] = []
        for r in rows:
            doc_id = int(r[0])
            primary_pid = int(r[6]) if r[6] is not None else None
            is_shared_sample = bool(r[8])
            owner_id = str(r[11]) if r[11] is not None else None
            scope = str(r[12]) if len(r) > 12 and r[12] else (
                "shared_all" if is_shared_sample else "projects" if primary_pid is not None else "personal"
            )
            shared_projects = list(shares_map.get(doc_id, []))
            if primary_pid is not None and not any(sp["id"] == primary_pid for sp in shared_projects):
                shared_projects.insert(0, {"id": primary_pid, "name": str(r[7] or f"Project #{primary_pid}")})
            shared_ids = [sp["id"] for sp in shared_projects]
            can_manage = (not is_shared_sample) and (
                owner_id == user_id
                or (
                    owner_id is None
                    and primary_pid is not None
                    and active_roles.get(primary_pid) in {"owner", "editor"}
                )
            )
            out.append(
                {
                    "id": doc_id,
                    "source_key": r[1],
                    "source_type": r[2],
                    "title": r[3],
                    "ingestion_status": r[4],
                    "chunk_count": int(r[5]),
                    "project_id": primary_pid,
                    "project_name": r[7],
                    "is_shared_sample": is_shared_sample,
                    "access_scope": scope,
                    "shared_project_ids": shared_ids,
                    "shared_projects": shared_projects,
                    "owner_id": owner_id,
                    "can_manage_access": can_manage,
                    "error_message": r[9],
                    "created_at": str(r[10]),
                }
            )
        return out

    def update_document_access(
        self,
        *,
        document_id: int,
        user_id: str,
        access_scope: str,
        project_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        """Update document visibility between personal, selected projects, and shared_all."""
        clean_scope = access_scope.strip().lower()
        if clean_scope not in {"personal", "projects", "shared_all"}:
            raise ValueError("access_scope must be 'personal', 'projects', or 'shared_all'.")

        unique_pids: list[int] = []
        for pid in project_ids or []:
            iv = int(pid)
            if iv not in unique_pids:
                unique_pids.append(iv)

        if clean_scope == "projects" and not unique_pids:
            raise ValueError("Select at least one project when sharing with specific projects.")
        if clean_scope != "projects":
            unique_pids = []

        with self._conn.cursor() as cur:
            cur.execute(
                """
                select id, source_key, user_id, project_id, is_shared_sample, access_scope
                from public.documents
                where id = %s;
                """,
                (document_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise LookupError("Document not found.")

            doc_id = int(row[0])
            source_key = str(row[1])
            doc_owner = str(row[2]) if row[2] is not None else None
            current_pid = int(row[3]) if row[3] is not None else None
            is_shared_sample = bool(row[4])

            if is_shared_sample:
                raise PermissionError("Starter sample papers are always shared and cannot be modified.")

        # Original document owner controls access across workspaces.
        # Only fall back to project owner/editor when no user_id owns the doc.
        if doc_owner is not None:
            authorized = doc_owner == user_id
        elif current_pid is not None:
            role = self.get_user_project_role(project_id=current_pid, user_id=user_id)
            authorized = role in {"owner", "editor"}
        else:
            authorized = False
        if not authorized:
            raise PermissionError(
                "Only the document owner can change visibility or move this document between workspaces."
            )

        # Caller must have owner/editor role on every target project.
        for pid in unique_pids:
            target_role = self.get_user_project_role(project_id=pid, user_id=user_id)
            if target_role not in {"owner", "editor"}:
                raise PermissionError(f"You need owner or editor access to share with project #{pid}.")

        new_primary_pid = unique_pids[0] if unique_pids else None
        with self._conn.cursor() as cur:
            cur.execute(
                """
                update public.documents
                set access_scope = %s,
                    project_id = %s,
                    updated_at = now()
                where id = %s;
                """,
                (clean_scope, new_primary_pid, doc_id),
            )
            cur.execute(
                "delete from public.document_project_shares where document_id = %s;",
                (doc_id,),
            )
            for pid in unique_pids:
                cur.execute(
                    """
                    insert into public.document_project_shares (document_id, project_id, shared_by)
                    values (%s, %s, %s)
                    on conflict (document_id, project_id) do nothing;
                    """,
                    (doc_id, pid, user_id),
                )
        self._conn.commit()
        return {
            "document_id": doc_id,
            "source_key": source_key,
            "access_scope": clean_scope,
            "project_id": new_primary_pid,
            "shared_project_ids": unique_pids,
        }

    def delete_document(self, *, document_id: int, user_id: str) -> dict[str, Any]:
        """Delete a personal or project document (never shared starter PDFs)."""
        with self._conn.cursor() as cur:
            cur.execute(
                """
                select d.id, d.source_key, d.user_id, d.project_id,
                       d.is_shared_sample, d.uploaded_file_id, uf.object_key
                from public.documents d
                left join public.uploaded_files uf on uf.id = d.uploaded_file_id
                where d.id = %s;
                """,
                (document_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise LookupError("Document not found.")

            doc_id = int(row[0])
            source_key = row[1]
            doc_owner = str(row[2]) if row[2] is not None else None
            project_id = int(row[3]) if row[3] is not None else None
            is_shared = bool(row[4])
            uploaded_file_id = int(row[5]) if row[5] is not None else None
            r2_object_key = str(row[6]) if row[6] else None

            if is_shared:
                raise PermissionError("Shared starter sample papers cannot be deleted.")

            if doc_owner is not None:
                if doc_owner != user_id:
                    raise PermissionError("Only the document owner can delete this paper.")
            elif project_id is not None:
                role = self.get_user_project_role(project_id=project_id, user_id=user_id)
                if role not in {"owner", "editor"}:
                    raise PermissionError("Only project owners or editors can delete project papers.")
            else:
                raise PermissionError("You do not have permission to delete this paper.")

            cur.execute("delete from public.documents where id = %s;", (doc_id,))

            orphan_r2_key: str | None = None
            if uploaded_file_id is not None:
                cur.execute(
                    "select count(*) from public.documents where uploaded_file_id = %s;",
                    (uploaded_file_id,),
                )
                remaining = int(cur.fetchone()[0])
                if remaining == 0:
                    cur.execute("delete from public.uploaded_files where id = %s;", (uploaded_file_id,))
                    orphan_r2_key = r2_object_key
        self._conn.commit()
        return {
            "deleted": True,
            "document_id": doc_id,
            "source_key": source_key,
            "r2_object_key": orphan_r2_key,
        }

    def get_accessible_file_metadata(self, *, file_id: int, user_id: str) -> dict[str, Any] | None:
        """Return metadata for an R2 file if user owns it, belongs to its project,
        or has access via a linked shared_all / document_project_shares document.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """
                select id, bucket_name, object_key, original_filename, content_type,
                       size_bytes, checksum_sha256, user_id, project_id, created_at
                from public.uploaded_files
                where id = %s;
                """,
                (file_id,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        owner_id = str(row[7]) if row[7] is not None else None
        project_id = int(row[8]) if row[8] is not None else None
        has_access = owner_id == user_id
        if not has_access and project_id is not None:
            has_access = (
                self.get_user_project_role(project_id=project_id, user_id=user_id) is not None
            )
        if not has_access:
            with self._conn.cursor() as cur:
                cur.execute(
                    """
                    select 1
                    from public.documents d
                    where d.uploaded_file_id = %s
                      and (
                          d.is_shared_sample = true
                          or d.access_scope = 'shared_all'
                          or d.project_id in (
                              select pm.project_id from public.project_members pm
                              where pm.user_id = %s and pm.status = 'active'
                          )
                          or exists (
                              select 1 from public.document_project_shares dps
                              join public.project_members pm on pm.project_id = dps.project_id
                              where dps.document_id = d.id
                                and pm.user_id = %s
                                and pm.status = 'active'
                          )
                      )
                    limit 1;
                    """,
                    (file_id, user_id, user_id),
                )
                has_access = cur.fetchone() is not None
        if not has_access:
            return None
        return {
            "id": int(row[0]),
            "bucket_name": row[1],
            "object_key": row[2],
            "original_filename": row[3],
            "content_type": row[4],
            "size_bytes": int(row[5]),
            "checksum_sha256": row[6],
            "project_id": project_id,
            "created_at": str(row[9]),
        }

    def find_latest_variant_session(self, *, identifier: str, user_id: str) -> dict[str, Any] | None:
        """Find the user's most recent accessible variant/combined run matching an identifier."""
        needle = identifier.strip().lower()
        if not needle:
            return None
        sessions = self.list_research_sessions(user_id=user_id, limit=50)
        for s in sessions:
            if s.get("input_type") not in {"variant", "combined"}:
                continue
            payload = s.get("request_payload") or {}
            var = payload.get("variant") or {}
            candidates = [
                str(var.get("rsid") or "").lower(),
                str(var.get("hgvs") or "").lower(),
            ]
            if var.get("chromosome") and var.get("position"):
                candidates.append(f"{var['chromosome']}:{var['position']}".lower())
                if var.get("reference_allele") and var.get("alternate_allele"):
                    candidates.append(
                        f"{var['chromosome']}:{var['position']}:{var['reference_allele']}>{var['alternate_allele']}".lower()
                    )
            if needle in candidates or any(needle and needle in c for c in candidates if c):
                return s
        return None
