"""Groq API script generator provider (OpenAI-compatible endpoint)."""

from __future__ import annotations

import httpx

from app.config import Settings
from app.providers.base import ScriptPlan, ScriptProvider
from app.providers.script_prompt import (
    SCRIPT_SYSTEM_PROMPT,
    build_script_user_prompt,
    parse_script_plan,
)


class GroqScriptProvider(ScriptProvider):
    def __init__(self, settings: Settings) -> None:
        if not settings.groq_api_key:
            raise ValueError("GROQ_API_KEY is required when SCRIPT_PROVIDER=groq")
        self.api_key = settings.groq_api_key
        self.model = settings.groq_model

    async def generate_script(
        self,
        *,
        genre: str,
        character_type: str,
        min_length_seconds: int,
        max_length_seconds: int,
        aspect_ratio: str,
    ) -> ScriptPlan:
        user_prompt = build_script_user_prompt(
            genre=genre,
            character_type=character_type,
            min_length_seconds=min_length_seconds,
            max_length_seconds=max_length_seconds,
            aspect_ratio=aspect_ratio,
        )
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.model,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": SCRIPT_SYSTEM_PROMPT},
                        {"role": "user", "content": user_prompt},
                    ],
                },
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
        return parse_script_plan(content, min_length_seconds, max_length_seconds)
