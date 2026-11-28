"""FastAPI shell for the browser interface; inference remains in the local Python engine."""
from __future__ import annotations

import asyncio
import json
import mimetypes
import os
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import customtkinter as ctk
import cv2
import numpy as np
import torch
import uvicorn
from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import AdaptiveConfig, CAMERA_PREFIX, DIRECTIONS, NO_ZONES, VIDEO_EXTENSIONS
from app_modern import ModernDemo


ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("TRICOLOR_DATA_DIR", "/data"))
ZONE_DIR = Path(os.environ.get("TRICOLOR_ZONE_DIR", "/data_zone"))
EXPORT_DIR = Path(os.environ.get("TRICOLOR_EXPORT_DIR", "/exports"))
CONFIG_PATH = Path(os.environ.get("TRICOLOR_CONFIG", "/root/.config/tricolorai/control_config.json"))
CAMERAS_PATH = CONFIG_PATH.parent / "cameras.json"
app = FastAPI(title="Tricolor AI Local Control", docs_url=None, redoc_url=None)
app.mount("/web", StaticFiles(directory=ROOT / "web"), name="web")
ui: ModernDemo | None = None
ui_thread_id: int | None = None


class ControlRequest(BaseModel):
    action: str
    payload: dict[str, Any] = Field(default_factory=dict)


class ZoneProfileRequest(BaseModel):
    filename: str = Field(default="zones_web.json", max_length=120)
    profile: dict[str, Any]


def on_ui_thread(callback, timeout: float = 30.0):
    """Run all Tk variables and engine controls on their owning event-loop thread."""
    if ui is None:
        raise RuntimeError("Le moteur Tricolor n’est pas initialisé.")
    if threading.get_ident() == ui_thread_id:
        return callback()
    event = threading.Event()
    result: dict[str, Any] = {}

    def invoke():
        try:
            result["value"] = callback()
        except BaseException as exc:  # propagate validation and runtime errors to HTTP
            result["error"] = exc
        finally:
            event.set()

    ui.after(0, invoke)
    if not event.wait(timeout):
        raise TimeoutError("Le moteur est occupé et n’a pas répondu à temps.")
    if "error" in result:
        raise result["error"]
    return result.get("value")


def available_media() -> dict[str, list[str]]:
    if ui is None:
        return {"models": [], "videos": [], "zones": []}
    models = ui.asset_names({".pt", ".onnx", ".engine"})
    videos = ui.asset_names(VIDEO_EXTENSIONS)
    videos.extend(source for source in __import__("app").discover_camera_sources() if source not in videos)
    if os.environ.get("TRICOLOR_CAMERA_URL"):
        videos.insert(0, "Caméra USB (direct)")
    zones = ui.zone_profile_names()
    return {"models": models, "videos": videos, "zones": zones}


def current_profile() -> dict[str, Any]:
    assert ui is not None
    height, width = ui.frame.shape[:2] if ui.frame is not None else (0, 0)
    return {
        "size": [width, height],
        "zones": ui.zones,
        "custom_zones": ui.custom_zones,
        "named_zones": sorted(ui.named_zone_names),
        "custom_zone_classes": {key: sorted(value) for key, value in ui.custom_zone_class_filters.items()},
        "forbidden_zone_classes": {key: sorted(value) for key, value in ui.forbidden_zone_classes.items()},
        "forbidden_zones": sorted(ui.forbidden_zone_names),
        "stationary_thresholds": ui.stationary_thresholds,
        "zone_vehicle_thresholds": ui.zone_vehicle_thresholds,
        "forbidden_thresholds": ui.forbidden_thresholds,
        "count_lines": ui.count_lines,
        "count_line_directions": ui.count_line_directions,
        "wrong_way_lines": sorted(ui.wrong_way_lines),
        "speed_calibration": ui.speed_calibration or None,
    }


