#!/usr/bin/env python3
"""End-to-end Director CLI for submitting a full production spec to UnreelPrompt Studio.

Usage:
    .venv/Scripts/python.exe scripts/direct_video.py outputs/my_video/spec.json
    .venv/Scripts/python.exe scripts/direct_video.py outputs/my_video/spec.json --confirm-saved

The script:
  1. Verifies the local backend (http://127.0.0.1:8000/health) is reachable.
  2. Authenticates as your existing UnreelPrompt user so generated videos also appear in mobile History.
  3. Uploads any local media resources (if `local_path` is provided on a resource).
  4. Submits the production spec to POST /generate.
  5. Streams live pipeline progress and logs until completed or failed.
  6. Downloads the final stitched MP4 to outputs/<slug>/<slug>.mp4 and writes report.json.
"""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.auth.security import create_access_token  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db.models import User  # noqa: E402


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip().lower()).strip("_")
    return slug[:64] or f"video_{int(time.time())}"


def _host_database_url(raw_url: str) -> str:
    url = raw_url.replace("@mariadb:", "@127.0.0.1:")
    # Auto-detect the published host port from docker compose (e.g. 3307 when 3306 is busy)
    try:
        out = subprocess.check_output(
            ["docker", "compose", "port", "mariadb", "3306"],
            cwd=REPO_ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        ).strip()
        if out:
            port = out.rsplit(":", 1)[-1]
            if port.isdigit():
                url = re.sub(r"@127\.0\.0\.1:\d+/", f"@127.0.0.1:{port}/", url)
    except Exception:
        pass
    return url


def _resolve_user_token(api_url: str, email: str | None) -> tuple[str, str]:
    """Resolve an existing user from MariaDB and mint a valid JWT (never prints secrets)."""
    settings = get_settings()
    engine = create_engine(_host_database_url(settings.database_url), pool_pre_ping=True)
    with Session(engine) as db:
        if email:
            user = db.scalar(select(User).where(User.email == email.lower()))
            if user is None:
                raise RuntimeError(f"No user found with email {email!r}")
        else:
            user = db.scalar(select(User).order_by(User.created_at.asc()))
            if user is None:
                raise RuntimeError(
                    "No registered user exists in MariaDB yet. Register once in the mobile app or pass --email."
                )
        token = create_access_token(user.id)
        label = f"{user.username} ({user.email})"
    engine.dispose()

    # Verify token against live backend
    with httpx.Client(timeout=15.0) as client:
        me = client.get(f"{api_url}/auth/me", headers={"Authorization": f"Bearer {token}"})
        if me.status_code != 200:
            raise RuntimeError(f"Auth check failed against {api_url}/auth/me: {me.status_code} {me.text}")
    return token, label


