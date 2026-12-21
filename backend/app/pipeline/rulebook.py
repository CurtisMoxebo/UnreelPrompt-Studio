"""Living, general-purpose Production Rulebook injected automatically into every AI model.

Applies universally to EVERY generated video (any genre, setting, or style). Whenever a QA audit
catches a recurring visual, lip-sync, continuity, audio, or caption failure, the general rule is
codified here and in docs/PRODUCTION_RULEBOOK.md so it never repeats on future videos.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.pipeline.schemas import VideoPlan

# ---------------------------------------------------------------------------
# 1. Master Director Planning Rulebook (reference guide for every script/spec)
# ---------------------------------------------------------------------------
DIRECTOR_RULEBOOK = """MANDATORY GENERAL PRODUCTION RULEBOOK (apply to EVERY video, any genre):
1. CAMERA, GEOMETRY & IDENTITY:
   - Specify unambiguous asymmetric spatial framing. For side-by-side seated scenes in multi-aisle vehicles/rooms (planes, trains, buses), offset the camera to their side row so the aisle recedes down ONE edge and the wall stays on the OPPOSITE edge—never centering the aisle symmetry behind the shared armrest between them.
   - Avoid shorthand traps (no "windows behind backs", no front-chest scarves/collars on rear-angle stills). Explicitly anchor skin tone, age, and physical features so wardrobe priors never override intended casting.
   - Visually show the stakes/trigger in frame. When an audio-locked speaking character calls out to a crowd or room, NEVER place the camera directly in front OR 100% behind them (LTX rotates back-turned speakers 180° toward the lens); frame them in a pure 90° side-profile facing across the frame toward the crowd, and lock serious/alarmed expressions (never smiling) in crisis scenes.
2. STRICT NEVER-FACE-CAMERA & EYE-LINE DISCIPLINE:
   - Characters MUST NEVER face directly toward or make eye contact with the camera lens in any shot (opening stills, dialogue, or silent reactions), unless the user explicitly asks for a direct-to-camera vlog/monologue (allow_camera_look=true).
   - Keep all dialogue and reaction eye-lines strictly inside the scene (looking at each other, down/away, or at in-scene objects)—keep the speaker's head consistently angled toward their partner on every syllable with zero forward head-rolls or exaggerated O-mouths toward the lens.
3. LIP-SYNC, CONTINUITY CHAINS & LIVING ACTING:
   - Cap consecutive use_previous_frame=true chains at 3 handoffs max (4 clips) to prevent cumulative wardrobe/identity morphing.
   - On speaker-switch handoffs (previous listener becomes new speaker), relax previous_frame_strength to 0.78, keep the speaker's mouth clearly visible in an open 3/4 angle (never buried in deep profile while the listener faces openly toward the lens), and lock every listener's lips strictly shut.
   - Every visible listener must stay continuously alive (blinking, breathing, subtle brow/eye reactions, lips closed)—never frozen. Keep hands calm below chest level.
4. VOICE CASTING, DISTANCE & PACING:
   - For urgent female voices, anchor unmistakably feminine adult woman registers (NEVER use "breathless" which sounds childlike, and NEVER use "deep-chested"/"low-pitched" which can flip Qwen3-TTS into a male voice); keep conversational pacing brisk with tight seams (lead_in 0.12-0.18s, tail 0.25-0.40s).
   - Match clip mic_distance ("close" | "mid" | "far") to the camera framing so distant callers sound naturally seated in space.
5. SOUNDSCAPES & CAPTIONS:
   - Always include an environment-matched ambient_sound preset + subtle room glue so clip cuts never drop into dead vacuum silence. Keep captions pause-aligned and linguistically clean.
