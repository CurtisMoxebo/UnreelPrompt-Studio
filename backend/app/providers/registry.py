"""Pluggable provider registry — add new AI providers by registering a factory."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from app.config import Settings
from app.providers.base import ImageProvider, ScriptProvider, TTSProvider, VideoProvider
from app.providers.mock_providers import (
    MockImageProvider,
    MockScriptProvider,
    MockTTSProvider,
    MockVideoProvider,
)
from app.providers.runpod_client import (
    RunPodImageProvider,
    RunPodTTSProvider,
    RunPodVideoProvider,
)
from app.providers.script_gemini import GeminiScriptProvider
from app.storage.r2 import StorageProvider

ScriptFactory = Callable[[Settings], ScriptProvider]
ImageFactory = Callable[[Settings, StorageProvider], ImageProvider]
VideoFactory = Callable[[Settings, StorageProvider], VideoProvider]
TTSFactory = Callable[[Settings, StorageProvider], TTSProvider]

SCRIPT_PROVIDERS: dict[str, ScriptFactory] = {
    "gemini": lambda s: GeminiScriptProvider(s),
    "mock": lambda s: MockScriptProvider(),
}

IMAGE_PROVIDERS: dict[str, ImageFactory] = {
    "runpod": lambda s, _st: RunPodImageProvider(s),
    "mock": lambda _s, st: MockImageProvider(st),
}

VIDEO_PROVIDERS: dict[str, VideoFactory] = {
    "runpod": lambda s, _st: RunPodVideoProvider(s),
    "mock": lambda _s, st: MockVideoProvider(st),
}

TTS_PROVIDERS: dict[str, TTSFactory] = {
    "runpod": lambda s, _st: RunPodTTSProvider(s),
    "mock": lambda _s, st: MockTTSProvider(st),
}


def register_script_provider(name: str, factory: ScriptFactory) -> None:
    SCRIPT_PROVIDERS[name] = factory


def register_image_provider(name: str, factory: ImageFactory) -> None:
    IMAGE_PROVIDERS[name] = factory


def register_video_provider(name: str, factory: VideoFactory) -> None:
    VIDEO_PROVIDERS[name] = factory


def register_tts_provider(name: str, factory: TTSFactory) -> None:
    TTS_PROVIDERS[name] = factory


@dataclass
class ProviderBundle:
    script: ScriptProvider
    image: ImageProvider
    video: VideoProvider
    tts: TTSProvider | None = None


def build_providers(settings: Settings, storage: StorageProvider) -> ProviderBundle:
    if settings.script_provider not in SCRIPT_PROVIDERS:
        raise ValueError(f"Unknown SCRIPT_PROVIDER: {settings.script_provider!r}")
    if settings.image_provider not in IMAGE_PROVIDERS:
        raise ValueError(f"Unknown IMAGE_PROVIDER: {settings.image_provider!r}")
    if settings.video_provider not in VIDEO_PROVIDERS:
        raise ValueError(f"Unknown VIDEO_PROVIDER: {settings.video_provider!r}")
    if settings.tts_provider not in TTS_PROVIDERS:
        raise ValueError(f"Unknown TTS_PROVIDER: {settings.tts_provider!r}")
    return ProviderBundle(
        script=SCRIPT_PROVIDERS[settings.script_provider](settings),
        image=IMAGE_PROVIDERS[settings.image_provider](settings, storage),
        video=VIDEO_PROVIDERS[settings.video_provider](settings, storage),
        tts=TTS_PROVIDERS[settings.tts_provider](settings, storage),
    )