def _prepare_payload(
    spec: dict[str, Any],
    *,
    api_url: str,
    headers: dict[str, str],
    spec_dir: Path,
) -> dict[str, Any]:
    """Upload any local_path resources and return a clean VideoGenerationRequest dict."""
    prepared_resources: list[dict[str, Any]] = []
    with httpx.Client(timeout=120.0, headers=headers) as client:
        for res in spec.get("resources", []):
            item = dict(res)
            local_path_raw = item.pop("local_path", None)
            if local_path_raw and not item.get("object_key"):
                file_path = Path(local_path_raw)
                if not file_path.is_absolute():
                    file_path = (spec_dir / file_path).resolve()
                if not file_path.exists():
                    raise FileNotFoundError(f"Local resource file not found: {file_path}")
                mime = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
                print(f"[upload] Uploading {file_path.name} ({mime})...")
                with file_path.open("rb") as fh:
                    resp = client.post(
                        f"{api_url}/generate/uploads",
                        files={"file": (file_path.name, fh, mime)},
                    )
                resp.raise_for_status()
                item["object_key"] = resp.json()["object_key"]
            prepared_resources.append(item)

        prepared_voice_cast: dict[str, dict[str, Any]] = {}
        for vid, vspec in (spec.get("voice_cast") or {}).items():
            v_item = dict(vspec)
            local_voice_raw = v_item.pop("local_path", None)
            if local_voice_raw and not v_item.get("ref_audio_key"):
                v_path = Path(local_voice_raw)
                if not v_path.is_absolute():
                    v_path = (spec_dir / v_path).resolve()
                if not v_path.exists():
                    raise FileNotFoundError(f"Local voice reference file not found: {v_path}")
                mime = mimetypes.guess_type(v_path.name)[0] or "audio/wav"
                print(f"[upload] Uploading voice sample {v_path.name} ({mime})...")
                with v_path.open("rb") as fh:
                    resp = client.post(
                        f"{api_url}/generate/uploads",
                        files={"file": (v_path.name, fh, mime)},
                    )
                resp.raise_for_status()
                v_item["ref_audio_key"] = resp.json()["object_key"]
            prepared_voice_cast[vid] = v_item

        bg_audio_key = spec.get("background_audio_key")
        bg_local_raw = spec.get("background_audio_local_path")
        if bg_local_raw and not bg_audio_key:
            bg_path = Path(bg_local_raw)
            if not bg_path.is_absolute():
                bg_path = (spec_dir / bg_path).resolve()
            if not bg_path.exists():
                raise FileNotFoundError(f"Local background audio file not found: {bg_path}")
            mime = mimetypes.guess_type(bg_path.name)[0] or "audio/wav"
            print(f"[upload] Uploading background audio {bg_path.name} ({mime})...")
            with bg_path.open("rb") as fh:
                resp = client.post(
                    f"{api_url}/generate/uploads",
                    files={"file": (bg_path.name, fh, mime)},
                )
            resp.raise_for_status()
            bg_audio_key = resp.json()["object_key"]

    payload: dict[str, Any] = {
        "title": spec["title"],
        "aspect_ratio": spec.get("aspect_ratio", "9:16"),
        "visual_style": spec.get("visual_style", "live_action"),
        "style_guide": spec.get("style_guide", ""),
        "audio_guide": spec.get("audio_guide", ""),
        "voice_cast": prepared_voice_cast,
        "ambient_sound": spec.get("ambient_sound", "room_tone"),
        "ambient_volume_db": float(spec.get("ambient_volume_db", -40.5)),
        "background_audio_start_seconds": float(spec.get("background_audio_start_seconds", 0.0)),
        "background_audio_volume_db": float(spec.get("background_audio_volume_db", -8.0)),
        "room_reverb": spec.get("room_reverb", "auto"),
        "sfx_cues": spec.get("sfx_cues", []),
        "captions": bool(spec.get("captions", True)),
        "resources": prepared_resources,
        "clips": spec["clips"],
        "phone_model": spec.get("phone_model", "Director Studio CLI"),
    }
    if bg_audio_key:
        payload["background_audio_key"] = bg_audio_key
    if spec.get("seed") is not None:
        payload["seed"] = int(spec["seed"])
    return payload


def run_preview_keyframes(
    spec_path: Path,
    *,
    api_url: str,
    email: str | None,
    output_dir: Path | None,
) -> int:
    api_url = api_url.rstrip("/")
    spec = json.loads(spec_path.read_text(encoding="utf-8"))

    with httpx.Client(timeout=10.0) as client:
        client.get(f"{api_url}/health").raise_for_status()

    token, user_label = _resolve_user_token(api_url, email)
    headers = {"Authorization": f"Bearer {token}"}
    print(f"[director] Connected to {api_url} as {user_label}")

    payload = _prepare_payload(spec, api_url=api_url, headers=headers, spec_dir=spec_path.parent)
    print(f"[preview] Generating opening keyframes for {payload['title']!r} (Flux only, ~30-60s)...")

    t0 = time.monotonic()
    with httpx.Client(timeout=600.0, headers=headers) as client:
        resp = client.post(f"{api_url}/generate/preview-keyframes", json=payload)
        if resp.status_code >= 400:
            print(f"[error] Preview rejected ({resp.status_code}): {resp.text}", file=sys.stderr)
            return 1
        data = resp.json()

    slug = _slugify(payload["title"])
    out_folder = (output_dir or (REPO_ROOT / "outputs" / slug)) / "keyframes"
    out_folder.mkdir(parents=True, exist_ok=True)
    total_gpu = 0.0
    for item in data.get("keyframes", []):
        png_path = out_folder / item["filename"]
        png_path.write_bytes(base64.b64decode(item["png_base64"]))
        gpu_s = float(item.get("gpu_seconds", 0.0))
        total_gpu += gpu_s
        print(f"  Saved clip {item['clip_index'] + 1} keyframe -> {png_path} (gpu={gpu_s:.1f}s)")

    print(
        f"\n[preview] Done in {time.monotonic() - t0:.1f}s "
        f"(gpu={total_gpu:.1f}s, est_cost=${total_gpu * 0.000525:.4f} USD). "
        f"Inspect images in {out_folder} before full render!"
    )
    return 0


