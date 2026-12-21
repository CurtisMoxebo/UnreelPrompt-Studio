"""RunPod Serverless handler with pluggable task dispatch (ComfyUI + Qwen3-TTS)."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Callable

from comfy_client import ComfyClient
from storage import WorkerStorage
from tts_engine import QwenTTSEngine
from workflows.flux_image import build_flux_image_workflow
from workflows.flux_kontext import build_flux_kontext_workflow
from workflows.ltx25_clip import build_ltx25_clip_workflow

TaskHandler = Callable[[dict[str, Any], ComfyClient, WorkerStorage], dict[str, Any]]
TASK_REGISTRY: dict[str, TaskHandler] = {}

_TTS_ENGINE: QwenTTSEngine | None = None


def get_tts_engine() -> QwenTTSEngine:
    global _TTS_ENGINE
    if _TTS_ENGINE is None:
        _TTS_ENGINE = QwenTTSEngine()
    return _TTS_ENGINE


def register_task(name: str) -> Callable[[TaskHandler], TaskHandler]:
    def decorator(fn: TaskHandler) -> TaskHandler:
        TASK_REGISTRY[name] = fn
        return fn

    return decorator


@register_task("generate_audio")
def handle_generate_audio(
    payload: dict[str, Any], comfy: ComfyClient, storage: WorkerStorage
) -> dict[str, Any]:
    tts = get_tts_engine()
    ref_audio_key = payload.get("ref_audio_key")
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_root = Path(tmpdir)
        local_ref: Path | None = None
        if ref_audio_key:
            local_ref = storage.download_file(ref_audio_key, tmp_root / f"ref_{Path(ref_audio_key).name}")

        out_wav = tmp_root / "speech.wav"
        duration = tts.synthesize(
            text=payload["text"],
            output_path=out_wav,
            language=payload.get("language", "English"),
            instruct=payload.get("instruct", ""),
            ref_audio_path=local_ref,
            ref_text=payload.get("ref_text"),
        )
        output_key = payload["output_key"]
        storage.upload_file(out_wav, output_key, content_type="audio/wav")
        return {
            "output_key": output_key,
            "duration_seconds": round(duration, 3),
            "task": "generate_audio",
        }


@register_task("generate_image")
def handle_generate_image(
    payload: dict[str, Any], comfy: ComfyClient, storage: WorkerStorage
) -> dict[str, Any]:
    workflow = build_flux_image_workflow(
        prompt=payload["prompt"],
        aspect_ratio=payload.get("aspect_ratio", "9:16"),
        seed=int(payload.get("seed", 42)),
        steps=int(payload.get("steps", 20)),
    )
    outputs = comfy.execute_workflow(workflow, timeout_seconds=360)
    if not outputs:
        raise RuntimeError("Flux workflow produced no output image")
    output_key = payload["output_key"]
    storage.upload_file(outputs[0], output_key, content_type="image/png")
    return {"output_key": output_key, "task": "generate_image"}


@register_task("compose_keyframe")
def handle_compose_keyframe(
    payload: dict[str, Any], comfy: ComfyClient, storage: WorkerStorage
) -> dict[str, Any]:
    ref_keys: list[str] = list(payload.get("reference_image_keys") or [])
    if not ref_keys:
        raise ValueError("compose_keyframe requires at least one reference_image_key")

    ref_names: list[str] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_root = Path(tmpdir)
        for idx, key in enumerate(ref_keys[:4]):
            local_ref = storage.download_file(key, tmp_root / f"kref_{idx}_{Path(key).name}")
            ref_names.append(comfy.upload_input_file(local_ref))

        workflow = build_flux_kontext_workflow(
            prompt=payload["prompt"],
            reference_image_names=ref_names,
            aspect_ratio=payload.get("aspect_ratio", "9:16"),
            seed=int(payload.get("seed", 42)),
            steps=int(payload.get("steps", 20)),
        )
        outputs = comfy.execute_workflow(workflow, timeout_seconds=360)
        if not outputs:
            raise RuntimeError("FLUX.1-Kontext workflow produced no output keyframe")
        output_key = payload["output_key"]
        storage.upload_file(outputs[0], output_key, content_type="image/png")
        return {"output_key": output_key, "task": "compose_keyframe"}


@register_task("generate_video")
def handle_generate_video(
    payload: dict[str, Any], comfy: ComfyClient, storage: WorkerStorage
) -> dict[str, Any]:
    prev_frame_name: str | None = None
    ref_image_names: list[str] = []
    input_audio_name: str | None = None

    prev_frame_key = payload.get("previous_frame_key")
    audio_key = payload.get("audio_key")
    raw_ref_keys: list[str] = list(payload.get("reference_image_keys") or [])
    legacy_ref_key = payload.get("reference_image_key")
    if legacy_ref_key and legacy_ref_key not in raw_ref_keys:
        raw_ref_keys.insert(0, legacy_ref_key)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_root = Path(tmpdir)
        if prev_frame_key:
            local_prev = storage.download_file(prev_frame_key, tmp_root / f"prev_{Path(prev_frame_key).name}")
            prev_frame_name = comfy.upload_input_file(local_prev)
        elif raw_ref_keys:
            first_ref_key = raw_ref_keys[0]
            local_ref = storage.download_file(first_ref_key, tmp_root / f"ref_0_{Path(first_ref_key).name}")
            ref_image_names.append(comfy.upload_input_file(local_ref))

        if audio_key:
            local_audio = storage.download_file(audio_key, tmp_root / f"aud_{Path(audio_key).name}")
            input_audio_name = comfy.upload_input_audio(local_audio)

        wf_kwargs: dict[str, Any] = {
            "prompt": payload["prompt"],
            "duration_seconds": float(payload.get("duration_seconds", 5.0)),
            "aspect_ratio": payload.get("aspect_ratio", "9:16"),
            "fps": int(payload.get("fps", 24)),
            "seed": int(payload.get("seed", 42)),
            "steps": int(payload.get("steps", 8)),
            "reference_image_names": ref_image_names,
            "previous_frame_name": prev_frame_name,
            "input_audio_name": input_audio_name,
            "enable_upscale": bool(payload.get("enable_upscale", True)),
        }
        if payload.get("negative_prompt"):
            wf_kwargs["negative_prompt"] = str(payload["negative_prompt"])
        if payload.get("previous_frame_strength") is not None:
            wf_kwargs["previous_frame_strength"] = float(payload["previous_frame_strength"])
        workflow = build_ltx25_clip_workflow(**wf_kwargs)
        outputs = comfy.execute_workflow(workflow, timeout_seconds=1150)
        if not outputs:
            raise RuntimeError("LTX-2.5 workflow produced no output video")
        output_key = payload["output_key"]
        storage.upload_file(outputs[0], output_key, content_type="video/mp4")
        return {"output_key": output_key, "task": "generate_video"}


def dispatch_job(
    job_input: dict[str, Any],
    comfy: ComfyClient | None = None,
    storage: WorkerStorage | None = None,
) -> dict[str, Any]:
    task = job_input.get("task")
    if task not in TASK_REGISTRY:
        raise ValueError(f"Unknown task {task!r}. Registered tasks: {sorted(TASK_REGISTRY)}")
    comfy_client = comfy or ComfyClient()
    if task != "generate_audio":
        # Free Qwen3-TTS GPU VRAM before ComfyUI loads Flux or LTX-2.5
        if _TTS_ENGINE is not None:
            _TTS_ENGINE.unload()
        comfy_client.ensure_started()
    worker_storage = storage or WorkerStorage()
    return TASK_REGISTRY[task](job_input, comfy_client, worker_storage)


def handler(job: dict[str, Any]) -> dict[str, Any]:
    return dispatch_job(job.get("input", {}))


if __name__ == "__main__":
    import runpod

    runpod.serverless.start({"handler": handler})
