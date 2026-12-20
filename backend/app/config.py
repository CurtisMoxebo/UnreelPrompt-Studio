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

    database_url: str = "mysql+pymysql://unreel:unreel_dev_pass@127.0.0.1:3306/unreelprompt"

    # Pluggable provider selection (real providers by default)
    script_provider: str = "gemini"
    image_provider: str = "runpod"
    video_provider: str = "runpod"
    tts_provider: str = "runpod"
    storage_provider: str = "r2"

    # Gemini API (external script LLM)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"

    # RunPod Serverless
    runpod_api_key: str = ""
    runpod_endpoint_id: str = ""
    runpod_poll_interval_seconds: float = 3.0
    runpod_timeout_seconds: float = 1200.0
    runpod_gpu_cost_per_second: float = 0.000525  # ~$1.89/hr (48GB Pro upper bound)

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
