"""Transactional Gmail SMTP mailer for BioMind single-use project invite links.

Uses Python's standard library (`smtplib` + `email.message.EmailMessage`) with zero
extra dependencies. Configure via environment variables:

- `GMAIL_SMTP_USER` — Gmail address sending invites (e.g. `yourlab@gmail.com`)
- `GMAIL_SMTP_APP_PASSWORD` — 16-character Google App Password (requires 2FA)
- `BIOMIND_APP_URL` — Public frontend base URL (default: `http://localhost:5173`)
- `GMAIL_FROM_NAME` — Optional sender display name (default: `BioMind`)
- `SMTP_HOST` / `SMTP_PORT` — Optional overrides (default: `smtp.gmail.com:465`)
"""

from __future__ import annotations

import html
import os
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr
from typing import Any


def _clean_header(value: str) -> str:
    """Prevent email header injection by stripping CR/LF characters."""
    return " ".join(value.replace("\r", " ").replace("\n", " ").split())


@dataclass(frozen=True)
class InviteEmailConfig:
    smtp_user: str
    smtp_password: str
    from_name: str = "BioMind"
    app_url: str = "http://localhost:5173"
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    timeout_seconds: float = 15.0

    @property
    def is_configured(self) -> bool:
        return bool(self.smtp_user and self.smtp_password)

    @classmethod
    def from_env(cls) -> "InviteEmailConfig":
        raw_port = os.environ.get("SMTP_PORT", "465").strip()
        try:
            port = int(raw_port)
        except ValueError:
            port = 465
        return cls(
            smtp_user=os.environ.get("GMAIL_SMTP_USER", "").strip(),
            smtp_password=os.environ.get("GMAIL_SMTP_APP_PASSWORD", "").replace(" ", "").strip(),
            from_name=os.environ.get("GMAIL_FROM_NAME", "BioMind").strip() or "BioMind",
            app_url=(
                os.environ.get("BIOMIND_APP_URL", "").strip()
                or "http://localhost:5173"
            ).rstrip("/"),
            smtp_host=os.environ.get("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com",
            smtp_port=port,
        )


def build_invite_url(raw_token: str, *, app_url: str | None = None) -> str:
    base = (app_url or os.environ.get("BIOMIND_APP_URL", "").strip() or "http://localhost:5173").rstrip("/")
    return f"{base}/#/invite/{raw_token}"


class GmailInviteMailer:
    """Sends project invite links over Gmail SMTP (SSL on 465, STARTTLS otherwise)."""

    def __init__(self, config: InviteEmailConfig | None = None) -> None:
        self.config = config or InviteEmailConfig.from_env()

    @property
    def is_configured(self) -> bool:
        return self.config.is_configured

    def build_invite_url(self, raw_token: str) -> str:
        return build_invite_url(raw_token, app_url=self.config.app_url)

    def send_project_invite(
        self,
        *,
        to_email: str,
        project_name: str,
        role: str,
        inviter_name: str,
        invite_url: str,
        expires_at: str,
    ) -> dict[str, Any]:
        """Send a single-use invite email. Never raises on SMTP failure; returns status dict."""
        if not self.config.is_configured:
            return {
                "sent": False,
                "error": "Gmail SMTP is not configured (set GMAIL_SMTP_USER and GMAIL_SMTP_APP_PASSWORD).",
            }

        clean_to = _clean_header(to_email.strip().lower())
        clean_project = _clean_header(project_name)
        clean_inviter = _clean_header(inviter_name or "A BioMind collaborator")
        clean_role = _clean_header(role)
        clean_expires = _clean_header(expires_at[:19].replace("T", " "))

        msg = EmailMessage()
        msg["Subject"] = f"You're invited to join \"{clean_project}\" on BioMind"
        msg["From"] = formataddr((_clean_header(self.config.from_name), self.config.smtp_user))
        msg["To"] = clean_to

        text_body = (
            f"Hello,\n\n"
            f"{clean_inviter} invited {clean_to} to collaborate on the BioMind project "
            f"\"{clean_project}\" as a {clean_role}.\n\n"
            f"Only this email address can accept the invitation using the single-use link below.\n"
            f"If you already have a BioMind account, sign in with {clean_to}. "
            f"If you're new, create an account directly from the link.\n\n"
            f"Accept invitation:\n{invite_url}\n\n"
            f"This link expires on {clean_expires} UTC and can only be used once.\n"
            f"If you did not expect this invitation, you can safely ignore this email.\n\n"
            f"— BioMind Research Platform\n"
        )
        msg.set_content(text_body)

        safe_project = html.escape(clean_project)
        safe_inviter = html.escape(clean_inviter)
        safe_role = html.escape(clean_role)
        safe_to = html.escape(clean_to)
        safe_url = html.escape(invite_url, quote=True)
        safe_expires = html.escape(clean_expires)

        html_body = f"""\
<!doctype html>
<html lang="en">
  <body style="margin:0;padding:24px;background:#f4f6f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#111827;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:540px;margin:0 auto;background:#ffffff;border:1px solid #e5e7eb;border-radius:16px;overflow:hidden;">
      <tr>
        <td style="padding:24px 28px 16px;border-bottom:1px solid #f0f2f5;">
          <div style="font-size:18px;font-weight:700;letter-spacing:-0.02em;color:#0f172a;">Bio<span style="font-weight:400;color:#64748b;">Mind</span></div>
          <div style="margin-top:4px;font-size:11px;font-family:monospace;text-transform:uppercase;letter-spacing:0.12em;color:#64748b;">Project Invitation</div>
        </td>
      </tr>
      <tr>
        <td style="padding:24px 28px;">
          <h1 style="margin:0 0 12px;font-size:20px;line-height:1.3;color:#0f172a;">Join &ldquo;{safe_project}&rdquo;</h1>
          <p style="margin:0 0 16px;font-size:14px;line-height:1.6;color:#334155;">
            <strong>{safe_inviter}</strong> invited <strong>{safe_to}</strong> to collaborate on this BioMind project as an <strong>{safe_role}</strong>.
          </p>
          <p style="margin:0 0 22px;font-size:14px;line-height:1.6;color:#334155;">
            For security, signing up with this email alone will <em>not</em> grant access. Use the single-use button below to sign in or create your account and accept the invitation.
          </p>
          <p style="margin:0 0 24px;">
            <a href="{safe_url}" style="display:inline-block;padding:12px 22px;background:#0f172a;color:#ffffff;text-decoration:none;font-size:14px;font-weight:600;border-radius:10px;">
              Accept Invitation &rarr;
            </a>
          </p>
          <p style="margin:0 0 10px;font-size:12px;line-height:1.5;color:#64748b;">
            Or copy this link into your browser:<br />
            <a href="{safe_url}" style="color:#2563eb;word-break:break-all;">{safe_url}</a>
          </p>
          <p style="margin:18px 0 0;padding-top:14px;border-top:1px solid #f0f2f5;font-size:12px;line-height:1.5;color:#64748b;">
            Expires: {safe_expires} UTC &middot; Single-use link locked to {safe_to}.<br />
            If you weren&rsquo;t expecting this invite, you can safely ignore this email.
          </p>
        </td>
      </tr>
    </table>
  </body>
</html>"""
        msg.add_alternative(html_body, subtype="html")

        try:
            if self.config.smtp_port == 465:
                with smtplib.SMTP_SSL(
                    self.config.smtp_host,
                    self.config.smtp_port,
                    timeout=self.config.timeout_seconds,
                ) as server:
                    server.login(self.config.smtp_user, self.config.smtp_password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(
                    self.config.smtp_host,
                    self.config.smtp_port,
                    timeout=self.config.timeout_seconds,
                ) as server:
                    server.starttls()
                    server.login(self.config.smtp_user, self.config.smtp_password)
                    server.send_message(msg)
            return {"sent": True, "error": None}
        except Exception as exc:
            return {"sent": False, "error": f"Could not send invite email: {type(exc).__name__}: {exc}"}
