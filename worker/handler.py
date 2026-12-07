"""RunPod Serverless handler with pluggable task dispatch."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Callable

from comfy_client import ComfyClient
from storage import WorkerStorage
from workflows.flux_image import build_flux_image_workflow
from workflows.ltx25_scene import build_ltx25_scene_workflow

TaskHandler = Callable[[dict[str, Any], ComfyClient, WorkerStorage], dict[str, Any]]
TASK_REGISTRY: dict[str, TaskHandler] = {}


def register_task(name: str) -> Callable[[TaskHandler], TaskHandler]:
    def decorator(fn: TaskHandler) -> TaskHandler:
        TASK_REGISTRY[name] = fn
        return fn

    return decorator


@register_task("generate_image")
def handle_generate_image(
    payload: dict[str, Any], comfy: ComfyClient, storage: WorkerStorage
) -> dict[str, Any]:
    workflow = build_flux_image_workflow(
        prompt=payload["prompt"],
        aspect_ratio=payload.get("aspect_ratio", "9:16"),
        seed=int(payload.get("seed", 42)),
        steps=int(payload.get("steps", 4)),
    )
    outputs = comfy.execute_workflow(workflow, timeout_seconds=360)
    if not outputs:
        raise RuntimeError("Flux workflow produced no output image")
    output_key = payload["output_key"]
    storage.upload_file(outputs[0], output_key, content_type="image/png")
    return {"output_key": output_key, "task": "generate_image"}


@register_task("generate_video")
def handle_generate_video(
    payload: dict[str, Any], comfy: ComfyClient, storage: WorkerStorage
) -> dict[str, Any]:
    ref_image_name: str | None = None
    ref_key = payload.get("reference_image_key")
    with tempfile.TemporaryDirectory() as tmpdir:
        if ref_key:
            local_ref = storage.download_file(ref_key, Path(tmpdir) / Path(ref_key).name)
            ref_image_name = comfy.upload_input_file(local_ref)

        workflow = build_ltx25_scene_workflow(
            prompt=payload["prompt"],
            duration_seconds=float(payload.get("duration_seconds", 5.0)),
            aspect_ratio=payload.get("aspect_ratio", "9:16"),
            fps=int(payload.get("fps", 24)),
            seed=int(payload.get("seed", 42)),
            steps=int(payload.get("steps", 8)),
            reference_image_name=ref_image_name,
        )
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
    comfy_client.ensure_started()
    worker_storage = storage or WorkerStorage()
    return TASK_REGISTRY[task](job_input, comfy_client, worker_storage)


def handler(job: dict[str, Any]) -> dict[str, Any]:
    return dispatch_job(job.get("input", {}))


if __name__ == "__main__":
    import runpod

    runpod.serverless.start({"handler": handler})
