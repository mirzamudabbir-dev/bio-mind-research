"""Offline unit tests for the Cloudflare R2 file storage helper."""

import io
from pathlib import Path
from typing import Any

import pytest

from biomind.persistence import (
    R2Config,
    R2ConfigurationError,
    R2Storage,
    build_object_key,
    compute_sha256,
)


class _FakeS3Client:
    """In-memory fake S3 client so tests never hit the real network."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], dict[str, Any]] = {}
        self.put_calls = 0

    def head_object(self, **kwargs: Any) -> dict[str, Any]:
        key = (kwargs["Bucket"], kwargs["Key"])
        if key not in self.objects:
            raise FileNotFoundError("not found")
        return {"ContentLength": len(self.objects[key]["Body"])}

    def put_object(self, **kwargs: Any) -> dict[str, Any]:
        key = (kwargs["Bucket"], kwargs["Key"])
        self.objects[key] = kwargs
        self.put_calls += 1
        return {"ETag": "fake-etag"}

    def get_object(self, **kwargs: Any) -> dict[str, Any]:
        key = (kwargs["Bucket"], kwargs["Key"])
        if key not in self.objects:
            raise FileNotFoundError("not found")
        return {"Body": io.BytesIO(self.objects[key]["Body"])}

    def generate_presigned_url(
        self, client_method: str, *, Params: dict[str, Any], ExpiresIn: int
    ) -> str:
        return f"https://example.invalid/{Params['Bucket']}/{Params['Key']}?exp={ExpiresIn}"


def test_r2_config_from_env_validates_required_vars() -> None:
    with pytest.raises(R2ConfigurationError, match="R2_BUCKET_NAME"):
        R2Config.from_env(env={})

    cfg = R2Config.from_env(
        env={
            "R2_BUCKET_NAME": "biomind-docs",
            "R2_ENDPOINT_URL": "https://acct.r2.cloudflarestorage.com",
            "R2_ACCESS_KEY_ID": "key",
            "R2_SECRET_ACCESS_KEY": "secret",
        }
    )
    assert cfg.bucket_name == "biomind-docs"
    assert cfg.region == "auto"


def test_build_object_key_sanitizes_unsafe_paths() -> None:
    checksum = compute_sha256(b"hello")
    key = build_object_key("/documents/", "../../weird paper (1).pdf", checksum)
    assert key == f"documents/{checksum[:16]}_weird_paper_1_.pdf"
    assert ".." not in key


def test_upload_is_idempotent_and_round_trips(tmp_path: Path) -> None:
    client = _FakeS3Client()
    storage = R2Storage(client, "biomind-docs")

    sample = tmp_path / "study.txt"
    sample.write_bytes(b"Sample genomic research text")

    first = storage.upload_file(sample, prefix="papers")
    second = storage.upload_file(sample, prefix="papers")

    assert first == second
    assert client.put_calls == 1
    assert first.content_type == "text/plain"
    assert first.size_bytes == len(b"Sample genomic research text")
    assert storage.exists(first.object_key) is True
    assert storage.download_bytes(first.object_key) == b"Sample genomic research text"


def test_upload_empty_and_presigned_expiry_checks() -> None:
    client = _FakeS3Client()
    storage = R2Storage(client, "biomind-docs")

    with pytest.raises(ValueError, match="empty"):
        storage.upload_bytes(b"", filename="empty.pdf")

    url = storage.create_presigned_download_url("papers/abc.pdf", expires_in_seconds=120)
    assert "exp=120" in url

    with pytest.raises(ValueError, match="between 1 and 3600"):
        storage.create_presigned_download_url("papers/abc.pdf", expires_in_seconds=9999)
