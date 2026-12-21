"""Deterministic mock providers for local development and regression tests."""

from __future__ import annotations

import asyncio
import math

from app.providers.base import (
    AssetSpec,
    AudioResult,
    ClipSpec,
    ImageProvider,
    ScriptPlan,
    ScriptProvider,
    TTSProvider,
    VideoProvider,
)
from app.storage.r2 import StorageProvider

# Minimal valid 1x1 PNG bytes
TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00"
    b"\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
)

# Minimal placeholder MP4 header bytes for unit tests when ffmpeg is unavailable
TINY_MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"

# Minimal valid 44-byte silent PCM WAV header for TTS unit tests
TINY_WAV = (
    b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00"
    b"\xc0]\x00\x00\x80\xbb\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00"
)


class MockScriptProvider(ScriptProvider):
    def __init__(self, delay_seconds: float = 0.0) -> None:
        self.delay_seconds = delay_seconds

    async def generate_script(
        self,
        *,
        genre: str,
        character_type: str,
        min_length_seconds: int,
        max_length_seconds: int,
        aspect_ratio: str,
    ) -> ScriptPlan:
        if self.delay_seconds > 0:
            await asyncio.sleep(self.delay_seconds)
        target = (min_length_seconds + max_length_seconds) / 2.0
        num_clips = max(1, math.ceil(target / 10.0))
        per_clip = round(min(10.0, target / num_clips), 1)
        assets = [
            AssetSpec(
                asset_id="char_main",
                kind="character",
                prompt=f"Lead {character_type} character for a {genre} short video",
            ),
            AssetSpec(
                asset_id="loc_main",
                kind="location",
                prompt=f"Cinematic {genre} setting framed in {aspect_ratio}",
            ),
        ]
        clips = [
            ClipSpec(
                index=i,
                script=f"Clip {i + 1}: {genre} moment with {character_type} lead and ambient sound.",
                duration_seconds=per_clip,
                asset_ids=["char_main", "loc_main"],
                use_previous_frame=i > 0,
            )
            for i in range(num_clips)
        ]
        return ScriptPlan(
            title=f"{genre.title()} {character_type.replace('_', ' ').title()} Short",
            assets=assets,
            clips=clips,
        )


class MockImageProvider(ImageProvider):
    def __init__(self, storage: StorageProvider, delay_seconds: float = 0.0) -> None:
        self.storage = storage
        self.delay_seconds = delay_seconds

    async def generate_image(
        self,
        *,
        prompt: str,
        aspect_ratio: str,
        output_key: str,
        seed: int = 42,
    ) -> str:
        if self.delay_seconds > 0:
            await asyncio.sleep(self.delay_seconds)
        self.storage.upload_bytes(TINY_PNG, output_key, content_type="image/png")
        self.last_execution_seconds = 1.5
        return output_key

    async def compose_keyframe(
        self,
        *,
        prompt: str,
        reference_image_keys: list[str],
        aspect_ratio: str,
        output_key: str,
        seed: int = 42,
    ) -> str:
        if self.delay_seconds > 0:
            await asyncio.sleep(self.delay_seconds)
        self.storage.upload_bytes(TINY_PNG, output_key, content_type="image/png")
        self.last_execution_seconds = 1.5
        return output_key


class MockTTSProvider(TTSProvider):
    def __init__(self, storage: StorageProvider, delay_seconds: float = 0.0) -> None:
        self.storage = storage
        self.delay_seconds = delay_seconds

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
        if self.delay_seconds > 0:
            await asyncio.sleep(self.delay_seconds)
        self.storage.upload_bytes(TINY_WAV, output_key, content_type="audio/wav")
        self.last_execution_seconds = 0.8
        est_dur = round(min(8.5, max(1.5, len(text.split()) * 0.35)), 2)
        return AudioResult(object_key=output_key, duration_seconds=est_dur)


class MockVideoProvider(VideoProvider):
    def __init__(self, storage: StorageProvider, delay_seconds: float = 0.0) -> None:
        self.storage = storage
        self.delay_seconds = delay_seconds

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
        audio_key: str | None = None,
        negative_prompt: str | None = None,
        seed: int = 42,
    ) -> str:
        if self.delay_seconds > 0:
            await asyncio.sleep(self.delay_seconds)
        self.storage.upload_bytes(TINY_MP4, output_key, content_type="video/mp4")
        self.last_execution_seconds = 5.0
        return output_key
