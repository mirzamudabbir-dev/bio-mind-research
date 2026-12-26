"""Private Cloudflare R2 file storage helper (S3-compatible API).

Stores original PDFs, XML, FASTA, VCF, and generated reports outside Postgres.
Keep real keys only in .env — never hardcode or commit credentials.
"""

from __future__ import annotations

import hashlib
import mimetypes
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Protocol

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_DEFAULT_REGION = "auto"


class R2ConfigurationError(ValueError):
    """Raised when required Cloudflare R2 settings are missing or invalid."""


class S3ClientProtocol(Protocol):
    """Minimal S3 client methods used by R2Storage (easy to fake in tests)."""

    def put_object(self, **kwargs: Any) -> Any: ...
    def get_object(self, **kwargs: Any) -> Any: ...
    def head_object(self, **kwargs: Any) -> Any: ...
    def delete_object(self, **kwargs: Any) -> Any: ...
    def generate_presigned_url(
        self, client_method: str, *, Params: dict[str, Any], ExpiresIn: int
    ) -> str: ...


@dataclass(frozen=True)
class R2Config:
    """Connection settings for a private Cloudflare R2 bucket."""

    bucket_name: str
    endpoint_url: str
    access_key_id: str
    secret_access_key: str
    region: str = _DEFAULT_REGION

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> R2Config:
        source = os.environ if env is None else env
        required = {
            "R2_BUCKET_NAME": source.get("R2_BUCKET_NAME", "").strip(),
            "R2_ENDPOINT_URL": source.get("R2_ENDPOINT_URL", "").strip(),
            "R2_ACCESS_KEY_ID": source.get("R2_ACCESS_KEY_ID", "").strip(),
            "R2_SECRET_ACCESS_KEY": source.get("R2_SECRET_ACCESS_KEY", "").strip(),
        }
        missing = [name for name, val in required.items() if not val]
        if missing:
            raise R2ConfigurationError(
                f"Missing required Cloudflare R2 setting(s): {', '.join(missing)}."
            )
        return cls(
            bucket_name=required["R2_BUCKET_NAME"],
            endpoint_url=required["R2_ENDPOINT_URL"],
            access_key_id=required["R2_ACCESS_KEY_ID"],
            secret_access_key=required["R2_SECRET_ACCESS_KEY"],
            region=source.get("R2_REGION", _DEFAULT_REGION).strip() or _DEFAULT_REGION,
        )


@dataclass(frozen=True)
class StoredObject:
    """Metadata returned after saving a file in R2 (stored in uploaded_files)."""

    bucket_name: str
    object_key: str
    original_filename: str
    content_type: str
    size_bytes: int
    checksum_sha256: str


def compute_sha256(data: bytes) -> str:
    """Return the SHA-256 fingerprint for raw file bytes."""
    return hashlib.sha256(data).hexdigest()


def build_object_key(prefix: str, filename: str, checksum_sha256: str) -> str:
    """Create a safe, collision-resistant storage key for an uploaded file."""
    clean_prefix = prefix.strip().strip("/")
    base_name = Path(filename).name
    safe_name = _SAFE_NAME_RE.sub("_", base_name).strip("._") or "file"
    short_hash = checksum_sha256[:16]
    if clean_prefix:
        return f"{clean_prefix}/{short_hash}_{safe_name}"
    return f"{short_hash}_{safe_name}"


def build_r2_client(config: R2Config) -> Any:
    """Create a boto3 S3-compatible client pointed at Cloudflare R2."""
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=config.endpoint_url,
        aws_access_key_id=config.access_key_id,
        aws_secret_access_key=config.secret_access_key,
        region_name=config.region,
        config=Config(signature_version="s3v4"),
    )


def _is_not_found_error(error: Exception) -> bool:
    """Detect S3/R2 'object does not exist' errors without requiring botocore in tests."""
    response = getattr(error, "response", None)
    if isinstance(response, dict):
        code = str(response.get("Error", {}).get("Code", ""))
        status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if code in {"404", "NoSuchKey", "NotFound"} or status == 404:
            return True
    return isinstance(error, FileNotFoundError)


class R2Storage:
    """Idempotent upload/download wrapper for a private Cloudflare R2 bucket."""

    def __init__(self, client: S3ClientProtocol, bucket_name: str) -> None:
        clean_bucket = bucket_name.strip()
        if not clean_bucket:
            raise R2ConfigurationError("R2 bucket name cannot be empty.")
        self._client = client
        self.bucket_name = clean_bucket

    def exists(self, object_key: str) -> bool:
        """Return True if an object already exists at object_key."""
        try:
            self._client.head_object(Bucket=self.bucket_name, Key=object_key)
            return True
        except Exception as error:
            if _is_not_found_error(error):
                return False
            raise

    def upload_bytes(
        self,
        data: bytes,
        *,
        filename: str,
        prefix: str = "documents",
        content_type: str | None = None,
    ) -> StoredObject:
        """Save bytes in R2; skips re-uploading when the exact same key already exists."""
        if not data:
            raise ValueError("Cannot upload an empty file.")

        checksum = compute_sha256(data)
        object_key = build_object_key(prefix, filename, checksum)
        resolved_type = (
            content_type
            or mimetypes.guess_type(filename)[0]
            or "application/octet-stream"
        )

        if not self.exists(object_key):
            self._client.put_object(
                Bucket=self.bucket_name,
                Key=object_key,
                Body=data,
                ContentType=resolved_type,
                Metadata={"sha256": checksum},
            )

        return StoredObject(
            bucket_name=self.bucket_name,
            object_key=object_key,
            original_filename=Path(filename).name,
            content_type=resolved_type,
            size_bytes=len(data),
            checksum_sha256=checksum,
        )

    def upload_file(
        self,
        path: Path,
        *,
        prefix: str = "documents",
        content_type: str | None = None,
    ) -> StoredObject:
        """Read a local file and save it in R2."""
        if not path.is_file():
            raise FileNotFoundError(f"File not found: {path}")
        return self.upload_bytes(
            path.read_bytes(),
            filename=path.name,
            prefix=prefix,
            content_type=content_type,
        )

    def download_bytes(self, object_key: str) -> bytes:
        """Download raw file bytes from R2."""
        response = self._client.get_object(Bucket=self.bucket_name, Key=object_key)
        body = response["Body"]
        return body.read() if hasattr(body, "read") else bytes(body)

    def delete_object(self, object_key: str) -> None:
        """Delete an object from R2; silently succeeds if it was already removed."""
        clean_key = object_key.strip()
        if not clean_key:
            return
        try:
            self._client.delete_object(Bucket=self.bucket_name, Key=clean_key)
        except Exception as error:
            if not _is_not_found_error(error):
                raise

    def create_presigned_download_url(
        self, object_key: str, *, expires_in_seconds: int = 300
    ) -> str:
        """Create a short-lived download link for a private R2 file (1..3600 seconds)."""
        if not (1 <= expires_in_seconds <= 3600):
            raise ValueError("expires_in_seconds must be between 1 and 3600.")
        return self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket_name, "Key": object_key},
            ExpiresIn=expires_in_seconds,
        )
