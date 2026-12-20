#!/usr/bin/env bash
# Downloads Qwen3-TTS 1.7B VoiceDesign (~4.21 GB) + 1.7B Base VoiceClone (~4.23 GB)
# onto your RunPod Network Volume under /workspace/models/tts/.
#
# Usage (from a temporary RunPod Pod with ltx-models-nvme expanded to >= 82 GB mounted at /workspace):
#   bash UnreelPrompt-Studio/scripts/download_qwen_tts.sh

set -euo pipefail

MODELS_ROOT="${MODELS_ROOT:-/workspace/models}"
TTS_ROOT="${MODELS_ROOT}/tts"
export HF_HOME="/tmp/hf_cache"
mkdir -p "${TTS_ROOT}" "${HF_HOME}"
rm -rf /workspace/.cache/huggingface "${MODELS_ROOT}/.cache" || true

PYTHON_BIN="$(command -v python3.13 || command -v python3.12 || command -v python3.11 || command -v python3)"
"${PYTHON_BIN}" -m pip install -q --upgrade huggingface_hub

download_repo() {
  local repo="$1"
  local target_dir="$2"
  echo "=== Downloading ${repo} -> ${target_dir} ==="
  "${PYTHON_BIN}" - "$repo" "$target_dir" <<'PY'
import os, sys
from pathlib import Path
from huggingface_hub import snapshot_download

repo_id, target_dir = sys.argv[1], Path(sys.argv[2])
target_dir.mkdir(parents=True, exist_ok=True)
snapshot_download(
    repo_id=repo_id,
    local_dir=str(target_dir),
    token=os.environ.get("HF_TOKEN") or None,
)
print(f"    Saved -> {target_dir}")
PY
  rm -rf "${HF_HOME}" "${target_dir}/.cache" || true
  mkdir -p "${HF_HOME}"
}

download_repo "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign" "${TTS_ROOT}/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
download_repo "Qwen/Qwen3-TTS-12Hz-1.7B-Base" "${TTS_ROOT}/Qwen3-TTS-12Hz-1.7B-Base"

rm -rf "${HF_HOME}" || true

echo "=== Done! Disk usage ==="
du -sh "${MODELS_ROOT}"/*
echo "Total:"
du -sh "${MODELS_ROOT}"
