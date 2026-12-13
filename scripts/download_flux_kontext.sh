#!/usr/bin/env bash
# Downloads FLUX.1-Kontext-dev fp8 (~11.9 GB) onto your RunPod volume for multi-reference
# clip keyframe composition. Reuses the T5, CLIP-L, and ae.safetensors VAE already on the volume.
#
# Usage (from a temporary RunPod Pod with ltx-models-nvme expanded to >= 72 GB mounted at /workspace):
#   bash UnreelPrompt-Studio/scripts/download_flux_kontext.sh

set -euo pipefail

MODELS_ROOT="${MODELS_ROOT:-/workspace/models}"
export HF_HOME="/tmp/hf_cache"
mkdir -p "${MODELS_ROOT}/diffusion_models" "${HF_HOME}"
rm -rf /workspace/.cache/huggingface "${MODELS_ROOT}/.cache" || true

PYTHON_BIN="$(command -v python3.13 || command -v python3.12 || command -v python3.11 || command -v python3)"
"${PYTHON_BIN}" -m pip install -q --upgrade huggingface_hub

echo "=== Downloading FLUX.1-Kontext-dev fp8 (~11.9 GB) ==="
"${PYTHON_BIN}" - "${MODELS_ROOT}/diffusion_models/flux1-dev-kontext_fp8_scaled.safetensors" <<'PY'
import os, shutil, sys
from pathlib import Path
from huggingface_hub import hf_hub_download

target = Path(sys.argv[1])
target.parent.mkdir(parents=True, exist_ok=True)
cached = hf_hub_download(
    repo_id="Comfy-Org/Flux-1-Kontext-Dev",
    filename="split_files/diffusion_models/flux1-dev-kontext_fp8_scaled.safetensors",
    token=os.environ.get("HF_TOKEN") or None,
)
shutil.copyfile(cached, target)
os.remove(cached)
print(f"    Saved -> {target}")
PY

rm -rf "${HF_HOME}" || true

echo "=== Done! Disk usage ==="
du -sh "${MODELS_ROOT}"/*
echo "Total:"
du -sh "${MODELS_ROOT}"