def state_snapshot() -> dict[str, Any]:
    assert ui is not None
    config = ui.safe_control_values()
    tracked = ui.tracked_for_click
    class_counts: dict[str, int] = {}
    if tracked is not None and tracked.class_id is not None and ui.model is not None:
        names = getattr(ui.model, "names", {})
        for class_id in tracked.class_id:
            name = names.get(int(class_id), str(class_id)) if isinstance(names, dict) else names[int(class_id)]
            name = {"truck": "camion", "motorcycle": "moto", "motorbike": "moto", "person": "personne"}.get(str(name).lower(), str(name).lower())
            class_counts[name] = class_counts.get(name, 0) + 1
    line_counts = {}
    for name, counter in ui.line_counters.items():
        line_counts[name] = {
            "in": ui.class_counts(counter.in_count_per_class),
            "out": ui.class_counts(counter.out_count_per_class),
            "normal_direction": ui.count_line_directions.get(name, "in"),
            "wrong_way_enabled": name in ui.wrong_way_lines,
        }
    zones = []
    for name, polygon in ui.custom_zones.items():
        metrics = ui.custom_zone_metrics.get(name)
        zones.append({
            "name": name,
            "points": polygon,
            "named": name in ui.named_zone_names,
            "forbidden": name in ui.forbidden_zone_names,
            "present": int(metrics.vehicle_count) if metrics else 0,
            "capacity": int(ui.zone_vehicle_thresholds.get(name, config.max_vehicles)),
            "max_dwell_s": round(float(metrics.max_dwell_seconds), 1) if metrics else 0,
            "stationary_threshold_s": float(ui.stationary_thresholds.get(name, 6)),
            "forbidden_threshold_s": float(ui.forbidden_thresholds.get(name, 6)),
            "named_classes": sorted(ui.custom_zone_class_filters.get(name, set())),
            "forbidden_classes": sorted(ui.forbidden_zone_classes.get(name, set())),
            "forbidden_alerts": sum(1 for alert in ui.forbidden_zone_alerts.values() if alert.get("zone") == name),
            "occupancy_ratio": round(float(ui.zone_occupancy.get(name, 0)), 4),
        })
    stops = [dict(alert) for alert in ui.stationary_alerts.values()]
    forbidden = [dict(alert) for alert in ui.forbidden_zone_alerts.values()]
    wrong_way = [dict(alert) for alert in ui.line_wrong_way_alerts.values()]
    perf = list(ui.perf_history)
    height, width = ui.frame.shape[:2] if ui.frame is not None else (0, 0)
    media = available_media()
    source_text = str(ui.source or "")
    source_option = source_text if source_text in media["videos"] else Path(source_text or "Aucune source").name
    return {
        "source": str(ui.source or ""),
        "source_name": Path(str(ui.source or "Aucune source")).name,
        "source_option": source_option,
        "model": Path(ui.weights.get()).name,
        "model_path": ui.weights.get(),
        "model_options": media["models"],
        "video_options": media["videos"],
        "zone_options": [NO_ZONES, *media["zones"]],
        "profile_name": getattr(ui, "_last_loaded_profile", None) or NO_ZONES,
        "frame_size": [width, height],
        "frame_index": int(getattr(ui, "index", 0)),
        "status": ui.status.get(),
        "running": bool(ui.running),
        "fps": round(float(ui.processing_fps), 1),
        "gpu": int(ui.gpu_util),
        "objects": int(len(tracked)) if tracked is not None else 0,
        "classes": class_counts,
        "lines": line_counts,
        "zones": zones,
        "stops": stops,
        "forbidden_alerts": forbidden,
        "wrong_way_alerts": wrong_way,
        "telegram_status": ui.telegram_status_var.get(),
        "confidence": ui.detection_confidence(),
        "selected_classes": [key for key, value in ui.class_selection.items() if value.get()],
        "annotation_style": ui.annotation_style.get(),
        "annotation_red": bool(ui.annotation_red.get()),
        "labels": bool(ui.show_detection_labels.get()) if getattr(ui, "show_detection_labels", None) else True,
        "traces": bool(ui.show_traces.get()),
        "speed_labels": bool(ui.show_speed_labels.get()),
        "speed_calibrated": ui.speed_transform is not None,
        "crop_click": bool(ui.crop_click_enabled.get()),
        "adaptive": config.model_dump(),
        "location": ui.camera_location_var.get(),
        "latitude": ui.map_lat_var.get(),
        "longitude": ui.map_lon_var.get(),
        "metrics": {direction: item.model_dump() for direction, item in ui.zone_metrics.items()},
        "routes": {f"{origin}>{destination}": len(ui.routes[(origin, destination)]) for origin in DIRECTIONS for destination in DIRECTIONS},
        "average_traversal_s": round(float(ui.average_traversal_seconds), 2),
        "total_crossed": int(ui.total_crossed_vehicles),
        "recording": bool(ui.writer is not None),
        "recording_path": str(ui.recording_path or ""),
        "performance": perf[-60:],
    }


