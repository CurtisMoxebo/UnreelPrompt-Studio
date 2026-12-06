"""Video history CRUD and immediate R2 cleanup confirmation endpoint."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user
from app.db.models import User, VideoRecord
from app.db.session import get_db

router = APIRouter(prefix="/videos", tags=["videos"])


class VideoRecordResponse(BaseModel):
    id: str
    title: str
    video_type: str
    aspect_ratio: str
    length_seconds: float
    generation_time_seconds: float
    gpu_execution_seconds: float
    estimated_cost_usd: float
    user_ip: str
    phone_model: str
    r2_deleted: bool
    download_url: str | None = None
    created_at: datetime
    updated_at: datetime


class UpdateVideoTitleRequest(BaseModel):
    title: str = Field(min_length=1, max_length=255)


def _to_response(record: VideoRecord, storage) -> VideoRecordResponse:
    url = None
    if record.r2_object_key and not record.r2_deleted:
        url = storage.presigned_download_url(record.r2_object_key, expires_in=3600)
    return VideoRecordResponse(
        id=record.id,
        title=record.title,
        video_type=record.video_type,
        aspect_ratio=record.aspect_ratio,
        length_seconds=record.length_seconds,
        generation_time_seconds=record.generation_time_seconds,
        gpu_execution_seconds=record.gpu_execution_seconds,
        estimated_cost_usd=record.estimated_cost_usd,
        user_ip=record.user_ip,
        phone_model=record.phone_model,
        r2_deleted=record.r2_deleted,
        download_url=url,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


@router.get("", response_model=list[VideoRecordResponse])
def list_videos(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[VideoRecordResponse]:
    rows = db.scalars(
        select(VideoRecord)
        .where(VideoRecord.user_id == current_user.id)
        .order_by(desc(VideoRecord.created_at))
    ).all()
    storage = request.app.state.storage
    return [_to_response(r, storage) for r in rows]


@router.patch("/{video_id}", response_model=VideoRecordResponse)
def update_video_title(
    video_id: str,
    payload: UpdateVideoTitleRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VideoRecordResponse:
    record = db.get(VideoRecord, video_id)
    if record is None or record.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")
    record.title = payload.title.strip()
    db.commit()
    db.refresh(record)
    return _to_response(record, request.app.state.storage)


@router.post("/{video_id}/confirm-saved", response_model=VideoRecordResponse)
def confirm_video_saved(
    video_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VideoRecordResponse:
    """Called by the mobile app once the video is saved locally — deletes it from R2 immediately."""
    record = db.get(VideoRecord, video_id)
    if record is None or record.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")
    if record.r2_object_key and not record.r2_deleted:
        request.app.state.storage.delete_object(record.r2_object_key)
        record.r2_object_key = None
        record.r2_deleted = True
        db.commit()
        db.refresh(record)
    return _to_response(record, request.app.state.storage)


@router.delete("/{video_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_video(
    video_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    record = db.get(VideoRecord, video_id)
    if record is None or record.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found")
    if record.r2_object_key and not record.r2_deleted:
        request.app.state.storage.delete_object(record.r2_object_key)
    db.delete(record)
    db.commit()
