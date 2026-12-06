"""Headless ComfyUI server launcher and execution client."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import requests
import websocket


class ComfyClient:
    def __init__(
        self,
        comfy_dir: str | None = None,
        host: str | None = None,
        port: int | None = None,
    ) -> None:
        self.comfy_dir = Path(comfy_dir or os.environ.get("COMFYUI_DIR", "/opt/ComfyUI"))
        self.host = host or os.environ.get("COMFYUI_HOST", "127.0.0.1")
        self.port = int(port or os.environ.get("COMFYUI_PORT", "8188"))
        self.base_url = f"http://{self.host}:{self.port}"
        self._proc: subprocess.Popen[bytes] | None = None

    def ensure_started(self, timeout_seconds: int = 180) -> None:
        if self._is_alive():
            return
        log_path = Path("/tmp/comfyui.log")
        log_fh = log_path.open("w+", encoding="utf-8")
        self._proc = subprocess.Popen(
            [
                sys.executable,
                str(self.comfy_dir / "main.py"),
                "--listen",
                self.host,
                "--port",
                str(self.port),
                "--disable-auto-launch",
            ],
            cwd=str(self.comfy_dir),
            stdout=log_fh,
            stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            if self._is_alive():
                return
            rc = self._proc.poll()
            if rc is not None:
                tail = log_path.read_text(encoding="utf-8", errors="ignore")[-2000:]
                raise RuntimeError(f"ComfyUI exited early (code {rc}):\n{tail}")
            time.sleep(1.0)
        tail = log_path.read_text(encoding="utf-8", errors="ignore")[-2000:]
        raise RuntimeError(
            f"ComfyUI did not become ready within {timeout_seconds}s. Last logs:\n{tail}"
        )

    def _is_alive(self) -> bool:
        try:
            resp = requests.get(f"{self.base_url}/system_stats", timeout=2)
            return resp.status_code == 200
        except requests.RequestException:
            return False

    def upload_input_file(self, local_path: Path) -> str:
        with local_path.open("rb") as fh:
            resp = requests.post(
                f"{self.base_url}/upload/image",
                files={"image": (local_path.name, fh)},
                data={"overwrite": "true"},
                timeout=60,
            )
        resp.raise_for_status()
        return resp.json()["name"]

    def execute_workflow(self, workflow: dict[str, Any], timeout_seconds: int = 540) -> list[Path]:
        client_id = str(uuid.uuid4())
        ws_url = f"ws://{self.host}:{self.port}/ws?clientId={client_id}"
        ws = websocket.create_connection(ws_url, timeout=timeout_seconds)
        try:
            resp = requests.post(
                f"{self.base_url}/prompt",
                json={"prompt": workflow, "client_id": client_id},
                timeout=30,
            )
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"ComfyUI rejected workflow (HTTP {resp.status_code}): {resp.text}"
                )
            prompt_id = resp.json()["prompt_id"]

            while True:
                raw = ws.recv()
                if isinstance(raw, bytes):
                    continue
                msg = json.loads(raw)
                msg_type = msg.get("type")
                data = msg.get("data", {})
                if msg_type == "execution_error" and data.get("prompt_id") == prompt_id:
                    raise RuntimeError(f"ComfyUI execution error: {data}")
                if (
                    msg_type == "executing"
                    and data.get("node") is None
                    and data.get("prompt_id") == prompt_id
                ):
                    break
        finally:
            ws.close()

        history = requests.get(f"{self.base_url}/history/{prompt_id}", timeout=30).json()
        outputs = history.get(prompt_id, {}).get("outputs", {})
        output_dir = self.comfy_dir / "output"
        files: list[Path] = []
        for node_output in outputs.values():
            for key in ("images", "videos", "gifs"):
                for item in node_output.get(key, []):
                    sub = item.get("subfolder", "")
                    path = output_dir / sub / item["filename"] if sub else output_dir / item["filename"]
                    if path.exists():
                        files.append(path)
        return files
