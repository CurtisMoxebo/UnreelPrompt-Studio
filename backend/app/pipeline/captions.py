"""Word-level forced-aligned, linguistically clean ASS subtitle generator for viral captions.

Uses local CPU `faster-whisper` (`tiny.en`, int8) when installed to obtain ±30ms word timestamps
projected onto the exact intended script text (preserving capitalization, emphasis, and acronyms
like `P.D.F.`), with an automatic pure-stdlib acoustic speech-island fallback when `faster-whisper`
is unavailable (e.g., lightweight unit test environments).
"""

from __future__ import annotations

import difflib
import logging
import math
import os
import re
import struct
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

logger = logging.getLogger("unreel.ffmpeg")

# Words/contractions that should NEVER sit stranded as the final word of a caption card
_NO_TRAILING_WORDS = frozenset(
    {
        "a", "an", "the", "my", "your", "his", "her", "its", "our", "their", "this", "that", "these", "those",
        "to", "of", "in", "on", "at", "by", "for", "from", "with", "into", "onto", "about", "as",
        "and", "or", "but", "so", "if", "than", "is", "are", "was", "were", "be", "been", "not",
        "no", "don't", "can't", "won't", "they're", "we're", "you're", "i'm", "it's", "he's", "she's",
        "there's", "that's", "save", "help", "need", "call", "calling", "begging",
    }
)

_WHISPER_MODEL: Any = None
_WHISPER_LOAD_FAILED = False


@dataclass
class ClipCaptionInput:
    clip_start_seconds: float
    clip_duration_seconds: float
    lead_in_seconds: float
    speech_duration_seconds: float | None
    dialogue: str
    wav_path: Path | None = None


@dataclass
class TimedWord:
    text: str
    start: float
    end: float


@dataclass
class CaptionSegment:
    start: float
    end: float
    text: str


def _get_whisper_model() -> Any | None:
    """Lazy-load tiny.en int8 CPU Whisper model once per process (0 GPU, ~0.3s/clip)."""
    global _WHISPER_MODEL, _WHISPER_LOAD_FAILED
    if _WHISPER_MODEL is not None:
        return _WHISPER_MODEL
    if _WHISPER_LOAD_FAILED:
        return None
    try:
        from faster_whisper import WhisperModel

        cache_dir = os.environ.get("WHISPER_CACHE_DIR") or None
        model_name = os.environ.get("WHISPER_CAPTION_MODEL", "tiny.en")
        _WHISPER_MODEL = WhisperModel(
            model_name,
            device="cpu",
            compute_type="int8",
            download_root=cache_dir,
        )
        return _WHISPER_MODEL
    except Exception as exc:
        _WHISPER_LOAD_FAILED = True
        logger.debug("faster-whisper unavailable, using acoustic island fallback: %s", exc)
        return None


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


def _normalize_for_match(token: str) -> str:
    # Normalize "P.D.F." -> "pdf", "They're" -> "theyre", "doctor—" -> "doctor"
    return re.sub(r"[^a-z0-9]+", "", token.lower())


def _tokenize_script(dialogue: str) -> list[str]:
    """Tokenize dialogue cleanly while preserving punctuation and dotted acronyms like P.D.F."""
    # Replace em-dashes with spaces (don't fuse adjacent words like "doctor—not")
    cleaned = re.sub(r"\s*[—–]\s*", " ", dialogue.strip())
    cleaned = re.sub(r"\s+", " ", cleaned)
    return [tok for tok in cleaned.split(" ") if tok]


