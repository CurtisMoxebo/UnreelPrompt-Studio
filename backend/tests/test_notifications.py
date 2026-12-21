"""Regression tests for push token registration, active job lookup, timestamps, and push payloads."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.notifications.push import build_job_notification_payload, is_valid_expo_push_token
from app.pipeline.queue_manager import GenerationJob, SingleUserQueueManager
from tests.conftest import register_and_get_headers


def test_push_token_register_and_clear(client: TestClient) -> None:
    headers = register_and_get_headers(client, email="push@example.com", username="pusher")

    put_resp = client.put(
        "/auth/push-token",
        headers=headers,
        json={"expo_push_token": "ExponentPushToken[abc123xyz999]"},
    )
    assert put_resp.status_code == 204

    del_resp = client.delete("/auth/push-token", headers=headers)
    assert del_resp.status_code == 204


def test_active_job_endpoint_and_timestamps(client: TestClient) -> None:
    headers = register_and_get_headers(client, email="active@example.com", username="activeuser")

    empty = client.get("/generate/jobs/active", headers=headers)
    assert empty.status_code == 200
    assert empty.json() == {"job": None}

    start = client.post(
        "/generate",
        headers=headers,
        json={
            "title": "Active Test",
            "clips": [{"script": "A quick comedy clip", "duration_seconds": 5}],
        },
    )
    assert start.status_code == 202
    data = start.json()
    assert data["created_at"] is not None

    # Poll until finished and check timestamps are populated
    job_id = data["job_id"]
    for _ in range(60):
        resp = client.get(f"/generate/jobs/{job_id}", headers=headers)
        snap = resp.json()
        if snap["status"] in ("completed", "failed"):
            assert snap["started_at"] is not None
            assert snap["completed_at"] is not None
            break
    else:
        raise AssertionError("Job did not finish in time")

    after = client.get("/generate/jobs/active", headers=headers)
    assert after.status_code == 200
    assert after.json() == {"job": None}


def test_expo_push_token_validation_and_payloads() -> None:
    assert is_valid_expo_push_token("ExponentPushToken[abc123]") is True
    assert is_valid_expo_push_token("ExpoPushToken[xyz789]") is True
    assert is_valid_expo_push_token("invalid-token") is False
    assert is_valid_expo_push_token(None) is False

    completed_job = GenerationJob(
        job_id="job-1",
        user_id="user-1",
        video_type="video",
        payload={},
        user_ip="127.0.0.1",
        phone_model="Pixel",
        status="completed",
        title="Space Cat",
        video_id="vid-1",
    )
    ok_payload = build_job_notification_payload("ExponentPushToken[abc123]", completed_job)
    assert ok_payload["title"] == "Video Ready!"
    assert "Space Cat" in str(ok_payload["body"])
    assert ok_payload["data"]["status"] == "completed"  # type: ignore[index]

    failed_job = GenerationJob(
        job_id="job-2",
        user_id="user-1",
        video_type="video",
        payload={},
        user_ip="127.0.0.1",
        phone_model="Pixel",
        status="failed",
        title="Space Cat",
        error="RunPod timeout",
    )
    err_payload = build_job_notification_payload("ExponentPushToken[abc123]", failed_job)
    assert err_payload["title"] == "Video Generation Failed"
    assert "RunPod timeout" in str(err_payload["body"])
    assert err_payload["data"]["status"] == "failed"  # type: ignore[index]


@pytest.mark.asyncio
async def test_on_job_finished_hook_fires_for_success_and_failure() -> None:
    notified: list[tuple[str, str]] = []

    async def runner(job: GenerationJob) -> None:
        if job.payload.get("should_fail"):
            raise RuntimeError("boom")

    async def on_finished(job: GenerationJob) -> None:
        notified.append((job.job_id, job.status))

    qm = SingleUserQueueManager(runner=runner, on_job_finished=on_finished)
    qm.start()

    j1 = qm.enqueue(user_id="u1", video_type="video", payload={}, user_ip="1.1.1.1", phone_model="Pixel")
    j2 = qm.enqueue(
        user_id="u2",
        video_type="video",
        payload={"should_fail": True},
        user_ip="2.2.2.2",
        phone_model="Pixel",
    )

    for _ in range(50):
        if len(notified) == 2:
            break
        await asyncio.sleep(0.02)

    await qm.stop()
    assert notified == [(j1.job_id, "completed"), (j2.job_id, "failed")]
    assert j1.started_at is not None and j1.completed_at is not None
    assert j2.started_at is not None and j2.completed_at is not None