def run_director(
    spec_path: Path,
    *,
    api_url: str,
    email: str | None,
    output_dir: Path | None,
    keep_r2: bool,
    poll_interval: float,
    use_previewed_keyframes: bool = False,
) -> int:
    api_url = api_url.rstrip("/")
    spec = json.loads(spec_path.read_text(encoding="utf-8"))

    # Optional: lock previously approved keyframes/clip_XX.png directly as Frame-0 image refs
    if use_previewed_keyframes:
        slug = _slugify(spec["title"])
        kf_dir = (output_dir or (REPO_ROOT / "outputs" / slug)) / "keyframes"
        resources = list(spec.get("resources") or [])
        clips = [dict(c) for c in spec["clips"]]
        attached = 0
        for idx, clip in enumerate(clips):
            kf_file = kf_dir / f"clip_{idx:02d}.png"
            if kf_file.exists() and not (idx > 0 and clip.get("use_previous_frame")):
                res_id = f"approved_kf_{idx:02d}"
                resources.append(
                    {
                        "resource_id": res_id,
                        "kind": "image",
                        "label": f"Approved Keyframe Clip {idx + 1}",
                        "local_path": str(kf_file.resolve()),
                    }
                )
                clip["resource_ids"] = [res_id]
                clip.pop("keyframe_prompt", None)
                attached += 1
        spec["resources"] = resources
        spec["clips"] = clips
        if attached:
            print(f"[director] Locking {attached} pre-approved keyframe image(s) from {kf_dir}")

    # 1. Health check
    with httpx.Client(timeout=10.0) as client:
        health = client.get(f"{api_url}/health")
        health.raise_for_status()

    # 2. Authenticate under user's real account
    token, user_label = _resolve_user_token(api_url, email)
    headers = {"Authorization": f"Bearer {token}"}
    print(f"[director] Connected to {api_url} as {user_label}")

    # 3. Prepare payload & submit generation job
    payload = _prepare_payload(spec, api_url=api_url, headers=headers, spec_dir=spec_path.parent)
    total_target_sec = sum(float(c.get("duration_seconds", 5)) for c in payload["clips"])
    print(
        f"[director] Submitting {payload['title']!r} "
        f"({payload['aspect_ratio']}, {len(payload['clips'])} clips, {total_target_sec:.0f}s total, "
        f"{len(payload['resources'])} resources)"
    )

    with httpx.Client(timeout=30.0, headers=headers) as client:
        start_resp = client.post(f"{api_url}/generate", json=payload)
        if start_resp.status_code >= 400:
            print(f"[error] Submission rejected ({start_resp.status_code}): {start_resp.text}", file=sys.stderr)
            return 1
        job = start_resp.json()

    job_id = job["job_id"]
    print(f"[director] Job queued: job_id={job_id}")

    # 4. Poll until completed or failed, streaming new log lines live
    printed_logs = 0
    t0 = time.monotonic()
    with httpx.Client(timeout=120.0, headers=headers) as client:
        while True:
            try:
                resp = client.get(f"{api_url}/generate/jobs/{job_id}")
                resp.raise_for_status()
            except (httpx.ReadTimeout, httpx.ConnectTimeout):
                # Long multi-clip FFmpeg + Whisper stitches can momentarily occupy the single API worker
                time.sleep(poll_interval)
                continue
            snap = resp.json()

            logs: list[str] = snap.get("logs") or []
            for line in logs[printed_logs:]:
                print(f"  {line}", flush=True)
            printed_logs = len(logs)

            status = snap["status"]
            if status in ("completed", "failed"):
                break
            time.sleep(poll_interval)

    elapsed = time.monotonic() - t0
    if snap["status"] != "completed":
        print(f"\n[failed] Generation failed after {elapsed:.1f}s: {snap.get('error')}", file=sys.stderr)
        return 1

    # 5. Download final video locally
    slug = _slugify(payload["title"])
    out_folder = output_dir or (REPO_ROOT / "outputs" / slug)
    out_folder.mkdir(parents=True, exist_ok=True)
    mp4_path = out_folder / f"{slug}.mp4"

    download_url = snap.get("download_url")
    if not download_url:
        print("[error] Job completed without a download_url", file=sys.stderr)
        return 1

    print(f"\n[download] Saving final video to {mp4_path} ...")
    with httpx.Client(timeout=180.0, follow_redirects=True) as client:
        with client.stream("GET", download_url) as dl:
            dl.raise_for_status()
            with mp4_path.open("wb") as fh:
                for chunk in dl.iter_bytes(chunk_size=1024 * 256):
                    fh.write(chunk)

    if not keep_r2 and snap.get("video_id"):
        with httpx.Client(timeout=15.0, headers=headers) as client:
            client.post(f"{api_url}/videos/{snap['video_id']}/confirm-saved").raise_for_status()
        print("[cleanup] Confirmed saved locally — temporary R2 copy deleted.")
    else:
        print("[storage] Kept temporary R2 copy (--keep-r2).")

    report = {
        "job_id": job_id,
        "video_id": snap.get("video_id"),
        "title": snap.get("title") or payload["title"],
        "aspect_ratio": payload["aspect_ratio"],
        "clips_count": len(payload["clips"]),
        "target_length_seconds": total_target_sec,
        "wall_seconds": round(elapsed, 2),
        "gpu_execution_seconds": snap.get("gpu_execution_seconds", 0.0),
        "estimated_cost_usd": snap.get("estimated_cost_usd", 0.0),
        "output_mp4": str(mp4_path),
        "logs": snap.get("logs", []),
    }
    report_path = out_folder / "report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("\n=== VIDEO COMPLETE ===")
    print(f"File:          {mp4_path} ({mp4_path.stat().st_size / (1024 * 1024):.2f} MB)")
    print(f"Video ID:      {report['video_id']}")
    print(f"Wall time:     {report['wall_seconds']:.1f}s")
    print(f"GPU time:      {report['gpu_execution_seconds']:.1f}s")
    print(f"Est. GPU cost: ${report['estimated_cost_usd']:.4f} USD")
    print(f"Report:        {report_path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Direct and render a full AI video end-to-end.")
    parser.add_argument("spec", type=Path, help="Path to the production JSON spec file")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000", help="Backend API base URL")
    parser.add_argument("--email", default=None, help="Account email to own the video (defaults to first user)")
    parser.add_argument("--output-dir", type=Path, default=None, help="Directory to save final MP4 & report")
    parser.add_argument(
        "--keep-r2",
        action="store_true",
        help="Keep the temporary R2 object after local download instead of deleting it immediately",
    )
    parser.add_argument(
        "--preview-keyframes",
        action="store_true",
        help="Generate and save ONLY the opening Flux keyframes for visual QA before burning video GPU",
    )
    parser.add_argument(
        "--use-previewed-keyframes",
        action="store_true",
        help="Upload and lock approved keyframes/clip_XX.png images directly as Frame 0 without re-rolling Flux",
    )
    parser.add_argument("--poll-interval", type=float, default=3.0, help="Status polling interval in seconds")
    args = parser.parse_args()
    if args.preview_keyframes:
        return run_preview_keyframes(
            args.spec,
            api_url=args.api_url,
            email=args.email,
            output_dir=args.output_dir,
        )
    return run_director(
        args.spec,
        api_url=args.api_url,
        email=args.email,
        output_dir=args.output_dir,
        keep_r2=args.keep_r2,
        poll_interval=args.poll_interval,
        use_previewed_keyframes=args.use_previewed_keyframes,
    )


if __name__ == "__main__":
    raise SystemExit(main())