"""

# Backward-compatible alias
SCRIPT_PLANNER_RULEBOOK = DIRECTOR_RULEBOOK

# ---------------------------------------------------------------------------
# 2. Image Generation Guardrails (FLUX.1-Krea-dev & FLUX.1-Kontext-dev)
# ---------------------------------------------------------------------------
IMAGE_POSITIVE_GUARDRAIL = (
    "Candid 35mm live-action film still with physically accurate room and seating geometry, "
    "unified natural lighting, faithful subject skin tone and facial identity, authentic skin texture "
    "and fine hair strands, relaxed natural hands below chest level, zero CGI sheen, zero artificial divider walls."
)

IMAGE_KONTEXT_GUARDRAIL = (
    "Single seamless candid 35mm live-action film still merging all subjects naturally into one unified space "
    "with matched lighting, accurate seating and background geometry, faithful subject identity and wardrobe, "
    "relaxed natural hands, zero collage seams or divider walls."
)

IMAGE_ANIME_GUARDRAIL = (
    "High-budget theatrical 2D Japanese anime film still, crisp clean cel-shaded ink linework, "
    "consistent expressive anime character proportions and vibrant cinematic anime lighting, "
    "physically coherent background architecture, zero photorealistic skin pores, zero 3D CGI plastic, zero text or watermark."
)

IMAGE_ANIME_KONTEXT_GUARDRAIL = (
    "Single seamless theatrical 2D Japanese anime film still preserving exact anime character faces, hairstyles, "
    "and outfits inside one unified richly illustrated anime environment with matched cel-shaded lighting, zero collage seams."
)

IMAGE_STYLIZED_GUARDRAIL = (
    "High-production stylized 3D animated film still with crisp clean geometry, vibrant global illumination, "
    "consistent stylized character design, expressive readable faces, coherent environmental layout, "
    "zero photorealistic human skin pores, zero flat 2D comic speed-lines baked into the frame, zero text or watermark."
)

IMAGE_STYLIZED_KONTEXT_GUARDRAIL = (
    "Single seamless high-production stylized 3D animated film still preserving exact stylized character proportions, "
    "outfits, and colors inside one unified 3D environment with matched cinematic lighting, zero collage seams, "
    "zero photorealistic skin pores."
)

IMAGE_EYELINE_GUARDRAIL = (
    "Candid third-person cinema still with natural angled head positions and strict in-scene eye-lines; "
    "NO character faces directly at the camera or makes eye contact with the lens."
)


def apply_image_rules(
    prompt: str,
    *,
    is_kontext: bool = False,
    allow_camera_look: bool = False,
    visual_style: str = "live_action",
) -> str:
    """Append concise, style-aware geometry, identity, and eye-line guardrails for Flux models."""
    base = prompt.strip()
    lower = base.lower()
    style = (visual_style or "live_action").strip().lower()
    additions: list[str] = []

    if style == "anime":
        if is_kontext:
            if "zero collage seams" not in lower:
                additions.append(IMAGE_ANIME_KONTEXT_GUARDRAIL)
        else:
            if "crisp clean cel-shaded" not in lower:
                additions.append(IMAGE_ANIME_GUARDRAIL)
    elif style == "stylized":
        if is_kontext:
            if "zero collage seams" not in lower:
                additions.append(IMAGE_STYLIZED_KONTEXT_GUARDRAIL)
        else:
            if "high-production stylized 3d" not in lower:
                additions.append(IMAGE_STYLIZED_GUARDRAIL)
    else:
        if is_kontext:
            if "unified space" not in lower and "zero collage seams" not in lower:
                additions.append(IMAGE_KONTEXT_GUARDRAIL)
        else:
            if "physically accurate room" not in lower and "physically coherent room geometry" not in lower:
                additions.append(IMAGE_POSITIVE_GUARDRAIL)

    if not allow_camera_look and "no character faces directly at the camera" not in lower:
        additions.append(IMAGE_EYELINE_GUARDRAIL)

    if not additions:
        return base
    return f"{base}\n\n" + " ".join(additions)


# ---------------------------------------------------------------------------
# 3. TTS Voice Grounding & Pacing Guardrails (Qwen3-TTS VoiceDesign)
# ---------------------------------------------------------------------------
_FEMALE_RE = re.compile(r"\b(female|woman|lady|attendant|mother|mom|girlfriend|wife|sister|she|her)\b", re.I)
_HIGH_ENERGY_RE = re.compile(r"\b(urgent|alarmed|panick\w*|scream\w*|shout\w*|yell\w*|loud|calling|emergency|desperat\w*|fear)\b", re.I)
_PITCH_ANCHOR_RE = re.compile(r"\b(feminine\s+\d+|unmistakably\s+feminine|mezzo-soprano|baritone|tenor|bass|warm\s+medium)\b", re.I)
_FEMALE_BAD_TOKENS_RE = re.compile(r"\b(breathless|deep[- ]chested|low[- ]pitched|chest\s+resonance)\b,?\s*", re.I)
_SLOW_INTENT_RE = re.compile(r"\b(slow|whisper|sleepy|solemn|meditative|cinematic trailer|narrator)\b", re.I)
_PACE_ANCHOR_RE = re.compile(r"\b(brisk|fast|snappy|quick|conversational pace|natural pace)\b", re.I)


def apply_tts_rules(voice_description: str, voice_instruct: str) -> str:
    """Build a grounded Qwen3-TTS VoiceDesign instruction preventing shrill, male-flipped, or sluggish voices."""
    parts = [p.strip().rstrip(".") for p in (voice_description, voice_instruct) if p and p.strip()]
    combined = ". ".join(parts)
    lower = combined.lower()

    # Strip tokens that reliably break female VoiceDesign ("breathless" -> childlike; "deep-chested" -> male voice)
    if _FEMALE_RE.search(lower) and _FEMALE_BAD_TOKENS_RE.search(combined):
        combined = _FEMALE_BAD_TOKENS_RE.sub("", combined)
        combined = re.sub(r"\s{2,}", " ", combined).strip(" ,.")
        lower = combined.lower()

    additions: list[str] = []
    if _FEMALE_RE.search(lower) and _HIGH_ENERGY_RE.search(lower) and not _PITCH_ANCHOR_RE.search(lower):
        additions.append(
            "Unmistakably feminine 32-year-old adult woman's voice with realistic natural female pitch, never male-sounding, never shrill or childlike"
        )
    elif not combined:
        additions.append("Clear, grounded natural adult human voice")

    if not _SLOW_INTENT_RE.search(lower) and not _PACE_ANCHOR_RE.search(lower):
        additions.append(
            "Natural brisk conversational pace with realistic everyday speech rhythm and no long theatrical pauses"
        )

    if not additions:
        return combined
    prefix = f"{combined}. " if combined else ""
    return prefix + ". ".join(additions) + "."


# ---------------------------------------------------------------------------
# 4. Video Motion, Lip-Sync, Continuity & Eye-Line Guardrails (LTX-2.5)
# ---------------------------------------------------------------------------
VIDEO_LIVING_ACTING_RULE = (
    "Every visible person in frame—including background extras—remains subtly alive throughout the clip with natural "
    "blinking, steady breathing, and organic micro head or facial reactions—never frozen like cardboard cutouts."
)

VIDEO_HAND_STABILITY_RULE = (
    "Hands stay calm and resting below chest level with zero abrupt waving near faces or chests; "
    "wardrobe, buttons, collars, and facial identity stay strictly consistent with frame 1; "
    "smooth realistic 24fps motion with stable background people and zero flickering or morphing."
)

VIDEO_EYELINE_LOCK_RULE = (
    "Strict third-person cinematic camera: NO character ever faces directly toward the camera or makes eye contact "
    "with the lens at any moment; speakers keep their heads steadily angled toward their conversation partner "
    "throughout every word without rolling forward toward the lens."
)

VIDEO_SINGLE_CAM_LOOK_RULE = (
    "Only the single designated reacting character turns their eyes toward the camera lens; "
    "every other visible person keeps their gaze strictly away from the camera, naturally focused elsewhere."
)

VIDEO_LIPSYNC_RULE = (
    "Only the designated speaking character clearly parts their lips and animates their jaw, mouth, and cheeks "
    "naturally (without exaggerated wide O-mouth distortions) in tight sync with every syllable of the provided voice track; "
    "all listening characters keep their lips closed while reacting expressively with eyes and brows."
)

VIDEO_SPEAKER_SWITCH_UNLOCK_RULE = (
    "Starting immediately on frame 1, ONLY the newly speaking character keeps their face in an open three-quarter angle "
    "with their mouth clearly visible, parting their lips and moving their jaw cleanly to speak every word—never keeping "
    "their mouth sealed shut—while every non-speaking listener keeps their lips firmly pressed shut with zero mouth opening."
)

VIDEO_SILENT_RULE = (
    "No character speaks; every person keeps their mouth naturally closed (restrained expression, no open-mouth laughing) "
    "while conveying emotion through eyes, blinking, and subtle posture shifts."
)

VIDEO_CRISIS_EMOTION_RULE = (
    "Genuine crisis urgency: every involved character maintains a serious, worried, alarmed expression "
    "throughout the entire shot—never smiling, grinning, or looking calm."
)

_CRISIS_SCENE_RE = re.compile(r"\b(medical\s+emergency|emergency\s+row|panick\w*|clutching\s+his\s+chest|in\s+pain|crisis|danger)\b", re.I)

LTX_NEGATIVE_PROMPT = (
    "blurry, out of focus, distorted face, deformed hands, extra fingers, blurry waving hands, "
    "sealed closed mouth while speaking, broken lip sync, morphing clothes, changing shirt collar, "
    "frozen mannequin background person, motionless rigid listener, character facing directly at camera, "
    "eye contact with camera lens, staring into camera, breaking fourth wall, posing for camera, "
    "morphing identity, popping background people, flickering, jittery motion, waxy CGI skin, "
    "split screen, artificial divider wall, low quality, watermark, text overlay, muffled distorted audio, fake laugh track"
)

# Default vs speaker-switch previous-frame anchor strengths for LTX-2.5
PREV_FRAME_STRENGTH_DEFAULT = 0.92
PREV_FRAME_STRENGTH_SPEAKER_SWITCH = 0.78


def resolve_previous_frame_strength(*, speaker_switched: bool) -> float:
    """Relax frame-0 lock on speaker switches so a previously silent character's mouth opens freely."""
    return PREV_FRAME_STRENGTH_SPEAKER_SWITCH if speaker_switched else PREV_FRAME_STRENGTH_DEFAULT


