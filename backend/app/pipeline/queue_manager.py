"""Single-active-user FIFO queue manager with live position & pipeline progress tracking."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

logger = logging.getLogger("unreel.queue")


@dataclass
class PipelineStep:
    id: str
    label: str
    status: str = "pending"  # pending | in_progress | done | failed


@dataclass
class GenerationJob:
    job_id: str
    user_id: str
    video_type: str
    payload: dict[str, Any]
    user_ip: str
    phone_model: str
    status: str = "queued"  # queued | running | completed | failed
    stage: str = "Waiting in queue"
    progress_percent: int = 0
    error: str | None = None
    video_id: str | None = None
    title: str | None = None
    download_url: str | None = None
    gpu_execution_seconds: float = 0.0
    estimated_cost_usd: float = 0.0
    logs: list[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    started_at: datetime | None = None
    completed_at: datetime | None = None
    steps: list[PipelineStep] = field(
        default_factory=lambda: [
            PipelineStep(id="queue", label="Queue", status="in_progress"),
            PipelineStep(id="script", label="Script & Plan"),
            PipelineStep(id="assets", label="Reference Images"),
            PipelineStep(id="clips", label="Clip Generation"),
            PipelineStep(id="stitch", label="Joining Video"),
            PipelineStep(id="save", label="Ready to Save"),
        ]
    )

    def add_log(self, message: str) -> None:
        ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
        entry = f"[{ts}] {message}"
        self.logs.append(entry)
        logger.info("[job=%s] %s", self.job_id[:8], message)

    def set_step(self, step_id: str, status: str) -> None:
        for step in self.steps:
            if step.id == step_id:
                step.status = status
                return

    def to_dict(self, queue_position: int) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "user_id": self.user_id,
            "video_type": self.video_type,
            "status": self.status,
            "queue_position": queue_position,
            "stage": self.stage,
            "progress_percent": self.progress_percent,
            "error": self.error,
            "video_id": self.video_id,
            "title": self.title,
            "download_url": self.download_url,
            "gpu_execution_seconds": self.gpu_execution_seconds,
            "estimated_cost_usd": self.estimated_cost_usd,
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "logs": list(self.logs),
            "steps": [{"id": s.id, "label": s.label, "status": s.status} for s in self.steps],
        }


JobRunner = Callable[[GenerationJob], Awaitable[None]]
JobFinishedHook = Callable[[GenerationJob], Awaitable[Any]]


class SingleUserQueueManager:
    """Guarantees only ONE generation job runs at a time across all users, FIFO."""

    def __init__(
        self,
        runner: JobRunner,
        on_job_finished: JobFinishedHook | None = None,
    ) -> None:
        self._runner = runner
        self._on_job_finished = on_job_finished
        self._jobs: dict[str, GenerationJob] = {}
        self._waiting: deque[str] = deque()
        self._active_job_id: str | None = None
        self._notify = asyncio.Event()
        self._worker_task: asyncio.Task[None] | None = None
        self._stopped = False

    def start(self) -> None:
        if self._worker_task is None or self._worker_task.done():
            self._stopped = False
            self._worker_task = asyncio.create_task(self._worker_loop())

    async def stop(self) -> None:
        self._stopped = True
        self._notify.set()
        if self._worker_task is not None:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
            self._worker_task = None

    def enqueue(
        self,
        *,
        user_id: str,
        payload: dict[str, Any],
        user_ip: str,
        phone_model: str,
        video_type: str = "video",
    ) -> GenerationJob:
        # Prevent the same user from holding multiple queued/active slots simultaneously
        for existing in self._jobs.values():
            if existing.user_id == user_id and existing.status in ("queued", "running"):
                raise ValueError("You already have an active or queued generation job")

        job = GenerationJob(
            job_id=str(uuid.uuid4()),
            user_id=user_id,
            video_type=video_type,
            payload=payload,
            user_ip=user_ip,
            phone_model=phone_model,
        )
        self._jobs[job.job_id] = job
        self._waiting.append(job.job_id)
        pos = self.get_queue_position(job.job_id)
        if pos > 0:
            job.stage = f"Waiting in queue (position #{pos})"
        job.add_log(
            f"Enqueued {video_type} job (user={user_id[:8]}, ip={user_ip}, device={phone_model}, queue_pos={pos})"
        )
        self._notify.set()
        self.start()
        return job

    def get_queue_position(self, job_id: str) -> int:
        if self._active_job_id == job_id:
            return 0
        try:
            idx = list(self._waiting).index(job_id)
            return idx + 1
        except ValueError:
            return 0

    def get_job(self, job_id: str) -> GenerationJob | None:
        return self._jobs.get(job_id)

    def get_job_snapshot(self, job_id: str) -> dict[str, Any] | None:
        job = self._jobs.get(job_id)
        if job is None:
            return None
        pos = self.get_queue_position(job_id)
        if job.status == "queued" and pos > 0:
            job.stage = f"Waiting in queue (position #{pos})"
        return job.to_dict(queue_position=pos)

    def get_active_job_for_user(self, user_id: str) -> dict[str, Any] | None:
        for job in self._jobs.values():
            if job.user_id == user_id and job.status in ("queued", "running"):
                return self.get_job_snapshot(job.job_id)
        return None

    def queue_length(self) -> int:
        return len(self._waiting) + (1 if self._active_job_id else 0)

    async def _worker_loop(self) -> None:
        while not self._stopped:
            if not self._waiting:
                self._notify.clear()
                await self._notify.wait()
                continue

            job_id = self._waiting.popleft()
            job = self._jobs[job_id]
            self._active_job_id = job_id
            started = time.monotonic()
            job.started_at = datetime.now(timezone.utc)
            job.status = "running"
            job.set_step("queue", "done")
            job.stage = "Starting generation pipeline"
            job.progress_percent = 5
            job.add_log("Dequeued — starting generation pipeline")
            try:
                await self._runner(job)
                job.status = "completed"
                job.completed_at = datetime.now(timezone.utc)
                job.progress_percent = 100
                job.set_step("save", "done")
                job.stage = "Video ready!"
                job.add_log(
                    f"Job COMPLETED in {time.monotonic() - started:.2f}s (video_id={job.video_id})"
                )
            except Exception as exc:
                job.status = "failed"
                job.completed_at = datetime.now(timezone.utc)
                job.error = str(exc)
                job.stage = f"Failed: {exc}"
                for step in job.steps:
                    if step.status == "in_progress":
                        step.status = "failed"
                job.add_log(f"Job FAILED after {time.monotonic() - started:.2f}s: {exc}")
                logger.exception("[job=%s] Unhandled error in generation pipeline", job_id[:8])
            finally:
                self._active_job_id = None
                if self._on_job_finished is not None:
                    try:
                        await self._on_job_finished(job)
                    except Exception as hook_exc:
                        logger.warning("[job=%s] on_job_finished hook error: %s", job_id[:8], hook_exc)
