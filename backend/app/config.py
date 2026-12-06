"""Application configuration loaded from environment / .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parents[1] / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    secret_key: str = "dev-insecure-secret-key-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24 * 7  # 7 days

    database_url: str = "mysql+pymysql://unreel:unreel_dev_pass@127.0.0.1:3306/unreelprompt"

    # Pluggable provider selection
    script_provider: str = "mock"  # gemini | groq | mock
    image_provider: str = "mock"  # runpod | mock
    video_provider: str = "mock"  # runpod | mock
    storage_provider: str = "local"  # r2 | local

    # Script LLM keys
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    # RunPod Serverless
    runpod_api_key: str = ""
    runpod_endpoint_id: str = ""
    runpod_poll_interval_seconds: float = 3.0
    runpod_timeout_seconds: float = 600.0

    # Cloudflare R2 / S3
    s3_endpoint: str = ""
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_bucket: str = "unreelprompt-media"
    s3_region: str = "auto"

    local_storage_dir: str = str(Path(__file__).resolve().parents[1] / ".tmp_storage")
    ffmpeg_bin: str = "ffmpeg"


@lru_cache
def get_settings() -> Settings:
    return Settings()
