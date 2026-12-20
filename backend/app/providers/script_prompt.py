"""Shared JSON prompt template and parser for Script LLM providers."""

from __future__ import annotations

import json
import re
from typing import Any

from app.providers.base import AssetSpec, ClipSpec, ScriptPlan

SCRIPT_SYSTEM_PROMPT = """You are a short-form viral video director for social media.
Given a genre, character style, aspect ratio, and target duration range, return STRICT JSON ONLY (no markdown fences) with this exact schema:
{
  "title": "Catchy short title (max 80 chars)",
  "style_guide": "Consistent visual style, lighting, color palette, camera look, and exact voice timbre/accent for every speaking character",
  "assets": [
    {"asset_id": "char_1", "kind": "character", "prompt": "Detailed visual description for image generation"},
    {"asset_id": "loc_1", "kind": "location", "prompt": "Detailed visual description of the setting"}
  ],
  "clips": [
    {
      "index": 0,
      "script": "Detailed visual action, camera movement, dialogue, and sound/ambient audio cues for LTX-2.5",
      "duration_seconds": 5,
      "asset_ids": ["char_1", "loc_1"],
      "use_previous_frame": false
    }
  ]
}
Rules:
- Every clip MUST have duration_seconds between 3 and 10 (NEVER exceed 10 seconds per clip).
- The sum of all clip duration_seconds MUST be between min_length_seconds and max_length_seconds.
- Include synchronized dialogue/sound cues inside each clip's script so LTX-2.5 generates realistic audio.
- Set use_previous_frame=true when a clip directly continues the previous clip.
"""


def build_script_user_prompt(
    *,
    genre: str,
    character_type: str,
    min_length_seconds: int,
    max_length_seconds: int,
    aspect_ratio: str,
) -> str:
    style_desc = (
        "stylized 3D/2D animated characters"
        if character_type == "animated"
        else "photorealistic real human beings"
    )
    return (
        f"Create a {genre} video featuring {style_desc}. "
        f"Aspect ratio: {aspect_ratio}. "
        f"Total duration MUST be between {min_length_seconds} and {max_length_seconds} seconds, "
        f"split into video clips of at most 10 seconds each."
    )


def parse_script_plan(raw_text: str, min_length: int, max_length: int) -> ScriptPlan:
    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    data: dict[str, Any] = json.loads(cleaned)

    assets = [
        AssetSpec(
            asset_id=str(a["asset_id"]),
            kind=str(a.get("kind", "character")),
            prompt=str(a["prompt"]),
        )
        for a in data.get("assets", [])
    ]
    clips: list[ClipSpec] = []
    raw_clips = data.get("clips") or []
    for idx, c in enumerate(raw_clips):
        dur = min(10.0, max(2.0, float(c.get("duration_seconds", 5.0))))
        clips.append(
            ClipSpec(
                index=idx,
                script=str(c["script"]),
                duration_seconds=dur,
                asset_ids=[str(aid) for aid in c.get("asset_ids", [])],
                use_previous_frame=bool(c.get("use_previous_frame", idx > 0)),
            )
        )
    if not clips:
        raise ValueError("LLM returned no clips")
    return ScriptPlan(
        title=str(data.get("title") or "Untitled AI Video")[:255],
        assets=assets,
        clips=clips,
        style_guide=str(data.get("style_guide") or "").strip()[:3000],
        audio_guide=str(data.get("audio_guide") or "").strip()[:3000],
    )
