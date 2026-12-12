from __future__ import annotations

import asyncio
import os
import shutil
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import requests
from fastapi import HTTPException
from pydantic import BaseModel, Field


class AnalysisRequest(BaseModel):
    source: str = Field(default="", max_length=400)
    profile: str = Field(default="Sans zones", max_length=120)
    camera_id: str | None = Field(default=None, max_length=64)


@dataclass
class Analysis:
    id: str
    label: str
    source: str
    camera_id: str | None
    port: int
    process: subprocess.Popen
    map_dir: Path
    preparing: bool = True
    error: str | None = None
    startup_task: asyncio.Task | None = None
    camera_location: tuple | None = None

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}/api/{path}"

    def control(self, action: str, payload: dict | None = None) -> None:
        response = requests.post(self.url("control"), json={"action": action, "payload": payload or {}}, timeout=40)
        if not response.ok:
            raise ValueError(response.json().get("detail", f"Erreur {response.status_code}"))


class AnalysisRegistry:
    def __init__(self, script: Path, config: Path, exports: Path) -> None:
        self.script = script
        self.config = config
        self.exports = exports
        self.items: dict[str, Analysis] = {}

    def get(self, id: str) -> Analysis:
        item = self.items.get(id)
        if item is None:
            raise HTTPException(404, "Analyse introuvable.")
        return item

    async def launch(self, spec: AnalysisRequest, label: str, model: str, camera: dict | None) -> Analysis:
        for item in self.items.values():
            if item.process.poll() is None and camera and item.camera_id == spec.camera_id:
                return item
        for key, item in list(self.items.items()):
            if camera and item.camera_id == spec.camera_id and item.process.poll() is not None:
                self.items.pop(key, None)
        id = uuid4().hex[:12]
        folder = self.config.parent / "analyses" / (f"camera-{spec.camera_id}" if camera else id)
        folder.mkdir(parents=True, exist_ok=True)
        worker_config = folder / "control_config.json"
        if self.config.is_file() and not worker_config.exists():
            shutil.copyfile(self.config, worker_config)
        map_dir = self.config.parent / "analyses" / id / "live"
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        env = {
            **os.environ,
            "TRICOLOR_ANALYSIS_WORKER": "1",
            "TRICOLOR_ANALYSIS_CAMERA_ID": spec.camera_id or "",
            "TRICOLOR_ANALYSIS_COUNTRY": (camera or {}).get("country") or "",
            "TRICOLOR_API_PORT": str(port),
            "TRICOLOR_CONFIG": str(worker_config),
            "TRICOLOR_MAP_LIVE_DIR": str(map_dir),
            "TRICOLOR_EXPORT_DIR": str(self.exports / "analyses" / (f"camera-{spec.camera_id}" if camera else id)),
            "TRICOLOR_AUTOSTART": "0",
            "TRICOLOR_VIDEO": "",
            "TRICOLOR_ZONES": "",
            "TRICOLOR_MODEL": model,
        }
        process = subprocess.Popen([sys.executable, str(self.script)], env=env)
        item = Analysis(id, label, spec.source, spec.camera_id, port, process, map_dir)
        self.items[id] = item
        item.startup_task = asyncio.create_task(self.prepare(item, spec, camera))
        return item

    async def prepare(self, item: Analysis, spec: AnalysisRequest, camera: dict | None) -> None:
        try:
            await asyncio.to_thread(self.start, item, spec, camera)
        except (OSError, ValueError, requests.RequestException) as exc:
            item.error = str(exc)
            await asyncio.to_thread(self.stop, item)
        finally:
            item.preparing = False

    @staticmethod
    def start(item: Analysis, spec: AnalysisRequest, camera: dict | None) -> None:
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            if item.process.poll() is not None:
                raise ValueError("Le moteur de cette analyse s’est arrêté au démarrage.")
            try:
                if requests.get(item.url("state"), timeout=1).ok:
                    break
            except requests.RequestException:
                pass
            time.sleep(0.25)
        else:
            raise ValueError("Le moteur de cette analyse n’a pas démarré.")
        item.control("load_source", {"source": spec.source, "profile": spec.profile})
        if camera:
            if camera.get("camera_vehicle_threshold") is not None:
                item.control("save_config", {"camera_vehicle_threshold": camera["camera_vehicle_threshold"]})
            AnalysisRegistry.apply_location(item, camera)

    @staticmethod
    def apply_location(item: Analysis, camera: dict) -> None:
        position = (camera["latitude"], camera["longitude"], camera.get("place") or camera["name"])
        if item.camera_location != position:
            item.control("camera_location", dict(zip(("latitude", "longitude", "place"), position)))
            item.camera_location = position

    @staticmethod
    def stop(item: Analysis) -> None:
        if item.process.poll() is None:
            item.process.terminate()
            try:
                item.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                item.process.kill()
                item.process.wait()

    def close(self) -> None:
        for item in list(self.items.values()):
            self.stop(item)
