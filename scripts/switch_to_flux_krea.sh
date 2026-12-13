#!/usr/bin/env bash
# Replaces Flux.1-schnell (~17.2 GB) with FLUX.1-Krea-dev fp8 (~17.6 GB) on your RunPod volume
# without re-downloading LTX-2.5.
#
# Usage (from a temporary RunPod Pod with ltx-models-nvme mounted at /workspace):
#   bash UnreelPrompt-Studio/scripts/switch_to_flux_krea.sh

set -euo pipefail

MODELS_ROOT="${MODELS_ROOT:-/workspace/models}"
# Keep HF download cache off /workspace so it never doubles disk usage on the network volume
export HF_HOME="/tmp/hf_cache"
mkdir -p \
  "${MODELS_ROOT}/diffusion_models" \
  "${MODELS_ROOT}/text_encoders" \
  "${MODELS_ROOT}/vae" \
  "${HF_HOME}"

# Clean any leftover HF cache on /workspace
rm -rf /workspace/.cache/huggingface "${MODELS_ROOT}/.cache" || true

# Free 17.2 GB first by removing the old Flux.1-schnell checkpoint
OLD_CKPT="${MODELS_ROOT}/checkpoints/flux1-schnell-fp8.safetensors"
if [[ -f "${OLD_CKPT}" ]]; then
  echo "==> Removing old ${OLD_CKPT} to free 17.2 GB ..."
  rm -f "${OLD_CKPT}"
fi

PYTHON_BIN="$(command -v python3.13 || command -v python3.12 || command -v python3.11 || command -v python3)"
"${PYTHON_BIN}" -m pip install -q --upgrade huggingface_hub

download_to_path() {
  local repo="$1"
  local remote_path="$2"
  local target_path="$3"
  echo "==> Downloading ${repo}/${remote_path} -> ${target_path} ..."
  "${PYTHON_BIN}" - "$repo" "$remote_path" "$target_path" <<'PY'
import os, shutil, sys
from pathlib import Path
from huggingface_hub import hf_hub_download

repo_id, filename, target_path = sys.argv[1], sys.argv[2], Path(sys.argv[3])
target_path.parent.mkdir(parents=True, exist_ok=True)
cached = hf_hub_download(
    repo_id=repo_id,
    filename=filename,
    token=os.environ.get("HF_TOKEN") or None,
)
shutil.copyfile(cached, target_path)
os.remove(cached)
print(f"    Saved -> {target_path}")
PY
}

echo "=== Downloading FLUX.1-Krea-dev fp8 (~17.6 GB total) ==="
download_to_path "Comfy-Org/Flux-1-Krea-Dev" \
  "split_files/diffusion_models/flux1-krea-dev_fp8_scaled.safetensors" \
  "${MODELS_ROOT}/diffusion_models/flux1-krea-dev_fp8_scaled.safetensors"

download_to_path "comfyanonymous/flux_text_encoders" \
  "t5xxl_fp8_e4m3fn_scaled.safetensors" \
  "${MODELS_ROOT}/text_encoders/t5xxl_fp8_e4m3fn_scaled.safetensors"

download_to_path "comfyanonymous/flux_text_encoders" \
  "clip_l.safetensors" \
  "${MODELS_ROOT}/text_encoders/clip_l.safetensors"

download_to_path "Comfy-Org/Lumina-Image-2" \
  "split_files/vae/ae.safetensors" \
  "${MODELS_ROOT}/vae/ae.safetensors"

# Clean HF cache in /root/.cache so container disk stays tidy
rm -rf /root/.cache/huggingface/hub || true

echo "=== Done! Disk usage ==="
du -sh "${MODELS_ROOT}"/*
echo "Total:"
du -sh "${MODELS_ROOT}"
