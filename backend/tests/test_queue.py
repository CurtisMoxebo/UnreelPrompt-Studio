"""Regression tests verifying single-active-user FIFO queue and live queue positions."""

from __future__ import annotations

import asyncio

import pytest

from app.pipeline.queue_manager import GenerationJob, SingleUserQueueManager


@pytest.mark.asyncio
async def test_only_one_user_runs_at_a_time_and_positions_update() -> None:
    started_order: list[str] = []
    currently_running = 0
    max_concurrent = 0
    gate = asyncio.Event()

    async def fake_runner(job: GenerationJob) -> None:
        nonlocal currently_running, max_concurrent
        currently_running += 1
        max_concurrent = max(max_concurrent, currently_running)
        started_order.append(job.user_id)
        try:
            await gate.wait()
        finally:
            currently_running -= 1

    qm = SingleUserQueueManager(runner=fake_runner)
    qm.start()

    job1 = qm.enqueue(user_id="u1", video_type="custom_video", payload={}, user_ip="1.1.1.1", phone_model="iPhone")
    # Let event loop pick up job1
    await asyncio.sleep(0.05)

    job2 = qm.enqueue(user_id="u2", video_type="custom_video", payload={}, user_ip="2.2.2.2", phone_model="Pixel")
    job3 = qm.enqueue(user_id="u3", video_type="custom_video", payload={}, user_ip="3.3.3.3", phone_model="Galaxy")

    # Verify queue positions while job1 is running
    assert qm.get_queue_position(job1.job_id) == 0
    assert qm.get_queue_position(job2.job_id) == 1
    assert qm.get_queue_position(job3.job_id) == 2

    # Same user cannot double-enqueue while active or queued
    with pytest.raises(ValueError, match="already have"):
        qm.enqueue(user_id="u2", video_type="custom_video", payload={}, user_ip="2.2.2.2", phone_model="Pixel")

    # Release all jobs and verify sequential FIFO execution with max_concurrent == 1
    gate.set()
    for _ in range(50):
        if job3.status == "completed":
            break
        await asyncio.sleep(0.02)

    await qm.stop()
    assert max_concurrent == 1
    assert started_order == ["u1", "u2", "u3"]
    assert job1.status == job2.status == job3.status == "completed"
