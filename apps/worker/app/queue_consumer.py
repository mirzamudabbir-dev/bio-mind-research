"""Cloudflare Queues HTTP pull-consumer client (NO Celery, NO Redis).

Uses the documented Cloudflare Queues REST endpoints:
- POST /accounts/{account_id}/queues/{queue_id}/messages/pull
- POST /accounts/{account_id}/queues/{queue_id}/messages/ack
"""

from __future__ import annotations

import json as _json
import os
from dataclasses import dataclass
from typing import Any, Callable, Mapping


@dataclass(frozen=True)
class CloudflareQueueConfig:
    """Settings for pulling messages from a Cloudflare Queue over HTTP."""

    account_id: str
    queue_id: str
    api_token: str
    base_url: str = "https://api.cloudflare.com/client/v4"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> CloudflareQueueConfig:
        source = os.environ if env is None else env
        missing = [
            key
            for key in ("CF_ACCOUNT_ID", "CF_QUEUE_ID", "CF_QUEUE_API_TOKEN")
            if not source.get(key, "").strip()
        ]
        if missing:
            raise ValueError(f"Missing Cloudflare Queue setting(s): {', '.join(missing)}.")
        return cls(
            account_id=source["CF_ACCOUNT_ID"].strip(),
            queue_id=source["CF_QUEUE_ID"].strip(),
            api_token=source["CF_QUEUE_API_TOKEN"].strip(),
        )


@dataclass(frozen=True)
class QueueMessage:
    """One leased message pulled from Cloudflare Queues."""

    lease_id: str
    body: dict[str, Any]
    attempts: int


class CloudflareQueuePullClient:
    """Minimal HTTP pull/ack/retry client for Cloudflare Queues."""

    def __init__(
        self,
        config: CloudflareQueueConfig,
        *,
        timeout_seconds: float = 15.0,
        http_post: Callable[..., Any] | None = None,
    ) -> None:
        self.config = config
        self.timeout_seconds = timeout_seconds
        self._http_post = http_post

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.config.api_token}",
            "Content-Type": "application/json",
        }

    def push(self, body: dict[str, Any], *, delay_seconds: int = 0) -> None:
        """Publish a small JSON job-ID message to the Cloudflare Queue."""
        import requests

        post_fn = self._http_post or requests.post
        url = (
            f"{self.config.base_url}/accounts/{self.config.account_id}"
            f"/queues/{self.config.queue_id}/messages"
        )
        payload: dict[str, Any] = {"body": body, "content_type": "json"}
        if delay_seconds > 0:
            payload["delay_seconds"] = delay_seconds
        resp = post_fn(
            url,
            headers=self._headers,
            json=payload,
            timeout=self.timeout_seconds,
        )
        resp.raise_for_status()

    def pull(
        self, *, batch_size: int = 1, visibility_timeout_ms: int = 300_000
    ) -> list[QueueMessage]:
        """Lease up to batch_size messages from the Cloudflare Queue."""
        import requests

        post_fn = self._http_post or requests.post
        url = (
            f"{self.config.base_url}/accounts/{self.config.account_id}"
            f"/queues/{self.config.queue_id}/messages/pull"
        )
        resp = post_fn(
            url,
            headers=self._headers,
            json={
                "batch_size": batch_size,
                "visibility_timeout_ms": visibility_timeout_ms,
            },
            timeout=self.timeout_seconds,
        )
        resp.raise_for_status()
        payload = resp.json()
        raw_messages = (payload.get("result") or {}).get("messages") or []
        messages: list[QueueMessage] = []
        for item in raw_messages:
            raw_body = item.get("body")
            if isinstance(raw_body, str):
                try:
                    parsed_body = _json.loads(raw_body)
                    body_dict = parsed_body if isinstance(parsed_body, dict) else {"raw": raw_body}
                except ValueError:
                    body_dict = {"raw": raw_body}
            elif isinstance(raw_body, dict):
                body_dict = dict(raw_body)
            else:
                body_dict = {}
            messages.append(
                QueueMessage(
                    lease_id=str(item["lease_id"]),
                    body=body_dict,
                    attempts=int(item.get("attempts", 1)),
                )
            )
        return messages

    def ack_and_retry(
        self,
        *,
        ack_lease_ids: list[str] | None = None,
        retries: list[tuple[str, int]] | None = None,
    ) -> None:
        """Acknowledge committed messages and schedule retries for transient failures."""
        import requests

        acks = [{"lease_id": lid} for lid in (ack_lease_ids or [])]
        retry_items = [
            {"lease_id": lid, "delay_seconds": max(1, int(delay))}
            for lid, delay in (retries or [])
        ]
        if not acks and not retry_items:
            return

        post_fn = self._http_post or requests.post
        url = (
            f"{self.config.base_url}/accounts/{self.config.account_id}"
            f"/queues/{self.config.queue_id}/messages/ack"
        )
        resp = post_fn(
            url,
            headers=self._headers,
            json={"acks": acks, "retries": retry_items},
            timeout=self.timeout_seconds,
        )
        resp.raise_for_status()
