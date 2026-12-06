"""Google Gemini API script generator provider."""

from __future__ import annotations

import asyncio

from app.config import Settings
from app.providers.base import ScriptPlan, ScriptProvider
from app.providers.script_prompt import (
    SCRIPT_SYSTEM_PROMPT,
    build_script_user_prompt,
    parse_script_plan,
)


class GeminiScriptProvider(ScriptProvider):
    def __init__(self, settings: Settings) -> None:
        if not settings.gemini_api_key:
            raise ValueError("GEMINI_API_KEY is required when SCRIPT_PROVIDER=gemini")
        self.api_key = settings.gemini_api_key
        self.model = settings.gemini_model

    async def generate_script(
        self,
        *,
        genre: str,
        character_type: str,
        min_length_seconds: int,
        max_length_seconds: int,
        aspect_ratio: str,
    ) -> ScriptPlan:
        from google import genai
        from google.genai import types

        user_prompt = build_script_user_prompt(
            genre=genre,
            character_type=character_type,
            min_length_seconds=min_length_seconds,
            max_length_seconds=max_length_seconds,
            aspect_ratio=aspect_ratio,
        )

        def _call() -> str:
            client = genai.Client(api_key=self.api_key)
            resp = client.models.generate_content(
                model=self.model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=SCRIPT_SYSTEM_PROMPT,
                    response_mime_type="application/json",
                ),
            )
            return resp.text or ""

        raw = await asyncio.to_thread(_call)
        return parse_script_plan(raw, min_length_seconds, max_length_seconds)