VIDEO_ANIME_STYLE_RULE = (
    "Fluid 24fps high-budget theatrical 2D Japanese anime animation with crisp consistent cel-shaded lineart, "
    "stable character design and outfit from frame 1, continuous energetic full-body motion and camera movement "
    "(never freezing like a static poster), zero 3D CGI or live-action drift."
)

VIDEO_STYLIZED_STYLE_RULE = (
    "Fluid 24fps high-production stylized 3D animated storytelling with crisp consistent character proportions, "
    "outfits, and materials from frame 1, continuous energetic character action and smooth dynamic camera movement "
    "(never freezing into a static still poster), zero live-action photorealistic drift."
)

VIDEO_OFFSCREEN_NARRATION_RULE = (
    "Voice-over narration scene: on-screen characters do NOT speak or lip-sync to the narrator—every visible character "
    "acts continuously and expressively through full physical motion, gestures, eyes, and dynamic reactions matching the story."
)


def apply_video_rules(
    prompt: str,
    *,
    has_dialogue: bool = True,
    allow_camera_look: bool = False,
    speaker_switched: bool = False,
    visual_style: str = "live_action",
    offscreen_narration: bool = False,
) -> str:
    """Append positive acting, lip-sync, style, wardrobe, and eye-line rules for LTX-2.5.

    Note: Distilled LTX-2.5 runs at CFG=1.0 where negative prompts have zero mathematical weight,
    so clear positive behavioral rules are essential to prevent closed-mouth speakers, mannequins,
    wardrobe drift, bad hands, and accidental camera snaps.
    """
    base = prompt.strip()
    lower = base.lower()
    style = (visual_style or "live_action").strip().lower()
    rules: list[str] = []

    if style == "anime" and "theatrical 2d japanese anime animation" not in lower:
        rules.append(VIDEO_ANIME_STYLE_RULE)
    elif style == "stylized" and "high-production stylized 3d animated" not in lower:
        rules.append(VIDEO_STYLIZED_STYLE_RULE)

    if "remains subtly alive" not in lower:
        rules.append(VIDEO_LIVING_ACTING_RULE)

    if allow_camera_look:
        if "single designated reacting character" not in lower:
            rules.append(VIDEO_SINGLE_CAM_LOOK_RULE)
    else:
        if "never faces directly toward the camera" not in lower:
            rules.append(VIDEO_EYELINE_LOCK_RULE)

    if offscreen_narration:
        if "voice-over narration scene" not in lower:
            rules.append(VIDEO_OFFSCREEN_NARRATION_RULE)
    elif has_dialogue:
        if speaker_switched and "never keeping their mouth sealed shut" not in lower:
            rules.append(VIDEO_SPEAKER_SWITCH_UNLOCK_RULE)
        if "in tight sync with every syllable" not in lower:
            rules.append(VIDEO_LIPSYNC_RULE)
    else:
        if "no character speaks" not in lower:
            rules.append(VIDEO_SILENT_RULE)

    if _CRISIS_SCENE_RE.search(lower) and "never smiling" not in lower:
        rules.append(VIDEO_CRISIS_EMOTION_RULE)

    if style not in ("anime", "stylized") and "below chest level" not in lower:
        rules.append(VIDEO_HAND_STABILITY_RULE)

    if not rules:
        return base
    return f"{base}\n\n" + " ".join(rules)


