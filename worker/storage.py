"""R2 / S3-compatible object storage helper for the RunPod worker."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import boto3
from botocore.config import Config


class WorkerStorage:
    def __init__(
        self,
        endpoint: Optional[str] = None,
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        bucket: Optional[str] = None,
    ) -> None:
        self.endpoint = endpoint or os.environ["S3_ENDPOINT"]
        self.access_key = access_key or os.environ["S3_ACCESS_KEY"]
        self.secret_key = secret_key or os.environ["S3_SECRET_KEY"]
        self.bucket = bucket or os.environ.get("S3_BUCKET", "unreelprompt-media")
        self._client = boto3.client(
            "s3",
            endpoint_url=self.endpoint,
            aws_access_key_id=self.access_key,
            aws_secret_access_key=self.secret_key,
            region_name=os.environ.get("S3_REGION", "auto"),
            config=Config(signature_version="s3v4"),
        )

    def download_file(self, object_key: str, dest_path: Path) -> Path:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        self._client.download_file(self.bucket, object_key, str(dest_path))
        return dest_path

    def upload_file(
        self, local_path: Path, object_key: str, content_type: str
    ) -> str:
        self._client.upload_file(
            str(local_path),
            self.bucket,
            object_key,
            ExtraArgs={"ContentType": content_type},
        )
        return object_key
