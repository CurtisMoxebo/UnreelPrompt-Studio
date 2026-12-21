# UnreelPrompt Studio

Python FastAPI backend + RunPod Serverless GPU worker + Director CLI for generating multi-clip Full HD (`1080×1920` / `1920×1080`) AI videos with locked voices, synchronized lip-sync, ambient soundscapes, and burned-in captions.

## Architecture

- **`worker/`** — RunPod Serverless Docker worker running:
  - **Qwen3-TTS (1.7B VoiceDesign + 1.7B Base VoiceClone)** for Audio-First locked cross-clip voice synthesis
  - **FLUX.1-Krea-dev (fp8 scaled)** for photorealistic reference images and unified opening stills
  - **FLUX.1-Kontext-dev (fp8 scaled)** for multi-reference clip opening keyframe composition
  - **LTX-2.5 (distilled int8)** + **2x Latent Spatial Upscaler & Stage 2 Refinement** with frozen-audio lip-sync (≤ 10s per clip)
- **`scripts/`**
  - `direct_video.py` — End-to-end Director CLI submitting a production spec to `POST /generate`, streaming live pipeline logs, downloading the final `.mp4` to `outputs/`, and cleaning up R2 storage
  - `download_models.sh` / `switch_to_flux_krea.sh` / `download_flux_kontext.sh` / `download_qwen_tts.sh` — Model download helpers for the RunPod NVMe Network Volume (`ltx-models-nvme`)
- **`backend/`** — Python FastAPI API with a single unified generation mode (`POST /generate`):
  - MariaDB 11.4 (via `docker-compose.yml`, host port `3307`) for accounts and video metadata
  - JWT Authentication (`/auth/register`, `/auth/login`, `/auth/me`)
  - Programmatic **Studio Production Rulebook** (`docs/PRODUCTION_RULEBOOK.md` + `backend/app/pipeline/rulebook.py`) automatically injected into Flux, Qwen3-TTS, and LTX-2.5
  - Single-active-user FIFO queue with live pipeline tracking and clean content-generation-only logging
  - FFmpeg A/V-locked `1080×1920` / `1920×1080` CRF 18 stitching (`48 kHz` stereo AAC), TTS silence trimming, procedural ambient soundscapes + SFX cues + room glue, and burned-in social captions
  - Cloudflare R2 temporary storage with automatic immediate deletion once saved locally

## Quick Start

### 1. Configure Secrets
```powershell
Copy-Item backend\.env.example backend\.env
# Fill in your real RUNPOD_API_KEY, RUNPOD_ENDPOINT_ID, and Cloudflare R2 credentials
```

### 2. Start Backend + MariaDB in Docker (includes FFmpeg)
```powershell
docker compose up --build -d
```

### 3. Generate a Video via Director CLI
```powershell
.\.venv\Scripts\python.exe -u scripts/direct_video.py outputs/my_video/spec.json
```

## Running All Regression Tests
```powershell
.\.venv\Scripts\python.exe -m pytest worker/tests backend/tests -v
```