def _load_wav_as_16k_mono_float32(wav_path: Path) -> Any:
    """Read a PCM16 WAV file directly into a 16 kHz mono float32 numpy array (bypasses PyAV)."""
    import numpy as np

    with wave.open(str(wav_path), "rb") as w:
        sr = w.getframerate()
        ch = w.getnchannels()
        sw = w.getsampwidth()
        n = w.getnframes()
        if sw != 2 or n == 0 or sr <= 0:
            raise ValueError(f"Unsupported WAV format (sw={sw}, sr={sr}, n={n})")
        raw = w.readframes(n)

    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        pcm = pcm.reshape(-1, ch).mean(axis=1)
    if sr != 16000:
        # Fast exact decimation for 48 kHz -> 16 kHz (factor 3) or linear interpolation for any SR
        target_len = max(1, int(round(len(pcm) * 16000.0 / float(sr))))
        x_old = np.linspace(0.0, 1.0, len(pcm), endpoint=False)
        x_new = np.linspace(0.0, 1.0, target_len, endpoint=False)
        pcm = np.interp(x_new, x_old, pcm).astype(np.float32)
    return pcm


def _transcribe_word_timestamps(wav_path: Path) -> list[TimedWord]:
    """Extract exact word-level (start, end) timestamps from a WAV file using faster-whisper."""
    model = _get_whisper_model()
    if model is None or not wav_path.exists():
        return []
    try:
        audio_16k = _load_wav_as_16k_mono_float32(wav_path)
        segments, _info = model.transcribe(
            audio_16k,
            language="en",
            beam_size=1,
            best_of=1,
            word_timestamps=True,
            vad_filter=False,
            condition_on_previous_text=False,
        )
        words: list[TimedWord] = []
        for seg in segments:
            for w in seg.words or []:
                txt = (w.word or "").strip()
                if txt and w.end > w.start:
                    words.append(TimedWord(text=txt, start=float(w.start), end=float(w.end)))
        return words
    except Exception as exc:
        logger.warning("faster-whisper alignment failed for %s: %s", wav_path.name, exc)
        return []


def project_whisper_timestamps_to_script(
    script_tokens: Sequence[str],
    whisper_words: Sequence[TimedWord],
    *,
    clip_duration: float,
) -> list[TimedWord]:
    """Align Whisper word timestamps back onto exact script tokens via SequenceMatcher.

    Preserves 100% exact script spelling, capitalization (`NOT`), and acronyms (`P.D.F.`) while
    retaining ±30ms acoustic word timings. Any unmatched token smoothly interpolates between neighbors.
    """
    if not script_tokens or not whisper_words:
        return []

    script_keys = [_normalize_for_match(t) for t in script_tokens]
    whisper_keys = [_normalize_for_match(w.text) for w in whisper_words]

    # Expand split Whisper acronyms (e.g. "p", "d", "f" -> single match against "pdf")
    merged_whisper: list[TimedWord] = []
    i = 0
    while i < len(whisper_words):
        if (
            i + 2 < len(whisper_words)
            and len(whisper_keys[i]) == 1
            and len(whisper_keys[i + 1]) == 1
            and len(whisper_keys[i + 2]) == 1
        ):
            j = i
            letters: list[str] = []
            while j < len(whisper_words) and len(whisper_keys[j]) == 1:
                letters.append(whisper_keys[j])
                j += 1
            joined = "".join(letters)
            if joined in script_keys:
                merged_whisper.append(
                    TimedWord(
                        text=joined,
                        start=whisper_words[i].start,
                        end=whisper_words[j - 1].end,
                    )
                )
                i = j
                continue
        merged_whisper.append(whisper_words[i])
        i += 1

    w_keys = [_normalize_for_match(w.text) for w in merged_whisper]
    matcher = difflib.SequenceMatcher(a=script_keys, b=w_keys, autojunk=False)

    assigned: list[tuple[float, float] | None] = [None] * len(script_tokens)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                w = merged_whisper[j1 + offset]
                assigned[i1 + offset] = (w.start, w.end)
        elif tag == "replace" and (j2 - j1) > 0:
            # Spread matched Whisper span across replaced script tokens by character weight
            span_start = merged_whisper[j1].start
            span_end = merged_whisper[j2 - 1].end
            sub_tokens = script_tokens[i1:i2]
            weights = [max(1.0, float(len(_normalize_for_match(t)))) for t in sub_tokens]
            total_w = sum(weights)
            cur = span_start
            for k, wt in enumerate(weights):
                dur = max(0.04, (span_end - span_start) * (wt / total_w))
                nxt = span_end if k == len(weights) - 1 else min(span_end, cur + dur)
                assigned[i1 + k] = (cur, max(cur + 0.03, nxt))
                cur = nxt

    # Fill any remaining None slots by interpolating cleanly between nearest known neighbors
    # without ever pushing timestamps past the next known anchor (strict monotonic non-overlap).
    n = len(script_tokens)
    first_t = merged_whisper[0].start
    last_t = min(clip_duration - 0.04, merged_whisper[-1].end)
    idx = 0
    while idx < n:
        if assigned[idx] is not None:
            idx += 1
            continue
        end_idx = idx
        while end_idx < n and assigned[end_idx] is None:
            end_idx += 1
        has_left = idx > 0 and assigned[idx - 1] is not None
        has_right = end_idx < n and assigned[end_idx] is not None
        left_t = assigned[idx - 1][1] if has_left else 0.0
        right_t = assigned[end_idx][0] if has_right else last_t
        if not has_left and has_right:
            # Missing leading tokens: fit strictly inside [0.0, right_t] so they never overlap right_t
            left_t = max(0.0, min(first_t, right_t - 0.04 * (end_idx - idx)))
        elif not has_right:
            if right_t <= left_t + 0.04:
                right_t = min(clip_duration - 0.04, left_t + 0.18 * (end_idx - idx))
        if right_t < left_t:
            right_t = left_t
        sub = script_tokens[idx:end_idx]
        weights = [max(1.0, float(len(_normalize_for_match(t)))) for t in sub]
        total_w = sum(weights)
        span = max(0.0, right_t - left_t)
        cur = left_t
        for k, wt in enumerate(weights):
            dur = span * (wt / total_w)
            nxt = right_t if k == len(weights) - 1 else cur + dur
            assigned[idx + k] = (cur, max(cur, nxt))
            cur = nxt
        idx = end_idx

    result: list[TimedWord] = []
    prev_end = 0.0
    for tok, bounds in zip(script_tokens, assigned):
        assert bounds is not None
        s, e = bounds
        s = max(prev_end, max(0.0, min(clip_duration - 0.05, s)))
        e = max(s + 0.02, min(clip_duration - 0.03, e))
        result.append(TimedWord(text=tok, start=s, end=e))
        prev_end = e
    return result


