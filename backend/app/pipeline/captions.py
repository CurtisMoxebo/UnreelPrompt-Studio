"""Pause-aware, linguistically clean ASS subtitle generator for burned-in viral captions."""

from __future__ import annotations

import math
import re
import struct
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

# Words that should NEVER sit stranded as the final word of a caption card
_NO_TRAILING_WORDS = frozenset(
    {
        "a", "an", "the", "my", "your", "his", "her", "its", "our", "their", "this", "that", "these", "those",
        "to", "of", "in", "on", "at", "by", "for", "from", "with", "into", "onto", "about", "as",
        "and", "or", "but", "so", "if", "than", "is", "are", "was", "were", "be", "been", "not",
        "no", "don't", "can't", "won't", "save", "help", "need", "call", "calling",
    }
)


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


def _clean_word_key(token: str) -> str:
    return re.sub(r"^[^A-Za-z0-9']+|[^A-Za-z0-9']+$", "", token).lower()


def _capitalize_card(text: str, *, after_terminal_punct: bool) -> str:
    if not text or not after_terminal_punct:
        return text
    # Capitalize the first alphabetical character if a new sentence/clause card starts lowercase
    if text[0].islower():
        return text[0].upper() + text[1:]
    return text


def _split_clause_into_cards(clause: str, max_chars: int = 22, max_words: int = 4) -> list[str]:
    """Split a single clause into balanced 2-4 word caption cards with zero dangling articles/prepositions."""
    tokens = [tok for tok in clause.strip().split() if tok]
    if not tokens:
        return []
    if len(tokens) <= max_words and len(" ".join(tokens)) <= max_chars + 2:
        return [" ".join(tokens)]

    cards: list[list[str]] = []
    cur: list[str] = []

    for tok in tokens:
        candidate = " ".join(cur + [tok])
        if cur and (len(cur) >= max_words or len(candidate) > max_chars):
            # If the last word of `cur` is a dangling determiner/preposition/verb (e.g. "the", "save", "a"),
            # move it forward onto the next card so pairs like "the time!" or "save him" stay together!
            if len(cur) >= 2 and _clean_word_key(cur[-1]) in _NO_TRAILING_WORDS:
                carry = cur.pop()
                cards.append(cur)
                cur = [carry, tok]
            else:
                cards.append(cur)
                cur = [tok]
        else:
            cur.append(tok)

    if cur:
        # Avoid leaving a 1-word orphan card if it can cleanly rebalance with the previous card
        if len(cur) == 1 and cards:
            prev = cards[-1]
            combined = " ".join(prev + cur)
            if len(combined) <= max_chars + 3 and len(prev) < max_words + 1:
                prev.extend(cur)
            elif len(prev) >= 3:
                # Borrow last word from previous card so last card has 2 words
                borrowed = prev.pop()
                cards.append([borrowed, cur[0]])
            else:
                cards.append(cur)
        else:
            cards.append(cur)

    # Final pass: if any non-final card still ends on a dangling word (e.g. "as a" split before "P.D.F."), shift forward
    for i in range(len(cards) - 1):
        while len(cards[i]) >= 2 and _clean_word_key(cards[i][-1]) in _NO_TRAILING_WORDS:
            candidate_next = " ".join([cards[i][-1]] + cards[i + 1])
            if len(candidate_next) <= max_chars + 4:
                cards[i + 1].insert(0, cards[i].pop())
            else:
                break

    return [" ".join(c).strip() for c in cards if c]


def split_dialogue_into_clauses(dialogue: str) -> list[str]:
    """Split dialogue along natural spoken pause boundaries (. ! ? — ...), keeping acronyms like P.D.F. intact."""
    text = re.sub(r"\s+", " ", dialogue.strip())
    if not text:
        return []
    # Protect dotted acronyms like P.D.F. or U.S.A. temporarily during sentence splitting
    acronyms: list[str] = []

    def _mask(match: re.Match[str]) -> str:
        acronyms.append(match.group(0))
        return f"__ACR{len(acronyms) - 1}__"

    masked = re.sub(r"(?:\b[A-Z]\.){2,}", _mask, text)
    # Split after sentence-ending punctuation (. ! ? ...) or em-dash (— / –)
    raw_clauses = re.split(r"(?<=[.!?])\s+|\s*[—–]\s*|\s*\.\.\.\s*", masked)

    clauses: list[str] = []
    for rc in raw_clauses:
        restored = rc.strip()
        for idx, acr in enumerate(acronyms):
            restored = restored.replace(f"__ACR{idx}__", acr)
        if restored:
            clauses.append(restored)
    return clauses


