"""Shared JSON prompt template and parser for Script LLM providers."""

from __future__ import annotations

import json
import re
from typing import Any

from app.pipeline.rulebook import SCRIPT_PLANNER_RULEBOOK
from app.providers.base import AssetSpec, ClipSpec, ScriptPlan, SfxCueSpec, VoiceProfile

SCRIPT_SYSTEM_PROMPT = f"""You are a short-form viral video director for social media.
Given a genre, character style, aspect ratio, and target duration range, return STRICT JSON ONLY (no markdown fences) with this exact schema:
{{
  "title": "Catchy short title (max 80 chars)",
  "style_guide": "Consistent visual style, camera look, lighting, color palette, and setting continuity",
  "audio_guide": "Synchronized close-up natural dialogue matching the provided locked voice track",
  "ambient_sound": "airplane_cabin | cafe | office | city_street | rain | room_tone | none",
  "captions": true,
  "voice_cast": {{
    "speaker_id": {{
      "voice_description": "Grounded adult vocal age, gender, register (e.g. warm alto / baritone), accent",
      "language": "English"
    }}
  }},
  "sfx_cues": [
    {{"clip_index": 0, "offset_seconds": 0.05, "kind": "airplane_chime | cabin_commotion | notification_ping | door_thud | tension_swell", "volume_db": -18.0}}
  ],
  "assets": [
    {{"asset_id": "char_1", "kind": "character", "prompt": "Detailed visual description for image generation"}}
  ],
  "clips": [
    {{
      "index": 0,
      "keyframe_prompt": "Optional unified opening film still description for a fresh camera setup (omit when use_previous_frame=true)",
      "script": "Detailed visual action, camera framing, living reactions of all visible characters, and eye-line direction for LTX-2.5",
      "speaker": "speaker_id (omit for silent reaction beat)",
      "dialogue": "Exact brisk conversational line spoken in this clip (omit for silent beat)",
      "voice_instruct": "Emotional tone and brisk conversational delivery",
      "lead_in_seconds": 0.15,
      "tail_seconds": 0.35,
      "duration_seconds": 5,
      "asset_ids": [],
      "use_previous_frame": false,
      "allow_camera_look": false
    }}
  ]
}}

{SCRIPT_PLANNER_RULEBOOK}

Additional Schema Rules:
- Every clip MUST have duration_seconds between 2.5 and 10 (NEVER exceed 10 seconds per clip).
- The sum of all clip duration_seconds MUST be between min_length_seconds and max_length_seconds.
- Set use_previous_frame=true when a clip continues the exact same camera setup from the previous clip.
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
        f"split into video clips of at most 10 seconds each. Follow every rule in the Production Rulebook."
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

    voice_cast: dict[str, VoiceProfile] = {}
    for vid, vdata in (data.get("voice_cast") or {}).items():
        if isinstance(vdata, dict):
            voice_cast[str(vid)] = VoiceProfile(
                voice_id=str(vid),
                voice_description=str(vdata.get("voice_description") or "").strip(),
                language=str(vdata.get("language") or "English"),
                ref_audio_key=vdata.get("ref_audio_key"),
                ref_text=vdata.get("ref_text"),
            )

    sfx_cues: list[SfxCueSpec] = []
    for cue in data.get("sfx_cues") or []:
        if isinstance(cue, dict) and cue.get("kind"):
            sfx_cues.append(
                SfxCueSpec(
                    clip_index=max(0, int(cue.get("clip_index", 0))),
                    offset_seconds=max(0.0, float(cue.get("offset_seconds", 0.0))),
                    kind=str(cue["kind"]),
                    volume_db=float(cue.get("volume_db", -18.0)),
                    duration_seconds=(
                        float(cue["duration_seconds"]) if cue.get("duration_seconds") is not None else None
                    ),
                )
            )

    clips: list[ClipSpec] = []
    raw_clips = data.get("clips") or []
    for idx, c in enumerate(raw_clips):
        dur = min(10.0, max(2.0, float(c.get("duration_seconds", 5.0))))
        dialogue = str(c["dialogue"]).strip() if c.get("dialogue") else None
        clips.append(
            ClipSpec(
                index=idx,
                script=str(c["script"]),
                duration_seconds=dur,
                asset_ids=[str(aid) for aid in c.get("asset_ids", [])],
                use_previous_frame=bool(c.get("use_previous_frame", idx > 0)),
                keyframe_prompt=str(c["keyframe_prompt"]).strip() if c.get("keyframe_prompt") else None,
                speaker=str(c["speaker"]).strip() if c.get("speaker") else None,
                dialogue=dialogue,
                voice_instruct=str(c["voice_instruct"]).strip() if c.get("voice_instruct") else None,
                lead_in_seconds=float(c.get("lead_in_seconds", 0.15)),
                tail_seconds=float(c.get("tail_seconds", 0.35)),
                allow_camera_look=bool(c.get("allow_camera_look", False)),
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
        voice_cast=voice_cast,
        ambient_sound=str(data.get("ambient_sound") or "room_tone").strip().lower(),
        sfx_cues=sfx_cues,
        captions=bool(data.get("captions", True)),
    )