def _capitalize_card(text: str, *, after_terminal_punct: bool) -> str:
    if not text or not after_terminal_punct:
        return text
    if text[0].islower():
        return text[0].upper() + text[1:]
    return text


def _is_sentence_end(token: str) -> bool:
    if re.match(r"^(?:[A-Z]\.){2,}$", token):
        return False
    return bool(re.search(r"[.!?]$", token))


def _group_tokens_into_cards(
    tokens: Sequence[str],
    *,
    max_chars: int = 23,
    max_words: int = 5,
    pause_after_indices: set[int] | None = None,
) -> list[list[int]]:
    """Group token indices into balanced 2-5 word caption cards with zero stranded orphans."""
    if not tokens:
        return []
    pauses = pause_after_indices or set()

    # First partition into natural sentences (plus significant mid-sentence pauses that don't isolate 1 short word)
    groups: list[list[int]] = []
    cur_grp: list[int] = []
    for idx, tok in enumerate(tokens):
        cur_grp.append(idx)
        if _is_sentence_end(tok):
            groups.append(cur_grp)
            cur_grp = []
        elif idx in pauses:
            # Find end of current sentence to check if the whole sentence already fits on 1 crisp card (<= 18 chars)
            sent_end = idx + 1
            while sent_end < len(tokens) and not _is_sentence_end(tokens[sent_end]):
                sent_end += 1
            whole_sent = " ".join(tokens[i] for i in cur_grp + list(range(idx + 1, min(len(tokens), sent_end + 1))))
            remaining_words = min(len(tokens), sent_end + 1) - (idx + 1)
            # Do NOT split short sentences (e.g. "Dad, seriously?") or create 1-word blink cards on micro-pauses!
            if len(whole_sent) > 18 and len(cur_grp) >= 2 and remaining_words >= 2:
                groups.append(cur_grp)
                cur_grp = []
    if cur_grp:
        groups.append(cur_grp)

    cards: list[list[int]] = []
    for grp in groups:
        # Keep an entire short sentence together on ONE punchy card (e.g. "This is NOT the time!")
        grp_text = " ".join(tokens[i] for i in grp)
        if len(grp) <= max_words and len(grp_text) <= max_chars:
            cards.append(list(grp))
            continue

        sub_cards: list[list[int]] = []
        cur: list[int] = []
        for i in grp:
            tok = tokens[i]
            cand_text = " ".join(tokens[x] for x in cur + [i])
            if cur and (len(cur) >= max_words or len(cand_text) > max_chars):
                # Never strand a dangling article/contraction/verb as the last word of a card
                if len(cur) >= 2 and _clean_word_key(tokens[cur[-1]]) in _NO_TRAILING_WORDS:
                    carry = cur.pop()
                    sub_cards.append(cur)
                    cur = [carry, i]
                else:
                    sub_cards.append(cur)
                    cur = [i]
            else:
                cur.append(i)

        if cur:
            if len(cur) == 1 and sub_cards:
                prev = sub_cards[-1]
                combined = " ".join(tokens[x] for x in prev + cur)
                if len(combined) <= max_chars + 3 and len(prev) <= max_words:
                    prev.extend(cur)
                elif len(prev) >= 3:
                    borrowed = prev.pop()
                    sub_cards.append([borrowed, cur[0]])
                else:
                    sub_cards.append(cur)
            else:
                sub_cards.append(cur)

        # Rebalance pass: prevent 1-word first card (e.g. "They're" alone) or dangling trailing words
        for k in range(len(sub_cards) - 1):
            while len(sub_cards[k]) >= 2 and _clean_word_key(tokens[sub_cards[k][-1]]) in _NO_TRAILING_WORDS:
                cand_next = " ".join(tokens[x] for x in [sub_cards[k][-1]] + sub_cards[k + 1])
                if len(cand_next) <= max_chars + 4:
                    sub_cards[k + 1].insert(0, sub_cards[k].pop())
                else:
                    break
            # If card k is just 1 weak word ("They're", "This"), merge it into card k+1 or borrow a word
            if len(sub_cards[k]) == 1 and _clean_word_key(tokens[sub_cards[k][0]]) in _NO_TRAILING_WORDS:
                if len(sub_cards[k + 1]) >= 2:
                    sub_cards[k].append(sub_cards[k + 1].pop(0))

        cards.extend(c for c in sub_cards if c)

    return cards


