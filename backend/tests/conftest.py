"""Shared pytest fixtures for UnreelPrompt Studio backend regression tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.providers.mock_providers import (
    MockImageProvider,
    MockScriptProvider,
    MockTTSProvider,
    MockVideoProvider,
)
from app.providers.registry import ProviderBundle
from app.storage.r2 import LocalStorageProvider


@pytest.fixture()
def test_app(tmp_path: Path):
    db_file = tmp_path / "test.sqlite3"
    storage_dir = tmp_path / "storage"
    settings = Settings(
        app_env="test",
        secret_key="test-secret-key-for-regression-suite",
        database_url=f"sqlite:///{db_file.as_posix()}",
        script_provider="mock",
        image_provider="mock",
        video_provider="mock",
        tts_provider="mock",
        storage_provider="local",
        local_storage_dir=str(storage_dir),
    )
    storage = LocalStorageProvider(storage_dir)
    providers = ProviderBundle(
        script=MockScriptProvider(),
        image=MockImageProvider(storage),
        video=MockVideoProvider(storage),
        tts=MockTTSProvider(storage),
    )
    return create_app(settings=settings, storage=storage, providers=providers)


@pytest.fixture()
def client(test_app):
    with TestClient(test_app) as c:
        yield c


def register_and_get_headers(
    client: TestClient,
    email: str = "alice@example.com",
    username: str = "alice",
    password: str = "SuperSecret123!",
) -> dict[str, str]:
    resp = client.post(
        "/auth/register",
        json={"email": email, "username": username, "password": password},
    )
    assert resp.status_code == 201, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
