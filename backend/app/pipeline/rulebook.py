"""Programmatic Production Rulebook injected into every AI model in UnreelPrompt Studio.

Each model in the pipeline receives compact, model-specific guardrails derived from
docs/PRODUCTION_RULEBOOK.md so every generated video automatically avoids:
  - Impossible room/seating geometry or divider walls (FLUX.1-Krea / FLUX.1-Kontext)
  - Camera-staring crowds or abrupt fourth-wall eye-line snaps during dialogue (LTX-2.5)
  - Frozen "mannequin" listening characters & blurry/deformed hand gestures (LTX-2.5)
  - Shrill/cartoonish female voices & sluggish theatrical TTS pauses (Qwen3-TTS)
  - Unnatural dead-air seams or incoherent multi-clip plans (Gemini Script Planner)
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.strategies.base import ExecutionPlan

# ---------------------------------------------------------------------------
# 1. Script / Planning LLM Rulebook (sent to Gemini / Director LLM)
# ---------------------------------------------------------------------------
SCRIPT_PLANNER_RULEBOOK = """MANDATORY PRODUCTION RULEBOOK (apply to EVERY video):
1. CAMERA & PHYSICAL GEOMETRY:
   - Never use ambiguous spatial wording like "across the aisle" for side-by-side seats. For side-by-side seated characters (airplane, car, couch, theater), frame the camera straight in front looking squarely back at both people on the same horizontal plane, explicitly naming what is on the far left edge vs far right edge.
   - Show the visual stakes directly in frame (if someone needs help or an event triggers the scene, visually show them).
   - When a character addresses a crowd or other people in a room/aisle, position them facing THOSE people (3/4 back or side angle), NEVER staring straight into the camera lens.
2. EYE-LINE & FOURTH-WALL DISCIPLINE:
   - During any spoken dialogue clip, keep eye-lines strictly locked between characters or onto in-scene objects—NEVER have speaking characters stare into the camera unless it is a direct-to-camera monologue/vlog.
   - NEVER combine dialogue and "turns to stare into the camera" in the same clip. If you want a deadpan camera-look reaction beat, isolate it into its own 2.5-3.5s silent clip (use_previous_frame=true, no dialogue, allow_camera_look=true).
3. CONTINUOUS LIVING ACTING & HAND SAFETY:
   - Every visible non-speaking character MUST have continuous subtle life (blinking, breathing, eyebrow tension, slight head shake or side-glance, lips closed)—NEVER frozen or motionless.
   - Keep hands relaxed below chest level (resting on armrests, laps, seatbacks, or out of frame). Avoid fast face-level hand gestures that smear in video diffusion.
4. VOICE CASTING & BRISK PACING:
   - Anchor every voice_description in a grounded adult vocal register (for female urgent/alarmed voices, specify warm mature mezzo-soprano/alto, never shrill or childlike).
   - Write crisp, conversational dialogue with brisk pacing—avoid long theatrical pauses. Keep total short-form comedy runtime tight (18-26s) with short lead_in (0.12-0.18s) and tail (0.25-0.40s) unless holding a silent beat.
5. AUDIO SOUNDSCAPE & CAPTIONS:
   - Always choose a fitting ambient_sound preset ("airplane_cabin", "cafe", "office", "city_street", "rain", "room_tone") and optional sfx_cues so clips never drop into digital dead silence. Never prompt fake sitcom laugh tracks.
