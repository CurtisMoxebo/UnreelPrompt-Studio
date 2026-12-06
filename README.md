# UnreelPrompt Studio

Mobile app + Python FastAPI backend + RunPod Serverless GPU worker (LTX-2.5 + Flux.1-schnell) for generating multi-scene AI videos with native synchronized audio.

## Architecture

- **`worker/`** — RunPod Serverless Docker worker running headless ComfyUI with:
  - **LTX-2.5 (distilled int8)** for synchronized video + audio generation (≤ 10s per scene)
  - **Flux.1-schnell (fp8)** for generating character & location reference images
- **`scripts/download_models.sh`** — One-time downloader for the RunPod Global Volume (`ltx-models`)
- **`backend/`** — Python FastAPI API with:
  - MariaDB (via `docker-compose.yml`) for user accounts and generated video metadata
  - JWT Authentication (`/auth/register`, `/auth/login`, `/auth/me`)
  - Pluggable AI providers (`SCRIPT_PROVIDER=gemini|groq|mock`, `IMAGE_PROVIDER=runpod|mock`, `VIDEO_PROVIDER=runpod|mock`)
  - Pluggable video generation strategies (`custom_video`, `personalized_video`, easily extensible)
  - Single-active-user FIFO queue with live queue position & percentage pipeline progress
  - FFmpeg last-frame extraction & multi-scene stitching
  - Cloudflare R2 temporary storage with immediate deletion once saved on the user's phone
- **`mobile/`** — Expo React Native (TypeScript) app with 3 tabs (`Home`, `History`, `Settings`), Auth flow, Custom Video, Personalized Video, Live Pipeline Progress, and Video Preview Modal.

## Quick Start (Local Development)

### 1. Start MariaDB in Docker
```powershell
docker compose up -d
```

### 2. Configure & Run Backend
```powershell
Copy-Item backend\.env.example backend\.env
# Edit backend\.env with your secrets (keep SCRIPT/IMAGE/VIDEO_PROVIDER=mock for free local testing)

.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --reload
```

### 3. Run Mobile App (Expo Go)
```powershell
cd mobile
npm install
npx expo start
```
Open **Settings** in the app and set the Backend Server URL to your PC's LAN IP (e.g., `http://192.168.1.50:8000`).

## Running All Regression Tests
```powershell
# Worker + Backend tests
.\.venv\Scripts\python.exe -m pytest worker/tests backend/tests -v

# Mobile TypeScript check + unit tests
cd mobile
npm run typecheck
npm test
```

## Deploying the RunPod Worker
1. Push this repo to GitHub.
2. Start a temporary RunPod Pod with your `ltx-models` Global Volume mounted at `/workspace`, then run:
   ```bash
   export HF_TOKEN="hf_your_token"
   bash scripts/download_models.sh
   ```
   Terminate the temporary pod when done.
3. In RunPod → **Secrets**, add `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET`.
4. In RunPod → **Serverless → New Endpoint**, deploy from your GitHub repo (`Dockerfile path: worker/Dockerfile`), attach `ltx-models`, select **L40S / 48GB** (H100 fallback), Active Workers `0`, Idle Timeout `5s`, FlashBoot `On`.
5. Put the new Endpoint ID into `backend/.env` as `RUNPOD_ENDPOINT_ID` and switch `IMAGE_PROVIDER=runpod`, `VIDEO_PROVIDER=runpod`, `STORAGE_PROVIDER=r2`, `SCRIPT_PROVIDER=gemini` (or `groq`).
