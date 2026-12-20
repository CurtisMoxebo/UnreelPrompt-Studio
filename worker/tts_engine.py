"""Qwen3-TTS worker engine supporting VoiceDesign (1.7B) and zero-shot VoiceClone (1.7B/0.6B Base)."""

from __future__ import annotations

import gc
import os
from pathlib import Path
from typing import Any

DEFAULT_TTS_ROOT = Path(os.environ.get("TTS_MODELS_DIR", "/runpod-volume/models/tts"))
VOICE_DESIGN_DIR_NAME = "Qwen3-TTS-12Hz-1.7B-VoiceDesign"
VOICE_CLONE_DIR_CANDIDATES = (
    "Qwen3-TTS-12Hz-1.7B-Base",
    "Qwen3-TTS-12Hz-0.6B-Base",
)


class QwenTTSEngine:
    """Lazy-loading Qwen3-TTS runner that frees GPU VRAM cleanly before ComfyUI video tasks."""

    def __init__(self, models_root: Path | None = None) -> None:
        self.models_root = Path(models_root) if models_root else DEFAULT_TTS_ROOT
        self._loaded_kind: str | None = None
        self._model: Any = None

    def _resolve_model_path(self, kind: str) -> str:
        if kind == "voice_design":
            local = self.models_root / VOICE_DESIGN_DIR_NAME
            return str(local) if local.exists() else f"Qwen/{VOICE_DESIGN_DIR_NAME}"
        for name in VOICE_CLONE_DIR_CANDIDATES:
            local = self.models_root / name
            if local.exists():
                return str(local)
        return f"Qwen/{VOICE_CLONE_DIR_CANDIDATES[0]}"

    def _ensure_loaded(self, kind: str) -> Any:
        if self._model is not None and self._loaded_kind == kind:
            return self._model
        self.unload()

        import torch
        from qwen_tts import Qwen3TTSModel

        model_path = self._resolve_model_path(kind)
        use_cuda = torch.cuda.is_available()
        self._model = Qwen3TTSModel.from_pretrained(
            model_path,
            device_map="cuda:0" if use_cuda else "cpu",
            dtype=torch.bfloat16 if use_cuda else torch.float32,
            attn_implementation="sdpa",
        )
        self._loaded_kind = kind
        return self._model

    def unload(self) -> None:
        """Release GPU VRAM completely so Flux / LTX-2.5 gets the full 48 GB GPU."""
        if self._model is not None:
            del self._model
            self._model = None
            self._loaded_kind = None
            gc.collect()
            try:
                import torch

                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass

    def synthesize(
        self,
        *,
        text: str,
        output_path: Path,
        language: str = "English",
        instruct: str = "",
        ref_audio_path: Path | None = None,
        ref_text: str | None = None,
    ) -> float:
        """Generate speech WAV and return its exact duration in seconds."""
        import soundfile as sf

        output_path.parent.mkdir(parents=True, exist_ok=True)
        if ref_audio_path is not None:
            model = self._ensure_loaded("voice_clone")
            kwargs: dict[str, Any] = {
                "text": text,
                "language": language,
                "ref_audio": str(ref_audio_path),
            }
            if ref_text and ref_text.strip():
                kwargs["ref_text"] = ref_text.strip()
            else:
                kwargs["x_vector_only_mode"] = True
            wavs, sr = model.generate_voice_clone(**kwargs)
        else:
            model = self._ensure_loaded("voice_design")
            wavs, sr = model.generate_voice_design(
                text=text,
                language=language,
                instruct=instruct.strip() or "Clear, natural, expressive human voice.",
            )

        wav = wavs[0]
        sf.write(str(output_path), wav, sr)
        return float(len(wav)) / float(sr)
