"""Pluggable object storage: Cloudflare R2 (production) and Local filesystem (dev/tests)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

import boto3
from botocore.config import Config

from app.config import Settings


class StorageProvider(ABC):
    @abstractmethod
    def upload_bytes(self, data: bytes, object_key: str, content_type: str) -> str:
        ...

    @abstractmethod
    def upload_file(self, local_path: Path, object_key: str, content_type: str) -> str:
        ...

    @abstractmethod
    def download_file(self, object_key: str, dest_path: Path) -> Path:
        ...

    @abstractmethod
    def delete_object(self, object_key: str) -> None:
        ...

    @abstractmethod
    def delete_objects(self, object_keys: list[str]) -> None:
        ...

    @abstractmethod
    def presigned_download_url(self, object_key: str, expires_in: int = 3600) -> str:
        ...


class R2StorageProvider(StorageProvider):
    def __init__(self, settings: Settings) -> None:
        self.bucket = settings.s3_bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
            config=Config(signature_version="s3v4"),
        )

    def upload_bytes(self, data: bytes, object_key: str, content_type: str) -> str:
        self._client.put_object(
            Bucket=self.bucket,
            Key=object_key,
            Body=data,
            ContentType=content_type,
        )
        return object_key

    def upload_file(self, local_path: Path, object_key: str, content_type: str) -> str:
        self._client.upload_file(
            str(local_path),
            self.bucket,
            object_key,
            ExtraArgs={"ContentType": content_type},
        )
        return object_key

    def download_file(self, object_key: str, dest_path: Path) -> Path:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        self._client.download_file(self.bucket, object_key, str(dest_path))
        return dest_path

    def delete_object(self, object_key: str) -> None:
        self._client.delete_object(Bucket=self.bucket, Key=object_key)

    def delete_objects(self, object_keys: list[str]) -> None:
        keys = [k for k in object_keys if k]
        if not keys:
            return
        self._client.delete_objects(
            Bucket=self.bucket,
            Delete={"Objects": [{"Key": k} for k in keys], "Quiet": True},
        )

    def presigned_download_url(self, object_key: str, expires_in: int = 3600) -> str:
        return self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": object_key},
            ExpiresIn=expires_in,
        )


class LocalStorageProvider(StorageProvider):
    """Filesystem-backed storage used for local dev and regression tests."""

    def __init__(self, root_dir: str | Path) -> None:
        self.root = Path(root_dir)
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, object_key: str) -> Path:
        clean = object_key.lstrip("/")
        path = (self.root / clean).resolve()
        if not str(path).startswith(str(self.root.resolve())):
            raise ValueError(f"Invalid object key: {object_key!r}")
        return path

    def upload_bytes(self, data: bytes, object_key: str, content_type: str) -> str:
        path = self._resolve(object_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return object_key

    def upload_file(self, local_path: Path, object_key: str, content_type: str) -> str:
        return self.upload_bytes(local_path.read_bytes(), object_key, content_type)

    def download_file(self, object_key: str, dest_path: Path) -> Path:
        src = self._resolve(object_key)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(src.read_bytes())
        return dest_path

    def delete_object(self, object_key: str) -> None:
        path = self._resolve(object_key)
        if path.exists():
            path.unlink()

    def delete_objects(self, object_keys: list[str]) -> None:
        for key in object_keys:
            if key:
                self.delete_object(key)

    def presigned_download_url(self, object_key: str, expires_in: int = 3600) -> str:
        return f"/media/{object_key.lstrip('/')}"


def create_storage_provider(settings: Settings) -> StorageProvider:
    if settings.storage_provider == "r2":
        return R2StorageProvider(settings)
    return LocalStorageProvider(settings.local_storage_dir)
