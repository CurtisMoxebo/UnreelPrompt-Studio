"""Envelope-aligned social-media ASS subtitle generator for burned-in viral captions."""

from __future__ import annotations

import math
import re
import struct
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


@dataclass
class ClipCaptionInput:
    clip_start_seconds: float
    clip_duration_seconds: float
    lead_in_seconds: float
    speech_duration_seconds: float | None
    dialogue: str
    wav_path: Path | None = None


@dataclass
class CaptionSegment:
    start: float
    end: float
    text: str


def _format_ass_time(seconds: float) -> str:
    sec = max(0.0, seconds)
    total_cs = int(round(sec * 100))
    cs = total_cs % 100
    total_s = total_cs // 100
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def chunk_dialogue_for_captions(dialogue: str, max_chars: int = 22, max_words: int = 4) -> list[str]:
    """Split dialogue into punchy 2-4 word social-media caption cards honoring punctuation."""
    text = re.sub(r"\s*[—–]\s*", " — ", dialogue.strip())
    text = re.sub(r"\.\.\.", "... ", text)
    raw_tokens = [tok for tok in text.split() if tok]
    if not raw_tokens:
        return []

    chunks: list[str] = []
    current: list[str] = []

    def flush() -> None:
        if current:
            phrase = " ".join(current).replace(" —", "—").strip()
            if phrase and phrase != "—":
                chunks.append(phrase)
            current.clear()

    for tok in raw_tokens:
        if tok == "—":
            flush()
            continue

        candidate = " ".join(current + [tok])
        if current and (len(current) >= max_words or len(candidate) > max_chars):
            flush()

        current.append(tok)

        # Flush naturally after sentence/clause-ending punctuation so punchlines get their own card
        if re.search(r"[.!?,;:]$", tok) and not re.match(r"^(?:[A-Z]\.){2,}$", tok):
            flush()

    flush()

    # Merge tiny 1-word orphan fragments if they don't carry strong emphasis/punctuation
    merged: list[str] = []
    for ch in chunks:
        if (
            merged
            and len(ch.split()) == 1
            and len(ch) <= 4
            and not re.search(r"[!?]$", merged[-1])
            and len(merged[-1]) + 1 + len(ch) <= max_chars + 2
        ):
            merged[-1] = f"{merged[-1]} {ch}"
        else:
            merged.append(ch)
    return merged


def _detect_speech_bounds_from_wav(wav_path: Path, threshold_db: float = -38.0) -> tuple[float, float] | None:
    """Measure exact first and last active speech timestamps inside a PCM WAV file."""
    try:
        with wave.open(str(wav_path), "rb") as w:
            sr = w.getframerate()
            ch = w.getnchannels()
            sw = w.getsampwidth()
            n = w.getnframes()
            if sw != 2 or n == 0 or sr <= 0:
                return None
            raw = w.readframes(n)
    except Exception:
        return None

    total_samples = n * ch
    samples = struct.unpack(f"<{total_samples}h", raw)
    win = max(1, int(sr * 0.025))  # 25ms windows
    thresh_lin = 10.0 ** (threshold_db / 20.0)

    first_active: int | None = None
    last_active: int | None = None
    for frame_idx in range(0, n, win):
        end_frame = min(n, frame_idx + win)
        s0 = frame_idx * ch
        s1 = end_frame * ch
        chunk = samples[s0:s1]
        if not chunk:
            break
        rms = math.sqrt(sum(v * v for v in chunk) / len(chunk)) / 32768.0
        if rms >= thresh_lin:
            if first_active is None:
                first_active = frame_idx
            last_active = end_frame

    if first_active is None or last_active is None or last_active <= first_active:
        return None
    return first_active / sr, last_active / sr


def build_caption_segments(clips: Sequence[ClipCaptionInput]) -> list[CaptionSegment]:
    """Compute timed caption segments across all spoken clips."""
    segments: list[CaptionSegment] = []

    for clip in clips:
        if not clip.dialogue or not clip.dialogue.strip():
            continue
        chunks = chunk_dialogue_for_captions(clip.dialogue)
        if not chunks:
            continue

        # Determine exact spoken window within the clip
        bounds = _detect_speech_bounds_from_wav(clip.wav_path) if clip.wav_path and clip.wav_path.exists() else None
        if bounds is not None:
            rel_start, rel_end = bounds
        else:
            rel_start = min(clip.lead_in_seconds, max(0.0, clip.clip_duration_seconds - 0.5))
            spoken = clip.speech_duration_seconds or max(0.8, clip.clip_duration_seconds - rel_start - 0.25)
            rel_end = min(clip.clip_duration_seconds - 0.05, rel_start + spoken)

        span = max(0.4, rel_end - rel_start)

        # Weight each chunk by spoken characters + punctuation pause weight
        weights: list[float] = []
        for ch in chunks:
            alpha_len = len(re.sub(r"[^A-Za-z0-9]", "", ch))
            pause_bonus = 2.5 if re.search(r"[.!?]$", ch) else (1.4 if re.search(r"[,;—]$", ch) else 0.0)
            weights.append(max(3.0, float(alpha_len) + pause_bonus))
        total_weight = sum(weights)

        cursor = clip.clip_start_seconds + rel_start
        clip_hard_end = clip.clip_start_seconds + clip.clip_duration_seconds - 0.04
        for idx, (ch, w) in enumerate(zip(chunks, weights)):
            dur = span * (w / total_weight)
            seg_start = cursor
            seg_end = min(clip_hard_end, seg_start + dur)
            if idx == len(chunks) - 1:
                seg_end = min(clip_hard_end, max(seg_end, clip.clip_start_seconds + rel_end + 0.08))
            if seg_end > seg_start + 0.08:
                segments.append(CaptionSegment(start=seg_start, end=seg_end, text=ch))
            cursor = seg_end

    return segments


def _escape_ass_text(text: str) -> str:
    return text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")


def write_ass_subtitles(
    segments: Sequence[CaptionSegment],
    output_ass_path: Path,
    *,
    aspect_ratio: str = "9:16",
) -> Path | None:
    """Write a crisp social-media styled ASS subtitle file for FFmpeg libass burn-in."""
    if not segments:
        return None

    is_vertical = aspect_ratio == "9:16"
    play_x, play_y = (1080, 1920) if is_vertical else (1920, 1080)
    font_size = 64 if is_vertical else 58
    margin_v = 360 if is_vertical else 95
    margin_lr = 70 if is_vertical else 140

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {play_x}\n"
        f"PlayResY: {play_y}\n"
        "ScaledBorderAndShadow: yes\n"
        "WrapStyle: 2\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Viral,DejaVu Sans,{font_size},&H00FFFFFF,&H0000FFFF,&H00000000,&H90000000,"
        f"-1,0,0,0,100,100,0,0,1,5.2,2.4,2,{margin_lr},{margin_lr},{margin_v},1\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    lines = [header]
    pop_tag = r"{\fscx93\fscy93\t(0,70,\fscx103\fscy103)\t(70,140,\fscx100\fscy100)}"
    for seg in segments:
        start_s = _format_ass_time(seg.start)
        end_s = _format_ass_time(seg.end)
        escaped = _escape_ass_text(seg.text)
        lines.append(f"Dialogue: 0,{start_s},{end_s},Viral,,0,0,0,,{pop_tag}{escaped}\n")

    output_ass_path.parent.mkdir(parents=True, exist_ok=True)
    output_ass_path.write_text("".join(lines), encoding="utf-8")
    return output_ass_path


def escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape a filesystem path safely for FFmpeg's ass='...' filter option."""
    posix = path.resolve().as_posix()
    return posix.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
