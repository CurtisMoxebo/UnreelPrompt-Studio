"""End-to-end regression tests for unified single-mode generation, DB records, retry, and R2 cleanup."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from tests.conftest import register_and_get_headers


def _wait_for_job(client: TestClient, headers: dict[str, str], job_id: str) -> dict:
    for _ in range(60):
        resp = client.get(f"/generate/jobs/{job_id}", headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        if data["status"] in ("completed", "failed"):
            return data
        time.sleep(0.05)
    raise AssertionError("Job did not finish in time")


def test_single_mode_generation_validation_db_record_and_r2_cleanup(client: TestClient) -> None:
    headers = register_and_get_headers(client, email="creator@example.com", username="creator")

    # Rejects clips over 10 seconds
    too_long = client.post(
        "/generate",
        headers=headers,
        json={
            "title": "Too Long",
            "aspect_ratio": "9:16",
            "clips": [{"script": "A clip that exceeds 10 seconds", "duration_seconds": 12}],
        },
    )
    assert too_long.status_code == 422

    # Legacy multi-mode endpoints no longer exist
    assert client.post("/generate/custom_video", headers=headers, json={}).status_code == 404
    assert client.post("/generate/personalized_video", headers=headers, json={}).status_code == 404
    assert client.get("/catalog").status_code == 404

    start = client.post(
        "/generate",
        headers={**headers, "X-Forwarded-For": "203.0.113.42"},
        json={
            "title": "Sci-Fi Short",
            "aspect_ratio": "9:16",
            "phone_model": "Director Studio CLI",
            "clips": [
                {"script": "Astronaut steps onto glowing alien sand.", "duration_seconds": 6},
                {"script": "She turns as two moons rise overhead.", "duration_seconds": 5, "use_previous_frame": True},
            ],
        },
    )
    assert start.status_code == 202
    job_id = start.json()["job_id"]

    final = _wait_for_job(client, headers, job_id)
    assert final["status"] == "completed", final
    assert final["progress_percent"] == 100
    assert final["video_id"] is not None
    assert final["download_url"] is not None
    assert final["gpu_execution_seconds"] > 0
    assert final["estimated_cost_usd"] > 0
    assert len(final["logs"]) >= 6
    assert any("Plan ready" in line for line in final["logs"])
    assert any("Stitched" in line for line in final["logs"])

    # Verify the video is downloadable
    dl = client.get(final["download_url"])
    assert dl.status_code == 200
    assert len(dl.content) > 0

    # Verify DB record in History contains all required metadata
    history = client.get("/videos", headers=headers)
    assert history.status_code == 200
    videos = history.json()
    assert len(videos) == 1
    rec = videos[0]
    assert rec["video_type"] == "video"
    assert rec["user_ip"] == "203.0.113.42"
    assert rec["phone_model"] == "Director Studio CLI"
    assert rec["length_seconds"] == 11.0
    assert rec["generation_time_seconds"] >= 0
    assert rec["gpu_execution_seconds"] == final["gpu_execution_seconds"]
    assert rec["estimated_cost_usd"] == final["estimated_cost_usd"]
    assert rec["r2_deleted"] is False

    # Update title
    patched = client.patch(
        f"/videos/{rec['id']}",
        headers=headers,
        json={"title": "My Awesome Sci-Fi Short"},
    )
    assert patched.status_code == 200
    assert patched.json()["title"] == "My Awesome Sci-Fi Short"

    # Confirm saved -> deletes object from storage immediately
    confirmed = client.post(f"/videos/{rec['id']}/confirm-saved", headers=headers)
    assert confirmed.status_code == 200
    assert confirmed.json()["r2_deleted"] is True
    assert confirmed.json()["download_url"] is None
    assert client.get(final["download_url"]).status_code == 404

    # Another user cannot see or delete this video
    other_headers = register_and_get_headers(client, email="other@example.com", username="other")
    assert client.get("/videos", headers=other_headers).json() == []
    assert client.delete(f"/videos/{rec['id']}", headers=other_headers).status_code == 404

    # Owner deletes video record
    assert client.delete(f"/videos/{rec['id']}", headers=headers).status_code == 204
    assert client.get("/videos", headers=headers).json() == []


def test_generation_with_uploaded_image_and_prompt_resource(client: TestClient) -> None:
    headers = register_and_get_headers(client, email="director@example.com", username="director")

    upload = client.post(
        "/generate/uploads",
        headers=headers,
        files={"file": ("hero.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
    )
    assert upload.status_code == 201
    uploaded_key = upload.json()["object_key"]

    start = client.post(
        "/generate",
        headers=headers,
        json={
            "title": "City Chase",
            "aspect_ratio": "16:9",
            "style_guide": "Neo-noir 35mm rain lighting, high-contrast wet asphalt reflections.",
            "audio_guide": "Hero speaks in a calm baritone voice; steady rain ambience.",
            "seed": 4242,
            "phone_model": "Pixel 9",
            "resources": [
                {"resource_id": "img_1", "kind": "image", "label": "Hero", "object_key": uploaded_key},
                {"resource_id": "bg_1", "kind": "prompt", "label": "City", "prompt": "Neon rainy street at night"},
            ],
            "clips": [
                {
                    "script": "Hero sprints down neon alley.",
                    "keyframe_prompt": "Wide low-angle still frame of the hero poised to sprint down the neon alley.",
                    "duration_seconds": 6,
                    "resource_ids": ["img_1", "bg_1"],
                    "use_previous_frame": False,
                },
                {
                    "script": "Hero leaps over a puddle.",
                    "duration_seconds": 8,
                    "resource_ids": ["img_1", "bg_1"],
                    "use_previous_frame": True,
                },
                {
                    "script": "Wide aerial pull-back over the glowing rain-slick skyline.",
                    "keyframe_prompt": "Aerial drone still frame of a neon-lit cyberpunk city skyline in rain.",
                    "duration_seconds": 5,
                    "resource_ids": [],
                    "use_previous_frame": False,
                },
            ],
        },
    )
    assert start.status_code == 202
    final = _wait_for_job(client, headers, start.json()["job_id"])
    assert final["status"] == "completed", final
    assert any("Composed keyframe for clip 1 from 2 refs" in line for line in final["logs"])
    assert any("Generated opening still for clip 3" in line for line in final["logs"])
    assert any("prev_frame=True, prev_strength=0.92, speaker_switch=False, keyframe=False, audio_locked=False, refs=2" in line for line in final["logs"])

    videos = client.get("/videos", headers=headers).json()
    assert len(videos) == 1
    assert videos[0]["title"] == "City Chase"
    assert videos[0]["video_type"] == "video"
    assert videos[0]["length_seconds"] == 19.0
    assert videos[0]["aspect_ratio"] == "16:9"


def test_audio_first_tts_voice_design_and_cross_clip_voice_clone(client: TestClient) -> None:
    headers = register_and_get_headers(client, email="voice@example.com", username="voicedir")
    start = client.post(
        "/generate",
        headers=headers,
        json={
            "title": "Locked Voices Comedy",
            "aspect_ratio": "9:16",
            "ambient_sound": "airplane_cabin",
            "captions": True,
            "voice_cast": {
                "dad": {"voice_description": "Rich expressive 56-year-old father baritone"},
                "son": {"voice_description": "Clear 24-year-old young man voice"},
            },
            "clips": [
                {
                    "script": "Father smirks at son.",
                    "duration_seconds": 5,
                    "speaker": "dad",
                    "dialogue": "She is shouting for a doctor, not a software engineer!",
                    "voice_instruct": "Smug dramatic tone",
                },
                {
                    "script": "Son protests urgently.",
                    "duration_seconds": 5,
                    "use_previous_frame": True,
                    "speaker": "son",
                    "dialogue": "Dad, seriously, this is not the time!",
                },
                {
                    "script": "Father drops deadpan punchline.",
                    "duration_seconds": 5,
                    "use_previous_frame": True,
                    "speaker": "dad",
                    "dialogue": "Go ahead and save him as a PDF.",
                    "voice_instruct": "Cold deadpan delivery",
                },
                {
                    "script": "Silent reaction beat.",
                    "duration_seconds": 3,
                    "use_previous_frame": True,
                    "allow_camera_look": True,
                },
            ],
        },
    )
    assert start.status_code == 202
    final = _wait_for_job(client, headers, start.json()["job_id"])
    assert final["status"] == "completed", final
    assert any("clip 1 (speaker=dad, mode=voice_design" in line for line in final["logs"])
    assert any("clip 2 (speaker=son, mode=voice_design" in line for line in final["logs"])
    assert any("clip 3 (speaker=dad, mode=voice_clone" in line for line in final["logs"])
    assert any("Prepared frozen silent WAV for clip 4" in line for line in final["logs"])
    assert any("prev_strength=0.78, speaker_switch=True" in line for line in final["logs"])
    assert any("audio_locked=True" in line for line in final["logs"])


def test_retry_failed_job_endpoint(client: TestClient) -> None:
    headers = register_and_get_headers(client, email="retry@example.com", username="retrier")
    start = client.post(
        "/generate",
        headers=headers,
        json={
            "title": "Retry Test",
            "clips": [{"script": "A quick clip to test retry", "duration_seconds": 4}],
        },
    )
    assert start.status_code == 202
    job_id = start.json()["job_id"]
    _wait_for_job(client, headers, job_id)

    # Cannot retry a completed job
    bad_retry = client.post(f"/generate/jobs/{job_id}/retry", headers=headers)
    assert bad_retry.status_code == 400

    # Mark job as failed and verify retry enqueues a fresh job with same payload
    job = client.app.state.queue_manager.get_job(job_id)
    job.status = "failed"
    retried = client.post(f"/generate/jobs/{job_id}/retry", headers=headers)
    assert retried.status_code == 202
    new_job_id = retried.json()["job_id"]
    assert new_job_id != job_id
    final = _wait_for_job(client, headers, new_job_id)
    assert final["status"] == "completed"


def test_preview_keyframes_returns_base64_stills_without_running_video(client: TestClient) -> None:
    import base64

    headers = register_and_get_headers(client, email="preview@example.com", username="previewer")
    resp = client.post(
        "/generate/preview-keyframes",
        headers=headers,
        json={
            "title": "Keyframe QA",
            "aspect_ratio": "9:16",
            "style_guide": "Candid 35mm cinema still.",
            "clips": [
                {
                    "script": "Clip 1 opening shot.",
                    "keyframe_prompt": "Wide shot of a cafe counter.",
                    "duration_seconds": 5,
                },
                {
                    "script": "Clip 2 continues clip 1.",
                    "duration_seconds": 4,
                    "use_previous_frame": True,
                },
                {
                    "script": "Clip 3 new angle.",
                    "keyframe_prompt": "Close-up two-shot at booth.",
                    "duration_seconds": 5,
                    "use_previous_frame": False,
                },
            ],
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["title"] == "Keyframe QA"
    kfs = data["keyframes"]
    # Only clips with fresh keyframes (clip 0 and clip 2) are returned; clip 1 uses prev_frame
    assert [k["clip_index"] for k in kfs] == [0, 2]
    for item in kfs:
        raw = base64.b64decode(item["png_base64"])
        assert raw.startswith(b"\x89PNG")