def chunk_dialogue_for_captions(dialogue: str, max_chars: int = 22, max_words: int = 4) -> list[str]:
    """Split dialogue into punchy, grammatically intact 2-4 word social-media caption cards."""
    clauses = split_dialogue_into_clauses(dialogue)
    cards: list[str] = []
    for c_idx, clause in enumerate(clauses):
        clause_cards = _split_clause_into_cards(clause, max_chars=max_chars, max_words=max_words)
        for k, card in enumerate(clause_cards):
            is_clause_start = k == 0 and (c_idx == 0 or bool(re.search(r"[.!?]$", clauses[c_idx - 1])))
            cards.append(_capitalize_card(card, after_terminal_punct=is_clause_start))
    return cards


def _detect_speech_islands_from_wav(
    wav_path: Path,
    *,
    threshold_db: float = -36.0,
    min_pause_seconds: float = 0.16,
    min_island_seconds: float = 0.12,
) -> list[tuple[float, float]]:
    """Detect distinct acoustic speech islands (separated by pauses) inside a PCM WAV file."""
    try:
        with wave.open(str(wav_path), "rb") as w:
            sr = w.getframerate()
            ch = w.getnchannels()
            sw = w.getsampwidth()
            n = w.getnframes()
            if sw != 2 or n == 0 or sr <= 0:
                return []
            raw = w.readframes(n)
    except Exception:
        return []

    total_samples = n * ch
    samples = struct.unpack(f"<{total_samples}h", raw)
    win_sec = 0.02  # 20ms resolution
    win = max(1, int(sr * win_sec))
    thresh_lin = 10.0 ** (threshold_db / 20.0)

    active_flags: list[bool] = []
    for frame_idx in range(0, n, win):
        end_frame = min(n, frame_idx + win)
        chunk = samples[frame_idx * ch : end_frame * ch]
        if not chunk:
            break
        rms = math.sqrt(sum(v * v for v in chunk) / len(chunk)) / 32768.0
        active_flags.append(rms >= thresh_lin)

    if not any(active_flags):
        return []

    # Bridge short silent gaps (< min_pause_seconds) inside continuous speech
    min_gap_bins = max(1, int(round(min_pause_seconds / win_sec)))
    i = 0
    while i < len(active_flags):
        if not active_flags[i]:
            j = i
            while j < len(active_flags) and not active_flags[j]:
                j += 1
            if i > 0 and j < len(active_flags) and (j - i) < min_gap_bins:
                for k in range(i, j):
                    active_flags[k] = True
            i = j
        else:
            i += 1

    islands: list[tuple[float, float]] = []
    in_seg = False
    seg_start = 0
    for idx, flag in enumerate(active_flags):
        if flag and not in_seg:
            in_seg = True
            seg_start = idx
        elif not flag and in_seg:
            in_seg = False
            t0 = seg_start * win_sec
            t1 = min(n / sr, idx * win_sec)
            if (t1 - t0) >= min_island_seconds:
                islands.append((t0, t1))
    if in_seg:
        t0 = seg_start * win_sec
        t1 = n / sr
        if (t1 - t0) >= min_island_seconds:
            islands.append((t0, t1))
    return islands


def _syllable_weight(text: str) -> float:
    """Estimate spoken duration weight using vowel groups + acronym letter count."""
    # Acronyms like P.D.F. take ~1 full syllable per letter
    acr_letters = sum(len(re.findall(r"[A-Z]", m)) for m in re.findall(r"(?:\b[A-Z]\.){2,}", text))
    cleaned = re.sub(r"(?:\b[A-Z]\.){2,}", "", text)
    vowels = len(re.findall(r"[aeiouyAEIOUY]+", cleaned))
    consonant_floor = len(re.sub(r"[^A-Za-z0-9]", "", cleaned)) * 0.28
    punct_pause = 1.1 if re.search(r"[.!?]$", text) else (0.55 if re.search(r"[,;:]$", text) else 0.0)
    return max(1.8, max(float(vowels), consonant_floor) + acr_letters * 1.35 + punct_pause)