"""

# ---------------------------------------------------------------------------
# 2. Image Generation Guardrails (FLUX.1-Krea-dev & FLUX.1-Kontext-dev)
# ---------------------------------------------------------------------------
IMAGE_POSITIVE_GUARDRAIL = (
    "Candid 35mm live-action film still with physically coherent room geometry and unified natural lighting, "
    "authentic human skin texture and fine hair strands, natural relaxed hand posture below chest level, "
    "zero CGI or waxy sheen, zero split-screen or artificial divider walls."
)

IMAGE_KONTEXT_GUARDRAIL = (
    "Single seamless candid 35mm live-action film still merging all subjects naturally into one unified space "
    "with matched lighting, coherent seating and background geometry, relaxed natural hands, zero collage seams or divider walls."
)

IMAGE_EYELINE_GUARDRAIL = (
    "Candid unposed moment with natural in-scene eye-lines; subjects are NOT posing or staring into the camera lens."
)


def apply_image_rules(
    prompt: str,
    *,
    is_kontext: bool = False,
    allow_camera_look: bool = False,
) -> str:
    """Append concise, deduplicated photorealism and geometry guardrails for Flux models."""
    base = prompt.strip()
    lower = base.lower()
    additions: list[str] = []

    if is_kontext:
        if "unified space" not in lower and "zero collage seams" not in lower:
            additions.append(IMAGE_KONTEXT_GUARDRAIL)
    else:
        if "physically coherent room geometry" not in lower:
            additions.append(IMAGE_POSITIVE_GUARDRAIL)

    if not allow_camera_look and "into the camera" not in lower and "at the camera" not in lower:
        additions.append(IMAGE_EYELINE_GUARDRAIL)

    if not additions:
        return base
    return f"{base}\n\n" + " ".join(additions)


# ---------------------------------------------------------------------------
# 3. TTS Voice Grounding & Pacing Guardrails (Qwen3-TTS VoiceDesign)
# ---------------------------------------------------------------------------
_FEMALE_RE = re.compile(r"\b(female|woman|lady|attendant|mother|mom|girlfriend|wife|sister|she|her)\b", re.I)
_HIGH_ENERGY_RE = re.compile(r"\b(urgent|alarmed|panick\w*|scream\w*|shout\w*|yell\w*|loud|calling)\b", re.I)
_PITCH_ANCHOR_RE = re.compile(r"\b(alto|mezzo|contralto|baritone|tenor|bass|low[- ]pitch|warm medium)\b", re.I)
_SLOW_INTENT_RE = re.compile(r"\b(slow|whisper|sleepy|solemn|meditative|cinematic trailer|narrator)\b", re.I)
_PACE_ANCHOR_RE = re.compile(r"\b(brisk|fast|snappy|quick|conversational pace|natural pace)\b", re.I)


def apply_tts_rules(voice_description: str, voice_instruct: str) -> str:
    """Build a grounded Qwen3-TTS VoiceDesign instruction preventing shrill voices and sluggish pacing."""
    parts = [p.strip().rstrip(".") for p in (voice_description, voice_instruct) if p and p.strip()]
    combined = ". ".join(parts)
    lower = combined.lower()

    additions: list[str] = []
    # Prevent VoiceDesign from pitching urgent female voices into a shrill cartoon/child register
    if _FEMALE_RE.search(lower) and _HIGH_ENERGY_RE.search(lower) and not _PITCH_ANCHOR_RE.search(lower):
        additions.append(
            "Grounded mature adult female mezzo-soprano voice with realistic chest resonance, never shrill, squeaky, or childlike"
        )
    elif not combined:
        additions.append("Clear, grounded natural adult human voice")

    # Prevent slow audiobook/trailer pacing unless explicitly requested
    if not _SLOW_INTENT_RE.search(lower) and not _PACE_ANCHOR_RE.search(lower):
        additions.append("Natural brisk conversational pace with realistic everyday speech rhythm and no long theatrical pauses")

    if not additions:
        return combined
    prefix = f"{combined}. " if combined else ""
    return prefix + ". ".join(additions) + "."


# ---------------------------------------------------------------------------
# 4. Video Motion, Acting & Eye-Line Guardrails (LTX-2.5)
# ---------------------------------------------------------------------------
VIDEO_LIVING_ACTING_RULE = (
    "Every visible person in frame remains continuously alive throughout the clip with natural blinking, "
    "steady breathing, and subtle head or facial micro-reactions—never frozen or rigid."
)

VIDEO_HAND_STABILITY_RULE = (
    "Hands stay calm and natural below chest level with no abrupt face-level hand waving; "
    "smooth realistic 24fps motion with stable background people and zero flickering or morphing."
)

VIDEO_EYELINE_LOCK_RULE = (
    "All subjects keep authentic in-scene eye-lines strictly locked onto each other or their surroundings, "
    "never snapping or staring into the camera lens."
)

VIDEO_LIPSYNC_RULE = (
    "Only the designated speaking character moves their lips and jaw in tight natural sync with the provided voice track; "
    "all listening characters keep their lips closed while reacting expressively with eyes and brows."
)

VIDEO_SILENT_RULE = (
    "No character speaks; every person keeps their mouth naturally closed while conveying emotion through eyes, blinking, and subtle posture shifts."
)

LTX_NEGATIVE_PROMPT = (
    "blurry, out of focus, distorted face, deformed hands, extra fingers, blurry waving hands, "
    "frozen mannequin background person, motionless rigid listener, sudden stare into camera, "
    "morphing identity, popping background passengers, flickering, jittery motion, waxy CGI skin, "
    "split screen, artificial divider wall, low quality, watermark, text overlay, muffled distorted audio, fake laugh track"
)


def apply_video_rules(
    prompt: str,
    *,
    has_dialogue: bool = True,
    allow_camera_look: bool = False,
) -> str:
    """Append positive acting, anti-mannequin, hand-safety, and eye-line rules for LTX-2.5.

    Note: Distilled LTX-2.5 runs at CFG=1.0 where negative prompts have zero mathematical weight,
    so positive behavioral rules are essential to prevent mannequins, bad hands, and camera snaps.
    """
    base = prompt.strip()
    lower = base.lower()
    rules: list[str] = []

    if "continuously alive" not in lower:
        rules.append(VIDEO_LIVING_ACTING_RULE)

    if not allow_camera_look and "never snapping or staring into the camera" not in lower:
        rules.append(VIDEO_EYELINE_LOCK_RULE)

    if has_dialogue:
        if "tight natural sync with the provided voice track" not in lower:
            rules.append(VIDEO_LIPSYNC_RULE)
    else:
        if "no character speaks" not in lower:
            rules.append(VIDEO_SILENT_RULE)

    if "below chest level" not in lower:
        rules.append(VIDEO_HAND_STABILITY_RULE)

    if not rules:
        return base
    return f"{base}\n\n" + " ".join(rules)


# ---------------------------------------------------------------------------
# 5. Pre-Flight Plan QA Validator (catches mixed eye-lines / pacing mistakes)
# ---------------------------------------------------------------------------
_CAMERA_LOOK_RE = re.compile(
    r"(?<!never\s)(?<!not\s)\b(stare[sd]?\s+(?:deadpan\s+)?(?:straight\s+)?into\s+the\s+camera|"
    r"look(?:s|ing)?\s+(?:straight\s+|directly\s+)?(?:into|at)\s+the\s+camera|"
    r"eyes\s+locked\s+on\s+the\s+lens)\b",
    re.I,
)


def validate_plan_rules(plan: "ExecutionPlan") -> list[str]:
    """Return non-fatal rulebook QA warnings so mistakes are surfaced in job logs."""
    warnings: list[str] = []
    for clip in plan.clips:
        num = clip.index + 1
        # Flag mixing dialogue + camera stare inside the same clip
        if clip.dialogue and _CAMERA_LOOK_RE.search(clip.script) and not clip.allow_camera_look:
            warnings.append(
                f"Rulebook warning (Clip {num}): dialogue clip mentions looking/staring into the camera; "
                f"isolate camera-look beats into a separate silent clip to prevent premature eye-line snaps."
            )
        # Flag overly long spoken lines that risk exceeding 10s or dragging comedy pace
        if clip.dialogue:
            word_count = len(clip.dialogue.split())
            if word_count > 26:
                warnings.append(
                    f"Rulebook warning (Clip {num}): dialogue has {word_count} words (>26); "
                    f"consider trimming or splitting into 2 clips for snappier pacing."
                )
    return warnings
