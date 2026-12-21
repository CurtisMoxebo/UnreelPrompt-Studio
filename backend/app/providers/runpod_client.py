"""RunPod Serverless client implementing ImageProvider (Flux) and VideoProvider (LTX-2.5)."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import httpx

from app.config import Settings
from app.providers.base import AudioResult, ImageProvider, TTSProvider, VideoProvider

logger = logging.getLogger("unreel.runpod")


class RunPodClient:
    def __init__(self, settings: Settings) -> None:
        if not settings.runpod_api_key or not settings.runpod_endpoint_id:
            raise ValueError("RUNPOD_API_KEY and RUNPOD_ENDPOINT_ID are required for RunPod providers")
        self.api_key = settings.runpod_api_key
        self.endpoint_id = settings.runpod_endpoint_id
        self.poll_interval = settings.runpod_poll_interval_seconds
        self.timeout = settings.runpod_timeout_seconds
        self.base_url = f"https://api.runpod.ai/v2/{self.endpoint_id}"

    async def run_and_wait(self, payload: dict[str, Any]) -> tuple[dict[str, Any], float]:
        headers = {"Authorization": f"Bearer {self.api_key}"}
        task_name = payload.get("task", "unknown")
        t0 = time.monotonic()
        logger.info("Submitting RunPod task=%s to endpoint=%s", task_name, self.endpoint_id)
        async with httpx.AsyncClient(timeout=60.0, headers=headers) as client:
            start = await client.post(f"{self.base_url}/run", json={"input": payload})
            start.raise_for_status()
            job_id = start.json()["id"]
            logger.info("RunPod job submitted: runpod_job_id=%s task=%s", job_id, task_name)

            last_state: str | None = None
            deadline = time.monotonic() + self.timeout
            while time.monotonic() < deadline:
                status_resp = await client.get(f"{self.base_url}/status/{job_id}")
                status_resp.raise_for_status()
                data = status_resp.json()
                state = data.get("status")
                if state != last_state:
                    logger.info(
                        "RunPod job %s status -> %s (%.1fs elapsed)",
                        job_id,
                        state,
                        time.monotonic() - t0,
                    )
                    last_state = state
                if state == "COMPLETED":
                    exec_ms = data.get("executionTime")
                    exec_sec = (
                        float(exec_ms) / 1000.0
                        if exec_ms is not None
                        else round(time.monotonic() - t0, 2)
                    )
                    logger.info(
                        "RunPod job %s completed: executionTime=%.2fs",
                        job_id,
                        exec_sec,
                    )
                    return data.get("output", {}), exec_sec
                if state in ("FAILED", "CANCELLED", "TIMED_OUT"):
                    logger.error("RunPod job %s failed (%s): %s", job_id, state, data.get("error"))
                    raise RuntimeError(f"RunPod job {job_id} ended with {state}: {data.get('error')}")
                await asyncio.sleep(self.poll_interval)
            try:
                await client.post(f"{self.base_url}/cancel/{job_id}")
                logger.warning("Cancelled timed-out RunPod job %s", job_id)
            except Exception:
                pass
            raise TimeoutError(f"RunPod job {job_id} exceeded {self.timeout}s timeout")


class RunPodImageProvider(ImageProvider):
    def __init__(self, settings: Settings) -> None:
        self._client = RunPodClient(settings)
        self.last_execution_seconds = 0.0

    async def generate_image(
        self,
        *,
        prompt: str,
        aspect_ratio: str,
        output_key: str,
        seed: int = 42,
    ) -> str:
        output, exec_sec = await self._client.run_and_wait(
            {
                "task": "generate_image",
                "prompt": prompt,
                "aspect_ratio": aspect_ratio,
                "output_key": output_key,
                "seed": seed,
            }
        )
        self.last_execution_seconds = exec_sec
        return str(output.get("output_key", output_key))

    async def compose_keyframe(
        self,
        *,
        prompt: str,
        reference_image_keys: list[str],
        aspect_ratio: str,
        output_key: str,
        seed: int = 42,
    ) -> str:
        output, exec_sec = await self._client.run_and_wait(
            {
                "task": "compose_keyframe",
                "prompt": prompt,
                "reference_image_keys": reference_image_keys,
                "aspect_ratio": aspect_ratio,
                "output_key": output_key,
                "seed": seed,
            }
        )
        self.last_execution_seconds = exec_sec
        return str(output.get("output_key", output_key))


class RunPodTTSProvider(TTSProvider):
    def __init__(self, settings: Settings) -> None:
        self._client = RunPodClient(settings)
        self.last_execution_seconds = 0.0

    async def generate_audio(
        self,
        *,
        text: str,
        output_key: str,
        language: str = "English",
        instruct: str = "",
        ref_audio_key: str | None = None,
        ref_text: str | None = None,
    ) -> AudioResult:
        payload: dict[str, Any] = {
            "task": "generate_audio",
            "text": text,
            "output_key": output_key,
            "language": language,
            "instruct": instruct,
        }
        if ref_audio_key:
            payload["ref_audio_key"] = ref_audio_key
        if ref_text:
            payload["ref_text"] = ref_text
        output, exec_sec = await self._client.run_and_wait(payload)
        self.last_execution_seconds = exec_sec
        return AudioResult(
            object_key=str(output.get("output_key", output_key)),
            duration_seconds=float(output.get("duration_seconds", 3.0)),
        )


class RunPodVideoProvider(VideoProvider):
    def __init__(self, settings: Settings) -> None:
        self._client = RunPodClient(settings)
        self.last_execution_seconds = 0.0

    async def generate_clip(
        self,
        *,
        prompt: str,
        duration_seconds: float,
        aspect_ratio: str,
        output_key: str,
        reference_image_key: str | None = None,
        reference_image_keys: list[str] | None = None,
        previous_frame_key: str | None = None,
        previous_frame_strength: float | None = None,
        audio_key: str | None = None,
        negative_prompt: str | None = None,
        seed: int = 42,
    ) -> str:
        payload: dict[str, Any] = {
            "task": "generate_video",
            "prompt": prompt,
            "duration_seconds": duration_seconds,
            "aspect_ratio": aspect_ratio,
            "output_key": output_key,
            "seed": seed,
            "enable_upscale": True,
        }
        refs = list(reference_image_keys or [])
        if reference_image_key and reference_image_key not in refs:
            refs.insert(0, reference_image_key)
        if refs:
            payload["reference_image_keys"] = refs
        if previous_frame_key:
            payload["previous_frame_key"] = previous_frame_key
            if previous_frame_strength is not None:
                payload["previous_frame_strength"] = round(float(previous_frame_strength), 3)
        if audio_key:
            payload["audio_key"] = audio_key
        if negative_prompt:
            payload["negative_prompt"] = negative_prompt
        output, exec_sec = await self._client.run_and_wait(payload)
        self.last_execution_seconds = exec_sec
        return str(output.get("output_key", output_key))