@app.get("/", response_class=HTMLResponse)
def home():
    return FileResponse(ROOT / "web" / "index.html")


@app.get("/map", response_class=HTMLResponse)
def map_page():
    return FileResponse(ROOT / "camera_map.html")


@app.get("/api/state")
async def get_state():
    return await asyncio.to_thread(on_ui_thread, state_snapshot)


@app.get("/api/zones")
async def get_zones():
    return await asyncio.to_thread(on_ui_thread, current_profile)


@app.get("/api/frame.jpg")
async def frame_jpeg():
    def encode():
        if ui is None or ui.frame is None:
            return None
        frame = ui.frame.copy()
        scale = min(1.0, 1440 / max(frame.shape[:2]))
        if scale < 1:
            frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        ok, output = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 84])
        return output.tobytes() if ok else None
    data = await asyncio.to_thread(on_ui_thread, encode)
    if data is None:
        raise HTTPException(404, "Aucune image chargée")
    return StreamingResponse(iter([data]), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


async def mjpeg_frames():
    last = None
    while True:
        try:
            def encode_if_changed():
                if ui is None or ui.frame is None:
                    return None, None
                frame = ui.frame
                key = (id(frame), ui.index)
                if key == last:
                    return key, None
                copy = frame.copy()
                scale = min(1.0, 1280 / max(copy.shape[:2]))
                if scale < 1:
                    copy = cv2.resize(copy, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                ok, encoded = cv2.imencode(".jpg", copy, [cv2.IMWRITE_JPEG_QUALITY, 82])
                return key, encoded.tobytes() if ok else None
            key, data = await asyncio.to_thread(on_ui_thread, encode_if_changed)
            if data:
                last = key
                yield b"--frame\r\nContent-Type: image/jpeg\r\nCache-Control: no-store\r\n\r\n" + data + b"\r\n"
        except (RuntimeError, TimeoutError):
            pass
        await asyncio.sleep(0.035)


@app.get("/api/stream.mjpg")
async def video_stream():
    return StreamingResponse(mjpeg_frames(), media_type="multipart/x-mixed-replace; boundary=frame", headers={"Cache-Control": "no-store, no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/control")
async def control(request: ControlRequest):
    def apply():
        assert ui is not None
        action, payload = request.action, request.payload
        if action == "load_source":
            source = str(payload.get("source", "")).strip()
            if not source:
                raise ValueError("Sélectionnez un fichier ou une caméra.")
            if source.startswith(("rtsp://", "http://", "https://", "udp://", CAMERA_PREFIX)):
                resolved = source
            elif source == "Caméra USB (direct)":
                resolved = os.environ.get("TRICOLOR_CAMERA_URL", "")
            else:
                resolved_path = (DATA_DIR / Path(source).name).resolve()
                if resolved_path.parent != DATA_DIR.resolve() or not resolved_path.is_file():
                    raise ValueError("Cette source n’existe pas dans les médias importés.")
                resolved = str(resolved_path)
            profile_name = str(payload.get("profile", NO_ZONES))
            profile_path = "" if profile_name == NO_ZONES else str((ZONE_DIR / Path(profile_name).name).resolve())
            if profile_path and not Path(profile_path).is_file():
                raise ValueError("Profil de zones introuvable.")
            ui.load_video(resolved, profile_path)
            return {"ok": True, "status": ui.status.get()}
        if action == "load_profile":
            profile_name = str(payload.get("profile", "")).strip()
            if profile_name == NO_ZONES:
                ui._clear_all_zones()
                ui._last_loaded_profile = None
            else:
                profile_path = (ZONE_DIR / Path(profile_name).name).resolve()
                if profile_path.parent != ZONE_DIR.resolve() or not profile_path.is_file():
                    raise ValueError("Profil de zones introuvable.")
                ui.load_zones(profile_path)
                ui._last_loaded_profile = profile_path.name
            ui.draw()
        elif action == "zone_settings":
            name = str(payload.get("name", "")).strip()
            if name not in ui.custom_zones:
                raise ValueError("Sélectionnez une zone personnalisée.")
            profile = current_profile()
            named = bool(payload.get("named"))
            forbidden = bool(payload.get("forbidden"))
            if not named and not forbidden:
                raise ValueError("Choisissez Zone nommée, Zone interdite, ou les deux.")
            profile["named_zones"] = [z for z in profile["named_zones"] if z != name]
            profile["forbidden_zones"] = [z for z in profile["forbidden_zones"] if z != name]
            if named:
                profile["named_zones"].append(name)
                profile["stationary_thresholds"][name] = float(payload.get("stationary_threshold", 6))
                profile["zone_vehicle_thresholds"][name] = int(payload.get("capacity", 20))
                profile["custom_zone_classes"][name] = list(payload.get("named_classes", []))
            else:
                profile["stationary_thresholds"].pop(name, None)
                profile["zone_vehicle_thresholds"].pop(name, None)
                profile["custom_zone_classes"].pop(name, None)
            if forbidden:
                profile["forbidden_zones"].append(name)
                profile["forbidden_thresholds"][name] = float(payload.get("forbidden_threshold", 6))
                profile["forbidden_zone_classes"][name] = list(payload.get("forbidden_classes", []))
            else:
                profile["forbidden_thresholds"].pop(name, None)
                profile["forbidden_zone_classes"].pop(name, None)
            filename = str(payload.get("filename") or getattr(ui, "_last_loaded_profile", None) or "zones_web.json")
            safe_name = Path(filename).name
            if not safe_name.lower().endswith(".json"):
                raise ValueError("Le profil doit être un fichier JSON.")
            target = ZONE_DIR / safe_name
            checked = __import__("app").ZoneProfile.model_validate(profile)
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_suffix(".tmp")
            temp.write_text(json.dumps(checked.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(target)
            ui.load_zones(target)
            ui._last_loaded_profile = target.name
        elif action == "select_model":
            name = Path(str(payload.get("model", ""))).name
            if name not in ui.asset_names({".pt", ".onnx", ".engine"}):
                raise ValueError("Modèle introuvable dans les médias.")
            ui.select_model(name)
        elif action == "start":
            if ui.cap is None:
                raise ValueError("Chargez d’abord une vidéo ou une caméra.")
            if ui.model is None and not torch.cuda.is_available():
                raise RuntimeError("CUDA n’est pas disponible dans le conteneur.")
            ui.start()
        elif action == "pause":
            ui.pause()
        elif action == "reset":
            ui.reset()
            ui.draw()
        elif action == "record":
            ui.toggle_recording()
        elif action == "manual_alert":
            ui.send_manual_stop_alert()
        elif action == "select_track":
            if not ui.crop_click_enabled.get():
                raise ValueError("Activez d’abord « Crop au clic » dans les réglages.")
            detections = ui.tracked_for_click
            if detections is None or detections.tracker_id is None:
                raise ValueError("Aucun objet suivi dans l’image actuelle.")
            x, y = float(payload["x"]), float(payload["y"])
            ui.selected_track_id = None
            for index, box in enumerate(detections.xyxy):
                x1, y1, x2, y2 = map(float, box)
                if x1 <= x <= x2 and y1 <= y <= y2:
                    track_id = int(detections.tracker_id[index])
                    if track_id >= 0:
                        ui.selected_track_id = track_id
                        break
            if ui.selected_track_id is None:
                raise ValueError("Cliquez directement sur un objet détecté.")
            ui.status.set(f"Objet #{ui.selected_track_id} sélectionné : crop actif.")
            ui.draw()
        elif action == "save_config":
            values = payload
            for key, var in (("camera_vehicle_threshold", ui.camera_vehicle_threshold_var), ("max_vehicles", ui.max_vehicles_var), ("max_wait", ui.max_wait_var), ("min_green", ui.min_green_var), ("max_green", ui.max_green_var), ("yellow_time", ui.yellow_time_var), ("all_red_time", ui.all_red_time_var), ("stationary_alert_delay", ui.stationary_alert_delay_var), ("telegram_reminder_interval", ui.telegram_reminder_interval_var)):
                if key in values:
                    var.set(str(values[key]))
            if "telegram_alerts_enabled" in values:
                ui.telegram_alerts_enabled.set(bool(values["telegram_alerts_enabled"]))
            if "camera_location" in values:
                ui.camera_location_var.set(str(values["camera_location"])[:160])
            ui.save_control_config()
            ui._save_camera_location()
        elif action == "options":
            values = payload
            if "confidence" in values:
                ui.confidence_var.set(str(values["confidence"]))
            if "classes" in values:
                selected = set(values["classes"])
                for name, var in ui.class_selection.items():
                    var.set(name in selected)
            if "annotation_style" in values:
                allowed = {"Actuelle", "Boîtes", "Boîtes arrondies", "Points", "Triangles", "Carte de chaleur"}
                style = str(values["annotation_style"])
                if style not in allowed:
                    raise ValueError("Style d’annotation inconnu.")
                ui.annotation_style.set(style)
            for key, var in (("labels", ui.show_detection_labels), ("traces", ui.show_traces), ("speed_labels", ui.show_speed_labels), ("crop_click", ui.crop_click_enabled)):
                if key in values:
                    var.set(bool(values[key]))
            if "annotation_red" in values:
                ui.annotation_red.set(bool(values["annotation_red"]))
                ui.apply_annotation_colors()
            ui.draw()
        elif action == "camera_location":
            ui._set_camera_map_location(float(payload["latitude"]), float(payload["longitude"]), str(payload.get("place", "")))
        else:
            raise ValueError("Commande inconnue.")
        return {"ok": True, "status": ui.status.get()}
    try:
        result = await asyncio.to_thread(on_ui_thread, apply)
        return result
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@app.post("/api/zones")
async def save_zones(request: ZoneProfileRequest):
    if not request.filename.lower().endswith(".json"):
        raise HTTPException(400, "Le profil doit être un fichier JSON.")
    safe_name = Path(request.filename).name
    destination = ZONE_DIR / safe_name
    def persist():
        assert ui is not None
        profile = request.profile
        height, width = ui.frame.shape[:2] if ui.frame is not None else (int(profile.get("size", [0, 0])[1]), int(profile.get("size", [0, 0])[0]))
        profile["size"] = [int(width), int(height)]
        checked = __import__("app").ZoneProfile.model_validate(profile)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp = destination.with_suffix(".tmp")
        temp.write_text(json.dumps(checked.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(destination)
        ui.load_zones(destination)
        ui._last_loaded_profile = destination.name
        ui._refresh_zone_selector()
        return {"ok": True, "filename": destination.name, "status": ui.status.get()}
    try:
        return await asyncio.to_thread(on_ui_thread, persist)
    except Exception as exc:
        raise HTTPException(400, f"Profil refusé : {exc}") from exc


@app.post("/api/upload/{kind}")
async def upload_media(kind: str, file: UploadFile = File(...)):
    allowed = {"video": set(VIDEO_EXTENSIONS), "model": {".engine", ".onnx", ".pt"}, "profile": {".json"}}
    if kind not in allowed:
        raise HTTPException(404, "Type de fichier non pris en charge.")
    filename = Path(file.filename or "").name
    suffix = Path(filename).suffix.lower()
    if suffix not in allowed[kind] or not filename:
        raise HTTPException(400, "Extension de fichier non autorisée.")
    target_dir = ZONE_DIR if kind == "profile" else DATA_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    destination = target_dir / filename
    size = 0
    with destination.open("wb") as output:
        while block := await file.read(1024 * 1024):
            size += len(block)
            if size > 12 * 1024 * 1024 * 1024:
                destination.unlink(missing_ok=True)
                raise HTTPException(413, "Fichier trop volumineux (limite 12 Go).")
            output.write(block)
    return {"ok": True, "filename": filename, "size": size}


@app.get("/api/cameras")
def cameras_read():
    try:
        cameras = json.loads(CAMERAS_PATH.read_text(encoding="utf-8"))
        if not isinstance(cameras, list):
            cameras = []
    except (OSError, json.JSONDecodeError):
        cameras = []
    live_path = Path("/tmp/tricolor-map/live.json")
    try:
        active = json.loads(live_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        active = None
    return {"cameras": cameras, "active": active}


@app.post("/api/cameras")
async def cameras_write(item: dict[str, Any]):
    try:
        name = str(item.get("name", "")).strip()[:80]
        source = str(item.get("source", "")).strip()[:400]
        latitude, longitude = float(item["latitude"]), float(item["longitude"])
        if not name or not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError("Nom ou coordonnées invalides.")
        camera_id = str(item.get("id") or f"cam-{int(time.time() * 1000)}")
        CAMERAS_PATH.parent.mkdir(parents=True, exist_ok=True)
        try:
            cameras = json.loads(CAMERAS_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            cameras = []
        camera = {"id": camera_id, "name": name, "source": source, "latitude": latitude, "longitude": longitude, "place": str(item.get("place", "")).strip()[:160]}
        cameras = [entry for entry in cameras if str(entry.get("id")) != camera_id]
        cameras.append(camera)
        temp = CAMERAS_PATH.with_suffix(".tmp")
        temp.write_text(json.dumps(cameras, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(CAMERAS_PATH)
        return {"ok": True, "camera": camera}
    except (ValueError, KeyError) as exc:
        raise HTTPException(400, str(exc)) from exc


@app.delete("/api/cameras")
def cameras_delete(id: str):
    if not id or len(id) > 64 or any(not (char.isalnum() or char in "-_") for char in id):
        raise HTTPException(400, "Identifiant caméra invalide.")
    try:
        cameras = json.loads(CAMERAS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        cameras = []
    remaining = [item for item in cameras if str(item.get("id")) != id]
    if len(remaining) == len(cameras):
        raise HTTPException(404, "Caméra absente.")
    CAMERAS_PATH.write_text(json.dumps(remaining, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True}


@app.get("/api/recordings")
def recordings():
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted((path for path in EXPORT_DIR.iterdir() if path.is_file() and path.suffix.lower() in {".mp4", ".webm", ".mov"}), key=lambda item: item.stat().st_mtime, reverse=True)
    return [{"name": p.name, "size": p.stat().st_size, "modified": p.stat().st_mtime, "url": f"/recordings/{quote(p.name)}"} for p in files]


@app.get("/recordings/{filename:path}")
def play_recording(filename: str, download: bool = False):
    if Path(filename).name != filename or filename in {".", ".."}:
        raise HTTPException(400, "Nom de fichier invalide.")
    path = (EXPORT_DIR / filename).resolve()
    if path.parent != EXPORT_DIR.resolve() or not path.is_file() or path.suffix.lower() not in {".mp4", ".webm", ".mov"}:
        raise HTTPException(404, "Enregistrement introuvable.")
    return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream", filename=path.name if download else None, content_disposition_type="attachment" if download else "inline")


@app.websocket("/api/live")
async def live_status(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            state = await asyncio.to_thread(on_ui_thread, state_snapshot)
            await websocket.send_json(state)
            await asyncio.sleep(0.35)
    except (WebSocketDisconnect, RuntimeError, TimeoutError):
        return


def serve():
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="warning", access_log=False)


def main():
    global ui, ui_thread_id
    ctk.set_appearance_mode("dark")
    ui_thread_id = threading.get_ident()
    ui = ModernDemo()
    ui.title("Tricolor AI Engine · interface web")
    # Keep the existing inference and supervision engine alive; operators use only
    # the browser. This compatibility host is not exposed through the UI.
    ui.withdraw()
    threading.Thread(target=serve, name="tricolor-fastapi", daemon=True).start()
    ui.mainloop()


if __name__ == "__main__":
    main()

