# UnreelPrompt Studio

Python FastAPI backend + RunPod Serverless GPU worker + Director CLI for generating multi-clip Full HD AI videos with native synchronized audio.

## Architecture

- **`worker/`** — RunPod Serverless Docker worker running headless ComfyUI with:
  - **LTX-2.5 (distilled int8)** + **2x Latent Spatial Upscaler** for Full HD (`1088×1920` / `1920×1088`) synchronized video + audio generation (≤ 10s per clip)
  - **FLUX.1-Krea-dev (fp8 scaled)** for photorealistic reference image generation
  - **FLUX.1-Kontext-dev (fp8 scaled)** for multi-reference clip opening keyframe composition
- **`scripts/`**
  - `direct_video.py` — End-to-end Director CLI to submit a production JSON spec, stream live pipeline progress, download the stitched `.mp4` to `outputs/`, and clean up R2 storage
  - `download_models.sh` / `switch_to_flux_krea.sh` / `download_flux_kontext.sh` — Model download helpers for the RunPod NVMe Network Volume (`ltx-models-nvme`)
- **`backend/`** — Python FastAPI API with:
  - MariaDB 11.4 (via `docker-compose.yml`, host port `3307`) for accounts and video metadata
  - JWT Authentication (`/auth/register`, `/auth/login`, `/auth/me`)
  - Pluggable AI providers (`SCRIPT_PROVIDER=gemini`, `IMAGE_PROVIDER=runpod`, `VIDEO_PROVIDER=runpod`, `STORAGE_PROVIDER=r2`)
  - Pluggable video generation strategies (`custom_video`, `personalized_video`) with `style_guide`, `audio_guide`, `keyframe_prompt`, and `seed`
  - Single-active-user FIFO queue with live pipeline tracking and clean content-generation-only logging
  - FFmpeg CRF 18 H.264 stitching with 30ms audio crossfades and loudness normalization (`loudnorm`)
  - Cloudflare R2 temporary storage with automatic immediate deletion once saved locally

## Quick Start

### 1. Configure Secrets
```powershell
Copy-Item backend\.env.example backend\.env
# Fill in your real GEMINI_API_KEY, RUNPOD_API_KEY, RUNPOD_ENDPOINT_ID, and Cloudflare R2 credentials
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
