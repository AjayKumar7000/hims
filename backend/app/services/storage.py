"""File storage. Files are always encrypted before they are written.

Switch backend with HIMS_STORAGE_BACKEND=local|s3. Add a new backend by
implementing the three methods of `StorageBackend`.
"""
from __future__ import annotations

import os
import uuid
from abc import ABC, abstractmethod
from functools import lru_cache
from pathlib import Path

from app.core.config import get_settings
from app.core.crypto import decrypt_bytes, encrypt_bytes


class StorageBackend(ABC):
    @abstractmethod
    def _write(self, key: str, blob: bytes) -> None: ...

    @abstractmethod
    def _read(self, key: str) -> bytes: ...

    @abstractmethod
    def delete(self, key: str) -> None: ...

    def put(self, data: bytes, prefix: str = "files") -> str:
        key = f"{prefix}/{uuid.uuid4().hex[:2]}/{uuid.uuid4().hex}.bin"
        self._write(key, encrypt_bytes(data))
        return key

    def get(self, key: str) -> bytes:
        return decrypt_bytes(self._read(key))


class LocalEncryptedStorage(StorageBackend):
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not str(p).startswith(str(self.root)):
            raise ValueError("Invalid storage key")
        return p

    def _write(self, key: str, blob: bytes) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_bytes(blob)
        os.replace(tmp, p)  # atomic

    def _read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        p = self._path(key)
        if p.exists():
            p.unlink()


class S3EncryptedStorage(StorageBackend):
    """S3 / MinIO. Requires `pip install boto3`. Data is still encrypted by HIMS
    before upload (the storage provider never sees plain files)."""

    def __init__(self) -> None:
        import boto3  # optional dependency

        s = get_settings()
        self.bucket = s.s3_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=s.s3_endpoint_url,
            aws_access_key_id=s.s3_access_key,
            aws_secret_access_key=s.s3_secret_key,
        )

    def _write(self, key: str, blob: bytes) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=blob)

    def _read(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)


@lru_cache
def get_storage() -> StorageBackend:
    s = get_settings()
    if s.storage_backend == "s3":
        return S3EncryptedStorage()
    return LocalEncryptedStorage(s.storage_dir)
