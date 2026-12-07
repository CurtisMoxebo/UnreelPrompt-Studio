"""Video generation, resource upload, and queue status endpoints."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from pydantic import ValidationError

from app.auth.deps import get_current_user
from app.db.models import User
from app.strategies.registry import get_strategy

router = APIRouter(prefix="/generate", tags=["generation"])

ALLOWED_UPLOAD_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".webp",
    ".mp4", ".mov",
    ".mp3", ".wav", ".m4a", ".aac", ".ogg",
}
MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB


def _extract_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "unknown")[:64]


@router.post("/uploads", status_code=status.HTTP_201_CREATED)
async def upload_resource(
    request: Request,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    ext = Path(file.filename or "file.bin").suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type {ext!r}. Allowed: {sorted(ALLOWED_UPLOAD_EXTENSIONS)}",
        )
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File exceeds 50 MB limit",
        )
    object_key = f"tmp/uploads/{current_user.id}/{uuid.uuid4()}{ext}"
    content_type = file.content_type or "application/octet-stream"
    storage = request.app.state.storage
    storage.upload_bytes(data, object_key, content_type=content_type)
    return {"object_key": object_key, "filename": file.filename or f"upload{ext}"}


@router.post("/{video_type}", status_code=status.HTTP_202_ACCEPTED)
async def start_generation(
    video_type: str,
    body: dict[str, Any],
    request: Request,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        strategy = get_strategy(video_type)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if not strategy.enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Generation type {video_type!r} is not enabled yet",
        )

    try:
        validated = strategy.validate_payload(body)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=exc.errors(include_context=False),
        ) from exc

    phone_model = str(
        getattr(validated, "phone_model", None)
        or request.headers.get("x-phone-model")
        or "Unknown Device"
    )[:128]
    user_ip = _extract_client_ip(request)

    queue = request.app.state.queue_manager
    try:
        job = queue.enqueue(
            user_id=current_user.id,
            video_type=video_type,
            payload=validated.model_dump(),
            user_ip=user_ip,
            phone_model=phone_model,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    snapshot = queue.get_job_snapshot(job.job_id)
    assert snapshot is not None
    return snapshot


@router.get("/jobs/active")
async def get_active_job(
    request: Request,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    queue = request.app.state.queue_manager
    return {"job": queue.get_active_job_for_user(current_user.id)}


@router.get("/jobs/{job_id}")
async def get_job_status(
    job_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    queue = request.app.state.queue_manager
    job = queue.get_job(job_id)
    if job is None or job.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    snapshot = queue.get_job_snapshot(job_id)
    assert snapshot is not None
    return snapshot


@router.post("/jobs/{job_id}/retry", status_code=status.HTTP_202_ACCEPTED)
async def retry_job(
    job_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    queue = request.app.state.queue_manager
    old_job = queue.get_job(job_id)
    if old_job is None or old_job.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if old_job.status != "failed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only failed jobs can be retried",
        )
    try:
        new_job = queue.enqueue(
            user_id=current_user.id,
            video_type=old_job.video_type,
            payload=dict(old_job.payload),
            user_ip=_extract_client_ip(request),
            phone_model=old_job.phone_model,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    snapshot = queue.get_job_snapshot(new_job.job_id)
    assert snapshot is not None
    return snapshot


@router.get("/queue")
async def get_queue_info(
    request: Request,
    current_user: User = Depends(get_current_user),
) -> dict[str, int]:
    return {"total_in_queue": request.app.state.queue_manager.queue_length()}