def chunk_dialogue_for_captions(dialogue: str, max_chars: int = 23, max_words: int = 5) -> list[str]:
    """Split dialogue into punchy, grammatically intact 2-5 word social-media caption cards."""
    tokens = _tokenize_script(dialogue)
    card_indices = _group_tokens_into_cards(tokens, max_chars=max_chars, max_words=max_words)
    cards: list[str] = []
    for k, idxs in enumerate(card_indices):
        raw = " ".join(tokens[i] for i in idxs).strip()
        after_term = k == 0 or _is_sentence_end(tokens[card_indices[k - 1][-1]])
        cards.append(_capitalize_card(raw, after_terminal_punct=after_term))
    return cards


def _detect_speech_islands_from_wav(
    wav_path: Path,
    *,
    threshold_db: float = -36.0,
    min_pause_seconds: float = 0.16,
    min_island_seconds: float = 0.12,
) -> list[tuple[float, float]]:
    """Fallback acoustic speech-island detector when faster-whisper is not installed."""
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

    samples = struct.unpack(f"<{n * ch}h", raw)
    win_sec = 0.02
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
    """Compute word-accurate caption segments via faster-whisper (or acoustic island fallback)."""
    segments: list[CaptionSegment] = []

    for clip in clips:
        if not clip.dialogue or not clip.dialogue.strip():
            continue
        tokens = _tokenize_script(clip.dialogue)
        if not tokens:
            continue

        clip_hard_end = clip.clip_start_seconds + clip.clip_duration_seconds - 0.04

        # 1. Primary path: ±30ms word-level timestamps via local CPU faster-whisper
        whisper_words = (
            _transcribe_word_timestamps(clip.wav_path)
            if clip.wav_path and clip.wav_path.exists()
            else []
        )
        timed_tokens = project_whisper_timestamps_to_script(
            tokens, whisper_words, clip_duration=clip.clip_duration_seconds
        )
        if timed_tokens:
            # Break cards only at substantial acoustic pauses (>= 0.45s) so short pauses don't cause 1-word blinks
            pause_indices = {
                idx
                for idx in range(len(timed_tokens) - 1)
                if (timed_tokens[idx + 1].start - timed_tokens[idx].end) >= 0.45
            }
            card_indices = _group_tokens_into_cards(tokens, pause_after_indices=pause_indices)
            min_readable_sec = 0.38
            for k, idxs in enumerate(card_indices):
                raw_text = " ".join(tokens[i] for i in idxs).strip()
                after_term = k == 0 or _is_sentence_end(tokens[card_indices[k - 1][-1]])
                card_text = _capitalize_card(raw_text, after_terminal_punct=after_term)

                seg_start = clip.clip_start_seconds + timed_tokens[idxs[0]].start
                raw_end = max(
                    seg_start + min_readable_sec,
                    clip.clip_start_seconds + timed_tokens[idxs[-1]].end + 0.08,
                )
                if k + 1 < len(card_indices):
                    next_start = clip.clip_start_seconds + timed_tokens[card_indices[k + 1][0]].start
                    # Close tiny visual flicker gaps (< 0.18s) seamlessly without overlapping the next card
                    if 0.0 <= (next_start - raw_end) < 0.18:
                        seg_end = next_start
                    else:
                        seg_end = min(next_start, raw_end)
                else:
                    seg_end = min(clip_hard_end, raw_end)

                if seg_end > seg_start + 0.08:
                    segments.append(CaptionSegment(start=seg_start, end=seg_end, text=card_text))
            continue

        # 2. Fallback path (e.g. unit tests without faster-whisper): acoustic speech-island alignment
        card_indices = _group_tokens_into_cards(tokens)
        sentence_groups: list[list[str]] = []
        cur_sent: list[str] = []
        for k, idxs in enumerate(card_indices):
            raw_text = " ".join(tokens[i] for i in idxs).strip()
            after_term = k == 0 or _is_sentence_end(tokens[card_indices[k - 1][-1]])
            cur_sent.append(_capitalize_card(raw_text, after_terminal_punct=after_term))
            if _is_sentence_end(tokens[idxs[-1]]):
                sentence_groups.append(cur_sent)
                cur_sent = []
        if cur_sent:
            sentence_groups.append(cur_sent)

        islands = (
            _detect_speech_islands_from_wav(clip.wav_path)
            if clip.wav_path and clip.wav_path.exists()
            else []
        )

        if len(islands) == len(sentence_groups):
            for cards, (rel_s, rel_e) in zip(sentence_groups, islands):
                segments.extend(
                    _distribute_cards_over_span(
                        cards,
                        span_start=clip.clip_start_seconds + rel_s,
                        span_end=min(clip_hard_end, clip.clip_start_seconds + rel_e + 0.05),
                        hard_end=clip_hard_end,
                    )
                )
        elif islands:
            all_cards = [c for grp in sentence_groups for c in grp]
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
            all_cards = [c for grp in sentence_groups for c in grp]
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

    # Final hard non-overlap invariant: guarantee strictly monotonic, non-overlapping ASS cards
    cleaned: list[CaptionSegment] = []
    for seg in sorted(segments, key=lambda x: (x.start, x.end)):
        s = seg.start
        e = seg.end
        if cleaned and s < cleaned[-1].end:
            s = cleaned[-1].end
        if e > s + 0.06:
            cleaned.append(CaptionSegment(start=s, end=e, text=seg.text))
    return cleaned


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