# ---------------------------------------------------------------------------
# 5. Pre-Flight Plan QA Validator (catches systemic issues before GPU spend)
# ---------------------------------------------------------------------------
_CAMERA_LOOK_RE = re.compile(
    r"(?<!never\s)(?<!not\s)\b(stare[sd]?\s+(?:deadpan\s+)?(?:straight\s+)?into\s+the\s+camera|"
    r"look(?:s|ing)?\s+(?:straight\s+|directly\s+)?(?:into|at)\s+the\s+camera|"
    r"fac(?:e[sd]?|ing)\s+(?:straight\s+|directly\s+)?(?:toward|at|into)\s+the\s+camera|"
    r"eyes\s+(?:locked\s+on|straight\s+into)\s+the\s+(?:lens|camera))\b",
    re.I,
)

MAX_RECOMMENDED_PREV_FRAME_CHAIN = 3


def validate_plan_rules(plan: "VideoPlan") -> list[str]:
    """Return non-fatal rulebook QA warnings so recurring mistakes are caught before GPU render."""
    warnings: list[str] = []
    prev_chain = 0

    for clip in plan.clips:
        num = clip.index + 1

        # 1. Track consecutive use_previous_frame chains (prevents cumulative wardrobe/identity morphing)
        if clip.index > 0 and clip.use_previous_frame:
            prev_chain += 1
            if prev_chain == MAX_RECOMMENDED_PREV_FRAME_CHAIN + 1:
                warnings.append(
                    f"Rulebook warning (Clip {num}): {prev_chain} consecutive use_previous_frame handoffs "
                    f"(>{MAX_RECOMMENDED_PREV_FRAME_CHAIN}) risk cumulative wardrobe/identity morphing; "
                    f"consider an angle cut or locked reference keyframe."
                )
        else:
            prev_chain = 0

        # 2. Flag ANY clip (dialogue or silent) instructing characters to face/look into the camera
        if _CAMERA_LOOK_RE.search(clip.script) and not clip.allow_camera_look:
            warnings.append(
                f"Rulebook warning (Clip {num}): clip mentions facing/looking into the camera without "
                f"allow_camera_look=True; keep all character eye-lines strictly inside the scene."
            )

        # 3. Flag overly long spoken lines that risk exceeding 10s or dragging short-form pace
        if clip.dialogue:
            word_count = len(clip.dialogue.split())
            if word_count > 26:
                warnings.append(
                    f"Rulebook warning (Clip {num}): dialogue has {word_count} words (>26); "
                    f"consider trimming or splitting into 2 clips for snappier pacing."
                )
    return warnings
