"""Expo Push Notification delivery for completed and failed video generation jobs."""

from __future__ import annotations

import logging
from typing import Callable

import httpx
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import User
from app.pipeline.queue_manager import GenerationJob

logger = logging.getLogger("unreel.notifications")

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"


def is_valid_expo_push_token(token: str | None) -> bool:
    if not token:
        return False
    t = token.strip()
    return (t.startswith("ExponentPushToken[") or t.startswith("ExpoPushToken[")) and t.endswith("]")


def build_job_notification_payload(token: str, job: GenerationJob) -> dict[str, object]:
    title_label = job.title or "Your AI video"
    if job.status == "completed":
        title = "Video Ready!"
        body = f'"{title_label}" finished generating and is ready to view.'
    else:
        reason = (job.error or "An unexpected error occurred.").strip()
        if len(reason) > 140:
            reason = reason[:137] + "..."
        title = "Video Generation Failed"
        body = f'"{title_label}" failed: {reason}'

    return {
        "to": token,
        "sound": "default",
        "title": title,
        "body": body,
        "channelId": "generation-updates",
        "data": {
            "jobId": job.job_id,
            "videoId": job.video_id,
            "status": job.status,
            "title": job.title,
        },
    }


class PushNotificationService:
    def __init__(
        self,
        *,
        session_factory: Callable[[], sessionmaker[Session]],
        push_url: str = EXPO_PUSH_URL,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._get_session_factory = session_factory
        self._push_url = push_url
        self._timeout_seconds = timeout_seconds

    async def notify_job_finished(self, job: GenerationJob) -> bool:
        try:
            with self._get_session_factory()() as db:
                user = db.get(User, job.user_id)
                token = user.expo_push_token if user else None
        except Exception as exc:
            logger.warning("[job=%s] Could not load user push token: %s", job.job_id[:8], exc)
            return False

        if not is_valid_expo_push_token(token):
            logger.debug("[job=%s] No valid Expo push token registered for user %s", job.job_id[:8], job.user_id[:8])
            return False

        assert token is not None
        payload = build_job_notification_payload(token, job)
        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                resp = await client.post(
                    self._push_url,
                    json=payload,
                    headers={"Accept": "application/json", "Content-Type": "application/json"},
                )
            if resp.status_code >= 400:
                logger.warning(
                    "[job=%s] Expo push failed (%s): %s",
                    job.job_id[:8],
                    resp.status_code,
                    resp.text[:200],
                )
                return False
            logger.info("[job=%s] Sent Expo push notification (%s)", job.job_id[:8], job.status)
            return True
        except Exception as exc:
            logger.warning("[job=%s] Failed to deliver Expo push notification: %s", job.job_id[:8], exc)
            return False
