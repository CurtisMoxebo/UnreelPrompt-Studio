"""Regression tests for catalog, payload validation, and pluggable strategy extensibility."""

from __future__ import annotations

from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.providers.base import SceneSpec
from app.providers.registry import ProviderBundle
from app.strategies.base import ExecutionPlan, ProgressCallback, VideoGenerationStrategy
from app.strategies.registry import STRATEGY_REGISTRY, register_strategy
from tests.conftest import register_and_get_headers


def test_catalog_exposes_all_options(client: TestClient) -> None:
    resp = client.get("/catalog")
    assert resp.status_code == 200
    data = resp.json()
    ids = {g["id"] for g in data["generation_types"]}
    assert {"custom_video", "personalized_video", "custom_prompt"} <= ids
    assert data["max_scene_length_seconds"] == 10
    assert {c["id"] for c in data["character_types"]} == {"animated", "real_human"}
    assert {a["id"] for a in data["aspect_ratios"]} == {"9:16", "16:9"}


def test_custom_video_validation_rejects_invalid_bounds_and_genre(client: TestClient) -> None:
    headers = register_and_get_headers(client)
    bad_bounds = client.post(
        "/generate/custom_video",
        headers=headers,
        json={"character_type": "animated", "genre": "comedy", "min_length_seconds": 40, "max_length_seconds": 20},
    )
    assert bad_bounds.status_code == 422

    bad_genre = client.post(
        "/generate/custom_video",
        headers=headers,
        json={"character_type": "animated", "genre": "nonexistent_genre"},
    )
    assert bad_genre.status_code == 422


def test_personalized_video_rejects_scene_over_10_seconds(client: TestClient) -> None:
    headers = register_and_get_headers(client)
    resp = client.post(
        "/generate/personalized_video",
        headers=headers,
        json={
            "title": "Too Long",
            "aspect_ratio": "9:16",
            "scenes": [{"script": "A scene that is too long", "duration_seconds": 12}],
        },
    )
    assert resp.status_code == 422


def test_registering_new_video_strategy_works_seamlessly(client: TestClient) -> None:
    class DemoPayload(BaseModel):
        topic: str
        phone_model: str = "TestPhone"

    class DemoStrategy(VideoGenerationStrategy):
        name = "demo_custom_type"
        label = "Demo"
        description = "Dynamically registered test strategy"
        enabled = True
        payload_model = DemoPayload

        async def build_plan(
            self,
            payload: BaseModel,
            providers: ProviderBundle,
            report_progress: ProgressCallback,
        ) -> ExecutionPlan:
            assert isinstance(payload, DemoPayload)
            return ExecutionPlan(
                title=f"Demo: {payload.topic}",
                video_type=self.name,
                aspect_ratio="9:16",
                scenes=[SceneSpec(index=0, script=payload.topic, duration_seconds=5.0)],
            )

    register_strategy(DemoStrategy())
    try:
        headers = register_and_get_headers(client)
        resp = client.post(
            "/generate/demo_custom_type",
            headers=headers,
            json={"topic": "Space cats"},
        )
        assert resp.status_code == 202
        assert resp.json()["video_type"] == "demo_custom_type"
    finally:
        STRATEGY_REGISTRY.pop("demo_custom_type", None)