def _distribute_cards_over_span(
    cards: Sequence[str],
    *,
    span_start: float,
    span_end: float,
    hard_end: float,
) -> list[CaptionSegment]:
    if not cards:
        return []
    weights = [_syllable_weight(c) for c in cards]
    total_w = sum(weights)
    span = max(0.35, span_end - span_start)
    cursor = span_start
    out: list[CaptionSegment] = []
    for idx, (card, w) in enumerate(zip(cards, weights)):
        dur = span * (w / total_w)
        s0 = cursor
        s1 = min(hard_end, span_end if idx == len(cards) - 1 else (s0 + dur))
        if s1 > s0 + 0.08:
            out.append(CaptionSegment(start=s0, end=s1, text=card))
        cursor = s1
    return out


def build_caption_segments(clips: Sequence[ClipCaptionInput]) -> list[CaptionSegment]:
    """Compute pause-aware timed caption segments aligned to actual WAV speech islands."""
    segments: list[CaptionSegment] = []

    for clip in clips:
        if not clip.dialogue or not clip.dialogue.strip():
            continue
        clauses = split_dialogue_into_clauses(clip.dialogue)
        if not clauses:
            continue

        clause_card_groups: list[list[str]] = []
        for c_idx, clause in enumerate(clauses):
            raw_cards = _split_clause_into_cards(clause)
            after_term = c_idx == 0 or bool(re.search(r"[.!?]$", clauses[c_idx - 1]))
            styled = [
                _capitalize_card(card, after_terminal_punct=(k == 0 and after_term))
                for k, card in enumerate(raw_cards)
            ]
            if styled:
                clause_card_groups.append(styled)

        if not clause_card_groups:
            continue

        islands = (
            _detect_speech_islands_from_wav(clip.wav_path)
            if clip.wav_path and clip.wav_path.exists()
            else []
        )
        clip_hard_end = clip.clip_start_seconds + clip.clip_duration_seconds - 0.04

        if len(islands) == len(clause_card_groups):
            # Best case: exact 1-to-1 match between acoustic speech islands and spoken clauses!
            for cards, (rel_s, rel_e) in zip(clause_card_groups, islands):
                segments.extend(
                    _distribute_cards_over_span(
                        cards,
                        span_start=clip.clip_start_seconds + rel_s,
                        span_end=min(clip_hard_end, clip.clip_start_seconds + rel_e + 0.05),
                        hard_end=clip_hard_end,
                    )
                )
        elif islands:
            # Map cards across ONLY active speech time (skipping internal silent pauses!)
            all_cards = [c for grp in clause_card_groups for c in grp]
            weights = [_syllable_weight(c) for c in all_cards]
            total_w = sum(weights)
            total_active = sum(e - s for s, e in islands)

            def _active_offset_to_time(offset: float) -> float:
                rem = max(0.0, offset)
                for s, e in islands:
                    dur = e - s
                    if rem <= dur:
                        return s + rem
                    rem -= dur
                return islands[-1][1]

            active_cursor = 0.0
            for idx, (card, w) in enumerate(zip(all_cards, weights)):
                dur_act = total_active * (w / total_w)
                rel_s = _active_offset_to_time(active_cursor)
                active_cursor += dur_act
                rel_e = _active_offset_to_time(active_cursor)
                if idx == len(all_cards) - 1:
                    rel_e = min(clip.clip_duration_seconds - 0.04, rel_e + 0.05)
                s0 = clip.clip_start_seconds + rel_s
                s1 = min(clip_hard_end, clip.clip_start_seconds + rel_e)
                if s1 > s0 + 0.08:
                    segments.append(CaptionSegment(start=s0, end=s1, text=card))
        else:
            # Fallback when WAV file is unavailable (e.g. unit tests)
            all_cards = [c for grp in clause_card_groups for c in grp]
            rel_start = min(clip.lead_in_seconds, max(0.0, clip.clip_duration_seconds - 0.5))
            spoken = clip.speech_duration_seconds or max(0.8, clip.clip_duration_seconds - rel_start - 0.25)
            rel_end = min(clip.clip_duration_seconds - 0.05, rel_start + spoken)
            segments.extend(
                _distribute_cards_over_span(
                    all_cards,
                    span_start=clip.clip_start_seconds + rel_start,
                    span_end=clip.clip_start_seconds + rel_end,
                    hard_end=clip_hard_end,
                )
            )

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
