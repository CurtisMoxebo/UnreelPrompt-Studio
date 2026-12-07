"""FastAPI application factory for UnreelPrompt Studio."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    force=True,
)

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.api.catalog import router as catalog_router
from app.api.generation import router as generation_router
from app.api.history import router as history_router
from app.auth.router import router as auth_router
from app.config import Settings, get_settings
from app.db.session import get_session_factory, init_db
from app.notifications.push import PushNotificationService
from app.pipeline.ffmpeg_stitcher import FFmpegStitcher
from app.pipeline.orchestrator import VideoPipelineOrchestrator
from app.pipeline.queue_manager import SingleUserQueueManager
from app.providers.registry import ProviderBundle, build_providers
from app.storage.r2 import LocalStorageProvider, StorageProvider, create_storage_provider


def create_app(
    *,
    settings: Settings | None = None,
    storage: StorageProvider | None = None,
    providers: ProviderBundle | None = None,
) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db(cfg.database_url)
        storage_impl = storage or create_storage_provider(cfg)
        providers_impl = providers or build_providers(cfg, storage_impl)
        orchestrator = VideoPipelineOrchestrator(
            providers=providers_impl,
            storage=storage_impl,
            session_factory=get_session_factory,
            stitcher=FFmpegStitcher(ffmpeg_bin=cfg.ffmpeg_bin),
            gpu_cost_per_second=cfg.runpod_gpu_cost_per_second,
        )
        push_service = PushNotificationService(session_factory=get_session_factory)
        queue_manager = SingleUserQueueManager(
            runner=orchestrator.run_job,
            on_job_finished=push_service.notify_job_finished,
        )
        app.state.storage = storage_impl
        app.state.providers = providers_impl
        app.state.push_service = push_service
        app.state.queue_manager = queue_manager
        queue_manager.start()
        try:
            yield
        finally:
            await queue_manager.stop()

    app = FastAPI(title="UnreelPrompt Studio API", version="0.1.0", lifespan=lifespan)
    app.state.settings = cfg

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth_router)
    app.include_router(catalog_router)
    app.include_router(generation_router)
    app.include_router(history_router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/media/{object_key:path}")
    def serve_local_media(object_key: str) -> FileResponse:
        storage_impl = getattr(app.state, "storage", None)
        if not isinstance(storage_impl, LocalStorageProvider):
            raise HTTPException(status_code=404, detail="Media endpoint disabled")
        path = (Path(storage_impl.root) / object_key).resolve()
        if not str(path).startswith(str(storage_impl.root.resolve())) or not path.exists():
            raise HTTPException(status_code=404, detail="Media not found")
        return FileResponse(path)

    return app


app = create_app()
