"""FastAPI shell for the browser interface; inference remains in the local Python engine."""
from __future__ import annotations

import asyncio
from collections import deque
import re
import hashlib
import json
import mimetypes
import os
import sqlite3
from datetime import datetime
import tempfile
import requests
import subprocess
import threading
import time
from concurrent.futures import Future
from pathlib import Path
from typing import Any, Callable, TypeVar
from urllib.parse import quote

import customtkinter as ctk
import cv2
import numpy as np
import torch
import uvicorn
from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from traffic_api_models import AssetRenameRequest, ControlRequest, LineCountSnapshot, ZoneProfileRequest

from traffic_capture import CAMERA_PREFIX, VIDEO_EXTENSIONS, discover_camera_sources
from traffic_models import AdaptiveConfig, DIRECTIONS, NO_ZONES, ZoneProfile, approach_polygons, read_interface_language, telegram_report_caption
from traffic_models import CameraRepository, ReportRepository, camera_country_at
from app_modern import ModernDemo
from traffic_analyses import AnalysisRegistry, AnalysisRequest


ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("TRICOLOR_DATA_DIR", "/data"))
ZONE_DIR = Path(os.environ.get("TRICOLOR_ZONE_DIR", "/data_zone"))
EXPORT_DIR = Path(os.environ.get("TRICOLOR_EXPORT_DIR", "/exports"))
CONFIG_PATH = Path(os.environ.get("TRICOLOR_CONFIG", "/root/.config/tricolorai/control_config.json"))
LANGUAGE_PATH = Path(os.environ.setdefault("TRICOLOR_INTERFACE_LANGUAGE_PATH", str(CONFIG_PATH.parent / "interface-language")))
CAMERAS_PATH = CONFIG_PATH.parent / "cameras.json"
CAMERA_TELEGRAM_DIR = Path(os.environ.setdefault(
    "TRICOLOR_CAMERA_TELEGRAM_DIR", str(CONFIG_PATH.parent / "camera-telegram")
))
IS_WORKER = os.environ.get("TRICOLOR_ANALYSIS_WORKER") == "1"
os.environ.setdefault("TRICOLOR_JOURNAL_PATH", str(EXPORT_DIR / "traffic-journal.sqlite3"))
camera_repository = CameraRepository(Path(os.environ["TRICOLOR_JOURNAL_PATH"]), CAMERAS_PATH)
MAP_LIVE_DIR = Path(os.environ.get("TRICOLOR_MAP_LIVE_DIR", "/tmp/tricolor-map"))
analyses = AnalysisRegistry(Path(__file__).resolve(), CONFIG_PATH, EXPORT_DIR)
PRIVATE_ZONE_DIR = CONFIG_PATH.parent / "zone_overrides" if IS_WORKER else ZONE_DIR


def load_profile_path(name: str) -> Path:
    shared = (ZONE_DIR / Path(name).name).resolve()
    if shared.parent != ZONE_DIR.resolve() or not shared.is_file():
        raise ValueError("Profil de zones introuvable.")
    private = PRIVATE_ZONE_DIR / shared.name
    return private if private.is_file() else shared


def save_profile_path(name: str, *, applied: bool) -> Path:
    if IS_WORKER and applied:
        return PRIVATE_ZONE_DIR / name
    path = ZONE_DIR / name
    if IS_WORKER and path.exists() and not name.endswith(
        "_" + os.environ.get("TRICOLOR_ANALYSIS_CAMERA_ID", "") + "_map.json"
    ):
        raise ValueError("Ce profil existe déjà. Choisissez un nouveau nom pour cette caméra.")
    return path


app = FastAPI(title="Tricolor AI Local Control", docs_url=None, redoc_url=None)
app.mount("/web", StaticFiles(directory=ROOT / "web"), name="web")
ui: ModernDemo | None = None
ui_thread_id: int | None = None


ResultT = TypeVar("ResultT")

def on_ui_thread(callback: Callable[[], ResultT], timeout: float = 30.0) -> ResultT:
    """Run all Tk variables and engine controls on their owning event-loop thread."""
    if ui is None:
        raise RuntimeError("Le moteur Tricolor n’est pas initialisé.")
    if threading.get_ident() == ui_thread_id:
        return callback()
    future: Future[ResultT] = Future()

    def invoke() -> None:
        if not future.set_running_or_notify_cancel():
            return
        try:
            future.set_result(callback())
        except Exception as exc:
            future.set_exception(exc)

    ui.after(0, invoke)
    try:
        return future.result(timeout)
    except TimeoutError as exc:
        if future.done():
            raise
        future.cancel()
        raise TimeoutError("Le moteur est occupé et n’a pas répondu à temps.") from exc


def available_media() -> dict[str, list[str]]:
    if ui is None:
        return {"models": [], "videos": [], "zones": []}
    models = ui.asset_names({".pt", ".onnx", ".engine"})
    videos = ui.asset_names(VIDEO_EXTENSIONS)
    videos.extend(source for source in discover_camera_sources() if source not in videos)
    if os.environ.get("TRICOLOR_CAMERA_URL"):
        videos.insert(0, "Caméra USB (direct)")
    zones = ui.zone_profile_names()
    return {"models": models, "videos": videos, "zones": zones}


def current_profile() -> dict[str, Any]:
    assert ui is not None
    height, width = ui.frame.shape[:2] if ui.frame is not None else (0, 0)
    return {
        "size": [width, height],
        "source_name": Path(str(ui.source or "")).name if ui.source else None,
        "zones": ui.zones,
        "custom_zones": ui.custom_zones,
        "named_zones": sorted(ui.named_zone_names),
        "parking_zones": sorted(ui.parking_zones),
        "custom_zone_classes": {key: sorted(value) for key, value in ui.custom_zone_class_filters.items()},
        "forbidden_zone_classes": {key: sorted(value) for key, value in ui.forbidden_zone_classes.items()},
        "forbidden_zones": sorted(ui.forbidden_zone_names),
        "stationary_thresholds": ui.stationary_thresholds,
        "zone_vehicle_thresholds": ui.zone_vehicle_thresholds,
        "forbidden_thresholds": ui.forbidden_thresholds,
        "forbidden_distance_px": ui.forbidden_distance_px,
        "count_lines": ui.count_lines,
        "count_line_directions": ui.count_line_directions,
        "count_line_classes": {name: sorted(values) for name, values in ui.count_line_classes.items() if name in ui.count_lines},
        "wrong_way_lines": sorted(ui.wrong_way_lines),
        "illegal_movements": sorted(ui.illegal_movements),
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
        incoming = ui.class_counts(counter.in_count_per_class)
        outgoing = ui.class_counts(counter.out_count_per_class)
        line_counts[name] = LineCountSnapshot(
            **{
                "in": incoming,
                "in_total": sum(int(value) for value in incoming.values()),
                "out": outgoing,
                "out_total": sum(int(value) for value in outgoing.values()),
                "normal_direction": ui.count_line_directions.get(name, "in"),
                "wrong_way_enabled": name in ui.wrong_way_lines,
            }
        ).model_dump(by_alias=True)
    zones = []
    for name, polygon in ui.rule_polygons().items():
        metrics = ui.custom_zone_metrics.get(name)
        zone_classes: dict[str, int] = {}
        if tracked is not None and tracked.class_id is not None and ui.model is not None and len(polygon) >= 3:
            names = getattr(ui.model, "names", {})
            polygon_array = np.asarray(polygon, dtype=np.float32)
            for index, (x1, y1, x2, y2) in enumerate(tracked.xyxy):
                # Use the same bottom-center anchor as the inference zone mask.
                foot = (float((x1 + x2) / 2), float(y2))
                if cv2.pointPolygonTest(polygon_array, foot, False) < 0:
                    continue
                class_id = int(tracked.class_id[index])
                raw_name = names.get(class_id, str(class_id)) if isinstance(names, dict) else names[class_id]
                class_name = str(raw_name).lower().strip()
                class_name = {"camion": "truck", "motorcycle": "motorcycle", "motorbike": "motorcycle",
                              "moto": "motorcycle", "bike": "motorcycle", "personne": "person",
                              "human": "person", "men": "person", "voiture": "car"}.get(class_name, class_name)
                zone_classes[class_name] = zone_classes.get(class_name, 0) + 1
        parking = ui.parking_snapshot(name, recent_limit=100) if name in ui.parking_zones else None
        if parking is not None:
            zone_classes = parking["classes"]
        zones.append({
            "name": name,
            "points": polygon,
            "parking": parking is not None,
            "parking_entries": parking["entries"] if parking else 0,
            "parking_vehicles": parking["vehicles"] if parking else [],
            "named": name in ui.named_zone_names,
            "forbidden": name in ui.forbidden_zone_names,
            "present": sum(zone_classes.values()),
            "classes": zone_classes,
            "capacity": parking["capacity"] if parking else int(ui.zone_vehicle_thresholds.get(name, config.max_vehicles)),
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
    waits = [dict(alert) for alert in ui.zone_wait_alerts.values()]
    slowdown_alerts = [dict(alert) for alert in ui.slowdowns.alerts.values()]
    for event in [*stops, *forbidden, *wrong_way, *waits, *slowdown_alerts]:
        image_name = event.get("image_file") or ui.event_snapshot_files.get(str(event.get("event_key", "")))
        if image_name:
            event["image_file"] = image_name
            event["image_url"] = f"/api/evidence/{quote(str(image_name))}"
            clip_name = Path(image_name).with_suffix(".mp4").name
            event.pop("video_url", None)
            if (EXPORT_DIR / "alertes" / clip_name).is_file():
                event["video_url"] = f"/api/evidence/{quote(clip_name)}"
        else:
            event["image_url"] = f"/api/events/{quote(str(event.get('event_key', '')), safe='')}/image.jpg"
    perf = list(ui.perf_history)
    height, width = ui.frame.shape[:2] if ui.frame is not None else (0, 0)
    media = available_media()
    source_text = str(ui.source or "")
    source_option = source_text if source_text in media["videos"] else Path(source_text or "Aucune source").name
    if source_text and source_text == os.environ.get("TRICOLOR_CAMERA_URL"):
        source_option = "Caméra USB (direct)"
    capacity_source, capacity_events = getattr(ui, "latest_capacity_events", ("", []))
    if capacity_source != str(ui.source or ""):
        capacity_events = []
    capacity_events = [dict(event) for event in capacity_events]
    for event in capacity_events:
        if event.get("image"):
            clip_name = Path(event["image"]).with_suffix(".mp4").name
            if (EXPORT_DIR / "alertes" / clip_name).is_file():
                event["video_url"] = f"/api/evidence/{quote(clip_name)}"
    return {
        "camera_id": os.environ.get("TRICOLOR_ANALYSIS_CAMERA_ID") or None,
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
        "capacity_events": capacity_events,
        "wrong_way_alerts": wrong_way,
        "zone_wait_alerts": waits,
        "telegram_status": ui.telegram_status_var.get(),
        "confidence": ui.detection_confidence(),
        "selected_classes": [key for key, value in ui.class_selection.items() if value.get()],
        "annotation_style": ui.annotation_style.get(),
        "label_size_percent": ui.label_size_percent,
        "marker_size_percent": ui.marker_size_percent,
        "marker_glow_enabled": ui.marker_glow_enabled,
        "marker_glow_percent": ui.marker_glow_percent,
        "line_count_size_percent": ui.line_count_size_percent,
        "line_count_label_style": ui.line_count_label_style,
        "line_count_thickness": ui.line_count_thickness,
        "count_line_stroke": ui.count_line_stroke,
        "annotation_red": bool(ui.annotation_red.get()),
        "annotation_palette": ui.annotation_palette.get(),
        "labels": bool(ui.show_detection_labels.get()) if getattr(ui, "show_detection_labels", None) else True,
        "traces": bool(ui.show_traces.get()),
        "speed_labels": bool(ui.show_speed_labels.get()),
        "speed_calibrated": ui.speed_transform is not None,
        "speed_approximate": bool(ui.speed_calibration.get("approximate")),
        "crop_click": bool(ui.crop_click_enabled.get()),
        "slowdown_heatmap_opacity": ui.slowdown_heatmap_opacity_by_source.get(str(ui.source), 0),
        "slowdowns": {name: lane.current for name, lane in ui.slowdowns.lanes.items()},
        "slowdown_alerts": slowdown_alerts,
        "video_layer": ui.video_layers.options.copy(),
        "video_layer_movement": ui.video_layers.movement_stats(),
        "video_layer_lines": list(ui.line_counters),
        "video_layer_lanes": [*(f"Voie {direction}" for direction in DIRECTIONS), *ui.custom_zone_detectors],
        "person_blur": bool(ui.source) and ui.person_blur_by_source.get(str(ui.source), True),
        "adaptive": config.model_dump(),
        "location": ui.camera_location_var.get(),
        "latitude": ui.map_lat_var.get(),
        "longitude": ui.map_lon_var.get(),
        "metrics": {direction: item.model_dump() for direction, item in ui.zone_metrics.items()},
        "route_classes": {f"{origin}>{dest}": dict(counts) for (origin, dest), counts in ui.route_classes.items()},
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


@app.get("/map")
def map_page_redirect():
    return RedirectResponse(url="/#map", status_code=307)


@app.get("/map/embed", response_class=HTMLResponse)
def map_page():
    return FileResponse(ROOT / "camera_map.html", headers={"Cache-Control": "no-store, no-cache, must-revalidate"})


def hardware_snapshot():
    import csv
    import platform
    import shutil
    import subprocess

    result = {"system": platform.system(), "architecture": platform.machine(),
              "logical_cpus": os.cpu_count(), "memory": None, "load": None,
              "storage": {}, "gpus": None}
    try:
        wanted = {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, _, value = line.partition(":")
            if key in wanted:
                info[key] = int(value.split()[0]) * 1024
        result["memory"] = {
            "total": info["MemTotal"], "available": info["MemAvailable"],
            "swap_total": info["SwapTotal"], "swap_free": info["SwapFree"],
        }
        result["load"] = os.getloadavg()
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    for key, path in (("data", DATA_DIR), ("zones", ZONE_DIR), ("exports", EXPORT_DIR)):
        try:
            disk = shutil.disk_usage(path)
            result["storage"][key] = {"total": disk.total, "free": disk.free}
        except OSError:
            continue
    try:
        query = "name,driver_version,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw"
        output = subprocess.run(
            ["nvidia-smi", "--query-gpu=" + query, "--format=csv,noheader,nounits"],
            capture_output=True, text=True, check=True, timeout=2,
        ).stdout
        keys = ("name", "driver", "utilization", "memory_used_mib", "memory_total_mib", "temperature_c", "power_w")
        result["gpus"] = [dict(zip(keys, (value.strip() for value in row)))
                          for row in csv.reader(output.splitlines()) if len(row) == len(keys)]
    except (OSError, subprocess.SubprocessError):
        pass
    return result


hardware_history = deque(maxlen=8640)
hardware_lock = threading.Lock()
hardware_stop = asyncio.Event()


def hardware_counters():
    ticks = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
    network = [line.split(":", 1) for line in Path("/proc/net/dev").read_text().splitlines()[2:]]
    counters = [values.split() for name, values in network if name.strip() != "lo"]
    return (sum(ticks), ticks[3] + ticks[4], sum(int(x[0]) for x in counters),
            sum(int(x[8]) for x in counters), time.monotonic())


def collect_hardware(previous):
    data = hardware_snapshot()
    data.update(timestamp=time.time(), cpu_percent=None, rx_bytes_s=None, tx_bytes_s=None)
    try:
        now = hardware_counters()
        if previous:
            total, idle, rx, tx, elapsed = [a - b for a, b in zip(now, previous)]
            if total > 0:
                data["cpu_percent"] = round(100 * min(1, max(0, 1 - idle / total)), 1)
            if elapsed > 0:
                data["rx_bytes_s"] = max(0, rx / elapsed)
                data["tx_bytes_s"] = max(0, tx / elapsed)
        previous = now
    except (OSError, ValueError, IndexError):
        previous = None
    with hardware_lock:
        hardware_history.append(data)
    return previous


async def hardware_loop():
    previous = None
    while not hardware_stop.is_set():
        started = time.monotonic()
        previous = await asyncio.to_thread(collect_hardware, previous)
        try:
            await asyncio.wait_for(hardware_stop.wait(), max(0.1, 10 - (time.monotonic() - started)))
        except asyncio.TimeoutError:
            continue


@app.on_event("startup")
async def start_hardware_monitor():
    if not IS_WORKER:
        hardware_stop.clear()
        app.state.hardware_task = asyncio.create_task(hardware_loop())


@app.on_event("shutdown")
async def stop_hardware_monitor():
    task = getattr(app.state, "hardware_task", None)
    if task is not None:
        hardware_stop.set()
        await task


@app.get("/api/hardware")
def hardware_status():
    with hardware_lock:
        current = hardware_history[-1] if hardware_history else None
    return current if current is not None else hardware_snapshot()


@app.get("/api/hardware/history")
def hardware_series(seconds: int = 900):
    cutoff = time.time() - max(60, min(seconds, 86400))
    with hardware_lock:
        records = [sample for sample in hardware_history if sample["timestamp"] >= cutoff]
    stride = max(1, (len(records) + 359) // 360)
    return records[::stride] if stride == 1 else [*records[:-1:stride], records[-1]]


hardware_plot_lock = threading.Lock()


@app.get("/api/hardware/chart.svg")
def hardware_chart(seconds: int = 900, lang: str = "fr"):
    from datetime import datetime, timezone
    from io import BytesIO

    try:
        from matplotlib.backends.backend_svg import FigureCanvasSVG
        from matplotlib.dates import DateFormatter
        from matplotlib.figure import Figure
    except ImportError:
        return Response(status_code=503)

    records = hardware_series(seconds)
    labels = {
        "fr": ("CPU", "RAM", "Disque des exports", "Réseau entrant", "Réseau sortant",
               "GPU", "VRAM", "Température GPU", "Puissance GPU", "En attente de mesures"),
        "en": ("CPU", "RAM", "Export disk", "Network receive", "Network transmit",
               "GPU", "VRAM", "GPU temperature", "GPU power", "Waiting for samples"),
        "pt": ("CPU", "RAM", "Disco de exportações", "Rede recebida", "Rede enviada",
               "GPU", "VRAM", "Temperatura GPU", "Potência GPU", "A aguardar medições"),
    }.get(lang)
    if labels is None:
        labels = ("CPU", "RAM", "Disque des exports", "Réseau entrant", "Réseau sortant",
                  "GPU", "VRAM", "Température GPU", "Puissance GPU", "En attente de mesures")

    def number(value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return float("nan")

    def percentage(used, total):
        return 100 * number(used) / float(total) if number(total) > 0 else float("nan")

    def used(sample, key, total, available):
        value = sample.get(key) or {}
        return percentage(number(value.get(total)) - number(value.get(available)), value.get(total))

    charts = [
        (labels[0], "%", 100, [number(r.get("cpu_percent")) for r in records]),
        (labels[1], "%", 100, [used(r, "memory", "total", "available") for r in records]),
        (labels[2], "%", 100, [used(r.get("storage", {}), "exports", "total", "free") for r in records]),
        (labels[3], "MiB/s", None, [number(r.get("rx_bytes_s")) / 1048576 for r in records]),
        (labels[4], "MiB/s", None, [number(r.get("tx_bytes_s")) / 1048576 for r in records]),
    ]
    latest = records[-1] if records else {}
    for index, gpu in enumerate(latest.get("gpus") or []):
        cards = [(record.get("gpus") or [])[index:index+1] for record in records]
        cards = [row[0] if row else {} for row in cards]
        suffix = f" · {gpu['name']}" if index == 0 else f" · GPU {index + 1}"
        charts.extend([
            (labels[5]+suffix, "%", 100, [number(g.get("utilization")) for g in cards]),
            (labels[6]+suffix, "%", 100, [percentage(g.get("memory_used_mib"), g.get("memory_total_mib")) for g in cards]),
            (labels[7]+suffix, "°C", None, [number(g.get("temperature_c")) for g in cards]),
            (labels[8]+suffix, "W", None, [number(g.get("power_w")) for g in cards]),
        ])

    timestamps = [datetime.fromtimestamp(sample["timestamp"], timezone.utc) for sample in records]
    rows = (len(charts) + 1) // 2
    with hardware_plot_lock:
        fig = Figure(figsize=(12, rows * 2.25), facecolor="#101713", layout="constrained")
        axes = fig.subplots(rows, 2, squeeze=False).flat
        for axis, (title, unit, ceiling, values) in zip(axes, charts):
            axis.set_facecolor("#182019")
            axis.set_title(title, loc="left", color="#f2f5ef", fontsize=10)
            axis.set_ylabel(unit, color="#c6d2c7")
            axis.tick_params(colors="#c6d2c7", labelsize=8)
            axis.grid(alpha=.2)
            axis.xaxis.set_major_formatter(DateFormatter("%H:%M", tz=timezone.utc))
            if ceiling:
                axis.set_ylim(0, ceiling)
            axis.set_xlabel("UTC", color="#c6d2c7", fontsize=8)
            if any(np.isfinite(values)):
                axis.plot(timestamps, values, color="#82ef32", linewidth=1.7, marker="." if len(values) < 3 else None)
            else:
                axis.text(.5, .52, labels[9], ha="center", transform=axis.transAxes, color="#c6d2c7")
        for axis in axes:
            axis.set_visible(False)
        output = BytesIO()
        FigureCanvasSVG(fig).print_svg(output)
    return Response(output.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@app.get("/api/line-analytics")
async def live_line_analytics():
    def snapshot():
        if ui is None:
            return {"lines": {}, "line_passages": []}
        return {
            "source": Path(str(ui.source or "")).name,
            "started_at": ui.report_started_at,
            "duration_seconds": ui.index / max(ui.fps, 1.0),
            "lines": {
                name: {
                    "in_total": int(counter.in_count),
                    "out_total": int(counter.out_count),
                    "in_by_class": ui.class_counts(counter.in_count_per_class),
                    "out_by_class": ui.class_counts(counter.out_count_per_class),
                    "wrong_way_alert_enabled": name in ui.wrong_way_lines,
                }
                for name, counter in ui.line_counters.items()
            },
            "line_passages": None if ui.is_live_source() else list(ui.report_line_passages),
        }
    return await asyncio.to_thread(on_ui_thread, snapshot)


@app.get("/api/interface-language")
def get_interface_language():
    return {"language": read_interface_language(LANGUAGE_PATH)}


@app.put("/api/interface-language")
async def put_interface_language(request: Request):
    body = await request.json()
    value = body.get("language") if isinstance(body, dict) else None
    if value not in ("fr", "en", "pt"):
        raise HTTPException(400, "Langue indisponible.")
    LANGUAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = LANGUAGE_PATH.with_suffix(".tmp")
    temporary.write_text(value, encoding="utf-8")
    temporary.replace(LANGUAGE_PATH)
    return {"language": value}


@app.get("/api/state")
async def get_state():
    return await asyncio.to_thread(on_ui_thread, state_snapshot)


@app.get("/api/zones")
async def get_zones():
    return await asyncio.to_thread(on_ui_thread, current_profile)


@app.get("/api/frame.jpg")
async def frame_jpeg(max_side: int = Query(default=1440, ge=240, le=1440)):
    def encode():
        frame = getattr(ui, "frame", None)
        if frame is None:
            return None
        scale = min(1.0, max_side / max(frame.shape[:2]))
        if scale < 1:
            frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        ok, output = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 84])
        return output.tobytes() if ok else None
    data = await asyncio.to_thread(encode)
    if data is None:
        raise HTTPException(404, "Aucune image chargée")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/api/frame.mjpg")
async def frame_mjpeg():
    async def frames():
        while True:
            def encode_latest():
                engine = ui
                frame = getattr(engine, "frame", None) if engine is not None else None
                if frame is None:
                    return None
                frame = frame.copy()
                height, width = frame.shape[:2]
                scale = min(1.0, 960 / max(width, height))
                if scale < 1.0:
                    frame = cv2.resize(frame, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
                ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 76])
                return encoded.tobytes() if ok else None

            try:
                data = await asyncio.to_thread(encode_latest)
            except asyncio.CancelledError:
                raise
            except Exception:
                data = None
            if data is not None:
                yield b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(data)).encode("ascii") + b"\r\n\r\n" + data + b"\r\n"
            await asyncio.sleep(1 / 15)

    return StreamingResponse(
        frames(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate", "X-Accel-Buffering": "no"},
    )


@app.get("/api/events/{event_key}/image.jpg")
async def event_snapshot(event_key: str):
    def encode():
        if ui is None:
            return None
        image = ui.event_snapshots.get(event_key)
        if image is None:
            return None
        ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 88])
        return encoded.tobytes() if ok else None
    data = await asyncio.to_thread(on_ui_thread, encode)
    if data is None:
        raise HTTPException(404, "Image de l’événement indisponible.")
    return StreamingResponse(iter([data]), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


def journal_connection():
    path = Path(os.environ["TRICOLOR_JOURNAL_PATH"])
    if not path.is_file():
        return None
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
    connection.row_factory = sqlite3.Row
    return connection


def require_local_history(request: Request):
    if request.url.hostname not in {"localhost", "127.0.0.1", "::1"} or any(
        header in request.headers for header in ("forwarded", "x-forwarded-for", "x-forwarded-host")
    ):
        raise HTTPException(403, "Ouvrez l’historique depuis Traffic AI en local.")


@app.get("/history")
def history_page(request: Request):
    require_local_history(request)
    return FileResponse(ROOT / "web" / "history.html", headers={"Cache-Control": "no-store"})


@app.get("/api/history")
def history_sessions(request: Request):
    require_local_history(request)
    cameras = {camera["id"]: camera for camera in camera_repository.list()}
    connection = journal_connection()
    if connection is None:
        return []
    try:
        countries = {}
        if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='session_countries'").fetchone():
            countries = dict(connection.execute("SELECT session_id, country FROM session_countries"))
        return [{**row,
                 "country": countries.get(row["id"]) or cameras.get(row["camera_id"], {}).get("country"),
                 "camera_name": cameras.get(row["camera_id"], {}).get("name")}
                for row in connection.execute("SELECT * FROM sessions ORDER BY started_at DESC LIMIT 1000")]
    finally:
        connection.close()


HISTORY_ALERT_TYPES = {
    "APPROCHE ZONE INTERDITE": "Approche d’une zone interdite",
    "ATTENTE MAXIMALE ATTEINTE": "Attente maximale atteinte",
    "VEHICULE IMMOBILE": "Véhicule immobilisé",
    "ZONE INTERDITE": "Zone interdite",
    "SENS INVERSE": "Contresens",
    "MOUVEMENT INTERDIT": "Mouvement interdit",
    "capacity-frame": "Seuil de congestion atteint",
    "capacity-zone": "Zone nommée saturée",
    "capacity-parking": "Parking complet",
    "RALENTISSEMENT PERSISTANT": "Ralentissement persistant",
}




@app.get("/api/history/vehicle-calendar")
def history_vehicle_calendar(request: Request, camera: str = "", country: str = ""):
    require_local_history(request)
    connection = journal_connection()
    if connection is None:
        return []
    try:
        rows = connection.execute("""
            SELECT s.id AS session_id, s.camera_id, substr(e.processed_at_utc, 1, 13) AS hour,
                   json_extract(e.payload_json, '$.class') AS category, count(*) AS count
            FROM events e JOIN sessions s ON s.id = e.session_id
            WHERE e.kind = 'vehicle_detection' AND s.source = 'live'
              AND (? = '' OR coalesce(nullif(s.camera_id, ''), s.location) = ?)
            GROUP BY s.id, hour, category ORDER BY hour, category
        """, (camera, camera))
        snapshots = {}
        if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='session_countries'").fetchone():
            snapshots = dict(connection.execute("SELECT session_id, country FROM session_countries"))
        camera_countries = {item["id"]: item.get("country") for item in camera_repository.list()} if country else {}
        return [{"hour": row["hour"], "category": row["category"], "count": row["count"]} for row in rows
                if not country or country == (snapshots.get(row["session_id"]) or camera_countries.get(row["camera_id"]) or "unknown")]
    finally:
        connection.close()


@app.get("/api/history/{session_id}")
def history_session(request: Request, session_id: str, scope: str = "", category: str = "",
                    kind: str = "", alert_type: str = "", telegram: str = "", start: float | None = None, end: float | None = None,
                    offset: int = Query(0, ge=0), bucket: int = Query(60, ge=1, le=3600)):
    require_local_history(request)
    connection = journal_connection()
    if connection is None:
        raise HTTPException(404, "Aucune analyse enregistrée.")
    try:
        session = connection.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        if session is None:
            raise HTTPException(404, "Analyse introuvable.")
        session = dict(session)
        attempts = {}
        if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='telegram_attempts'").fetchone():
            for row in connection.execute(
                "SELECT event_key, attempted_at, status, error FROM telegram_attempts WHERE session_id=? ORDER BY id",
                (session_id,),
            ):
                attempt = dict(row)
                attempts.setdefault(attempt.pop("event_key"), []).append(attempt)
        scopes, categories, types = set(), set(), set()
        alert_types = dict(HISTORY_ALERT_TYPES)
        report_url = None
        lines, zones, periods, alerts, profiles = {}, {}, {}, {}, set()
        events, total, crossings, visits, total_alerts = [], 0, 0, 0, 0
        chart_crossings, chart_zones, chart_movements = [], [], []
        chart_detections = []
        last_crossing = {}
        chart_end = 1
        for row in connection.execute("SELECT * FROM events WHERE session_id=? ORDER BY frame, rowid", (session_id,)):
            event = dict(row)
            payload = json.loads(event.pop("payload_json"))
            name = payload.get("line") or payload.get("zone") or ""
            label = payload.get("class") or ""
            event_type = event["kind"]
            if event_type == "report" and payload.get("file"):
                path = Path(payload["file"]).resolve()
                if path.parent == (EXPORT_DIR / "rapports").resolve():
                    report_url = f"/api/reports/{quote(path.name)}/content"
                elif path.parent.name == "rapports" and path.parent.parent.parent == (EXPORT_DIR / "analyses").resolve():
                    report_url = f"/api/analysis-archives/{quote(path.parent.parent.name)}/{quote(path.name)}"
            alert_code = payload.get("type") or "Alerte" if event_type == "alert" else ""
            delivery = []
            if alert_code:
                alert_types.setdefault(alert_code, alert_code)
                delivery = attempts.get(payload.get("event_key"), [])
            delivery_status = delivery[-1]["status"] if delivery else "unrecorded"
            if name:
                scopes.add(name)
            if label:
                categories.add(label)
            types.add(event_type)
            seconds = event["video_seconds"]
            if seconds is None:
                seconds = max(0, (datetime.fromisoformat(event["processed_at_utc"]) -
                                  datetime.fromisoformat(session["started_at"])).total_seconds())
            chart_end = max(chart_end, int(seconds) + 1)
            track = payload.get("track_id")
            direction = payload.get("direction")
            if event_type == "vehicle_detection":
                chart_detections.append({"t": seconds, "cls": label, "id": track})
            if event_type == "line_crossing" and name and direction in ("in", "out"):
                chart_crossings.append({"t": seconds, "line": name, "dir": direction.upper(),
                                        "cls": label, "id": track})
                if track is not None:
                    key = (event["profile_version"], track)
                    previous = last_crossing.get(key)
                    if previous and previous["line"] != name and previous["t"] < seconds:
                        chart_movements.append({"t": seconds, "from": previous["line"], "to": name,
                                                "cls": label, "id": track, "dur": seconds - previous["t"]})
                    last_crossing[key] = chart_crossings[-1]
            elif event_type in ("zone_entry", "zone_exit") and name:
                chart_zones.append({"t": seconds, "zone": name, "cls": label, "id": track,
                                    "type": "enter" if event_type == "zone_entry" else "exit"})
            if ((scope and scope != name) or (category and category != label) or
                (kind and kind != event_type) or (alert_type and alert_type != alert_code) or
                (telegram and (not alert_code or telegram != delivery_status)) or
                (start is not None and seconds < start) or
                (end is not None and seconds > end)):
                continue
            total += 1
            profiles.add(event["profile_version"])
            if event_type == "line_crossing":
                crossings += 1
                direction = payload.get("direction", "")
                if direction in ("in", "out"):
                    line = lines.setdefault(name, {"in": 0, "out": 0, "classes": {}})
                    line[direction] += 1
                    counts = line["classes"].setdefault(label or "Inconnue", {"in": 0, "out": 0})
                    counts[direction] += 1
                    period = periods.setdefault(int(seconds // bucket) * bucket, {"in": 0, "out": 0})
                    period[direction] += 1
            elif event_type in {"zone_entry", "zone_exit", "zone_track_lost"}:
                zone = zones.setdefault(name, {"entries": 0, "exits": 0, "lost": 0, "duration_sum": 0, "duration_max": 0})
                if event_type == "zone_exit":
                    visits += 1
                    zone["exits"] += 1
                    duration = float(payload.get("seconds") or 0)
                    zone["duration_sum"] += duration
                    zone["duration_max"] = max(zone["duration_max"], duration)
                else:
                    zone["entries" if event_type == "zone_entry" else "lost"] += 1
            elif event_type == "alert":
                total_alerts += 1
                title = alert_types[alert_code]
                alerts[title] = alerts.get(title, 0) + 1
            if offset < total <= offset + 80:
                event["payload"] = payload
                event["elapsed_seconds"] = seconds
                if alert_code:
                    event["alert_label"] = alert_types[alert_code]
                    event["telegram_attempts"] = delivery
                events.append(event)
        versions = {}
        for version in profiles:
            row = connection.execute("SELECT geometry_json FROM profiles WHERE version=?", (version,)).fetchone()
            if row:
                versions[version] = json.loads(row[0])
        return {"session": session, "report_url": report_url, "total": total, "crossings": crossings, "visits": visits,
                "total_alerts": total_alerts, "alert_types": alert_types, "lines": lines, "zones": zones, "periods": periods,
                "alerts": alerts, "profiles": versions, "events": events,
                "charts": {"range": [0, chart_end], "crossings": chart_crossings,
                           "zoneEvents": chart_zones, "movements": chart_movements,
                           "detections": chart_detections},
                "filters": {"scopes": sorted(scopes), "classes": sorted(categories), "kinds": sorted(types)}}
    finally:
        connection.close()


@app.get("/api/history/{session_id}/evidence/{event_id}/{media}")
def history_evidence(request: Request, session_id: str, event_id: str, media: str):
    require_local_history(request)
    connection = journal_connection()
    if connection is None:
        raise HTTPException(404, "Preuve indisponible.")
    try:
        row = connection.execute("""SELECT events.payload_json, sessions.camera_id, sessions.source FROM events
            JOIN sessions ON sessions.id=events.session_id WHERE events.id=? AND events.session_id=?""",
            (event_id, session_id)).fetchone()
    finally:
        connection.close()
    if row is None or media not in {"image", "video"}:
        raise HTTPException(404, "Preuve indisponible.")
    payload = json.loads(row["payload_json"])
    image = payload.get("image_file")
    video = payload.get("video_file") or (Path(image).with_suffix(".mp4").name if image else None)
    name = image if media == "image" else video
    allowed = {".jpg", ".jpeg"} if media == "image" else {".mp4"}
    if not name or Path(name).name != name or Path(name).suffix.lower() not in allowed:
        raise HTTPException(404, "Preuve indisponible.")
    export = EXPORT_DIR.resolve()
    directories = [export / "alertes"]
    if row["camera_id"]:
        directories.append(export / "analyses" / ("camera-" + row["camera_id"]) / "alertes")
    else:
        directories.extend((export / "analyses").glob("*/alertes"))
    for directory in directories:
        path = (directory / name).resolve()
        if path.is_relative_to(export) and path.parent == directory.resolve() and path.is_file():
            return FileResponse(path, media_type="video/mp4" if media == "video" else "image/jpeg",
                                headers={"Cache-Control": "private, no-store"})
    raise HTTPException(404, "Preuve indisponible ou clip en cours de préparation.")


@app.post("/api/history/{session_id}/review/{event_id}")
def history_review(request: Request, session_id: str, event_id: str, body: dict[str, Any]):
    require_local_history(request)
    status = body.get("status")
    if status not in ("pending", "confirmed", "dismissed"):
        raise HTTPException(400, "Statut de vérification invalide.")
    path = Path(os.environ["TRICOLOR_JOURNAL_PATH"])
    if not path.is_file():
        raise HTTPException(404, "Alerte introuvable.")
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=2)
    try:
        with connection:
            result = connection.execute("""UPDATE events SET review_status=?
                WHERE session_id=? AND id=? AND kind='alert'""", (status, session_id, event_id))
            if result.rowcount != 1:
                raise HTTPException(404, "Alerte introuvable.")
    finally:
        connection.close()
    return {"status": status}




@app.get("/api/evidence/{filename}")
def event_evidence(filename: str):
    if Path(filename).name != filename or Path(filename).suffix.lower() not in {".jpg", ".jpeg", ".mp4"}:
        raise HTTPException(400, "Nom d’image invalide.")
    evidence_dir = (EXPORT_DIR / "alertes").resolve()
    path = (evidence_dir / filename).resolve()
    if path.parent != evidence_dir or not path.is_file():
        raise HTTPException(404, "Image d’alerte introuvable.")
    return FileResponse(path, media_type="video/mp4" if path.suffix == ".mp4" else "image/jpeg", headers={"Cache-Control": "no-store"})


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
                copy = ui.render_zones(frame.copy())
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
    payload = request.payload.model_dump(exclude_unset=True)
    def apply():
        assert ui is not None
        action = request.action
        if action == "load_source":
            source = str(payload.get("source", "")).strip()
            if not source:
                raise ValueError("Sélectionnez un fichier ou une caméra.")
            if source == "Caméra USB (direct)":
                resolved = os.environ.get("TRICOLOR_CAMERA_URL", "")
                if not resolved:
                    raise ValueError("Le relais USB Windows n’est pas configuré.")
            elif source.startswith(("rtsp://", "http://", "https://", "udp://", CAMERA_PREFIX)):
                resolved = source
            else:
                resolved_path = (DATA_DIR / Path(source).name).resolve()
                if resolved_path.parent != DATA_DIR.resolve() or not resolved_path.is_file():
                    raise ValueError("Cette source n’existe pas dans les médias importés.")
                resolved = str(resolved_path)
            profile_name = str(payload.get("profile", NO_ZONES))
            profile_path = "" if profile_name == NO_ZONES else str(load_profile_path(profile_name))
            if profile_path and not Path(profile_path).is_file():
                raise ValueError("Profil de zones introuvable.")
            if profile_path:
                ZoneProfile.model_validate_json(Path(profile_path).read_text(encoding="utf-8"))
            ui.load_video(resolved, profile_path)
            if ui.cap is None or ui.frame is None or str(ui.source) != resolved:
                raise ValueError("La source vidéo n’a pas pu être chargée.")
            if profile_path and getattr(ui, "_last_loaded_profile", None) != Path(profile_path).name:
                raise ValueError("Le profil JSON choisi n’a pas été appliqué à cette source.")
            return {"ok": True, "status": ui.status.get()}
        if action == "load_profile":
            profile_name = str(payload.get("profile", "")).strip()
            if profile_name == NO_ZONES:
                ui._clear_all_zones()
                ui._last_loaded_profile = None
            else:
                profile_path = load_profile_path(profile_name)
                ZoneProfile.model_validate_json(profile_path.read_text(encoding="utf-8"))
                ui.load_zones(profile_path)
                if getattr(ui, "_last_loaded_profile", None) != profile_path.name:
                    raise ValueError("Le profil JSON choisi n’a pas été appliqué.")
                ui._last_loaded_profile = profile_path.name
            ui.draw()
        elif action == "zone_settings":
            name = str(payload.get("name", "")).strip()
            if name not in ui.custom_zones and name not in approach_polygons(ui.zones):
                raise ValueError("Sélectionnez une zone ou une voie existante.")
            profile = current_profile()
            named = bool(payload.get("named"))
            forbidden = bool(payload.get("forbidden"))
            if not named and not forbidden and name in ui.custom_zones:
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
                profile["forbidden_distance_px"].pop(name, None)
                profile["forbidden_zone_classes"].pop(name, None)
            filename = str(payload.get("filename") or getattr(ui, "_last_loaded_profile", None) or "zones_web.json")
            safe_name = Path(filename).name
            if not safe_name.lower().endswith(".json"):
                raise ValueError("Le profil doit être un fichier JSON.")
            applied = not IS_WORKER or getattr(ui, "_last_loaded_profile", None) == safe_name
            if not applied:
                raise ValueError("Sélectionnez ce profil sur la carte avant de modifier ses réglages.")
            target = save_profile_path(safe_name, applied=applied)
            checked = ZoneProfile.model_validate(profile)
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
        elif action == "finish_analysis":
            if not IS_WORKER:
                raise ValueError("Sélectionnez une analyse de la salle de surveillance.")
            ui.pause()
            ui.stop_recording()
            if ui.report_started_at and ui.report_fps_samples and not ui.report_finished:
                ui.write_processing_report()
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
            if "phase_green_times" in values:
                requested = values["phase_green_times"]
                if set(requested) != {"ETWT", "NTST", "ELWL", "NLSL"}:
                    raise ValueError("Les quatre phases ETWT, NTST, ELWL et NLSL doivent être définies.")
                for name, duration in requested.items():
                    ui.phase_green_time_vars[name].set(str(duration))
            if "telegram_alerts_enabled" in values:
                ui.telegram_alerts_enabled.set(bool(values["telegram_alerts_enabled"]))

            if "camera_location" in values:
                ui.camera_location_var.set(str(values["camera_location"])[:160])
            ui.save_control_config()
            ui._save_camera_location()
        elif action == "options":
            if payload.get("movement_points") is not None:
                route = ui.video_layers.options["route"]
                if route and payload.get("movement_for") == route:
                    ui.video_layers.movement_points = (route, payload["movement_points"])
            for key in ui.video_layers.options:
                value = payload.get(f"layer_{key}")
                if value is not None:
                    ui.video_layers.options[key] = value
            if payload.get("slowdown_heatmap_opacity") is not None:
                if not ui.source or payload.get("slowdown_source") != str(ui.source):
                    raise ValueError("La source active a changé. Rechargez ses réglages.")
                ui.slowdown_heatmap_opacity_by_source[str(ui.source)] = payload["slowdown_heatmap_opacity"]
            if "person_blur" in payload:
                if not ui.source or payload.get("person_blur_source") != str(ui.source):
                    raise ValueError("La source active a changé. Rechargez ses réglages.")
                ui.person_blur_by_source[str(ui.source)] = bool(payload["person_blur"])
            values = payload
            if "confidence" in values:
                ui.confidence_var.set(str(values["confidence"]))
            if "classes" in values:
                selected = set(values["classes"])
                for name, var in ui.class_selection.items():
                    var.set(name in selected)
            if "annotation_style" in values:
                allowed = {"Aucun", "Actuelle", "Boîtes", "Boîtes arrondies", "Ellipses", "Points", "Triangles", "Icônes", "Carte de chaleur"}
                style = str(values["annotation_style"])
                if style not in allowed:
                    raise ValueError("Style d’annotation inconnu.")
                ui.annotation_style.set(style)
            for key, var in (("labels", ui.show_detection_labels), ("traces", ui.show_traces), ("speed_labels", ui.show_speed_labels), ("crop_click", ui.crop_click_enabled)):
                if key in values:
                    var.set(bool(values[key]))
            if "label_size_percent" in values:
                ui.label_size_percent = values["label_size_percent"]
            if "line_count_size_percent" in values:
                ui.line_count_size_percent = values["line_count_size_percent"]
            if "count_line_stroke" in values:
                ui.count_line_stroke = values["count_line_stroke"]
            if "line_count_thickness" in values:
                ui.line_count_thickness = values["line_count_thickness"]
            if "line_count_label_style" in values:
                ui.line_count_label_style = values["line_count_label_style"]
            if "marker_glow_enabled" in values:
                ui.marker_glow_enabled = values["marker_glow_enabled"]
            if "marker_glow_percent" in values:
                ui.marker_glow_percent = values["marker_glow_percent"]
            if "marker_size_percent" in values:
                ui.marker_size_percent = values["marker_size_percent"]
            palette = values.get("annotation_palette")
            if palette is None and "annotation_red" in values:
                palette = "rouge" if values["annotation_red"] else "vert"
            if palette is not None:
                ui.annotation_palette.set(palette)
                ui.annotation_red.set(palette == "rouge")
            if palette is not None or "marker_size_percent" in values:
                ui.apply_annotation_colors()
            ui.save_control_config()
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
    def persist():
        assert ui is not None
        applied = not IS_WORKER or getattr(ui, "_last_loaded_profile", None) == safe_name
        destination = save_profile_path(safe_name, applied=applied)
        profile = request.profile.model_dump(mode="json")
        if ui.source:
            profile["source_name"] = Path(str(ui.source)).name
        height, width = ui.frame.shape[:2] if ui.frame is not None else (int(profile.get("size", [0, 0])[1]), int(profile.get("size", [0, 0])[0]))
        profile["size"] = [int(width), int(height)]
        checked = ZoneProfile.model_validate(profile)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp = destination.with_suffix(".tmp")
        temp.write_text(json.dumps(checked.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(destination)
        if applied:
            ui.load_zones(destination)
            ui._last_loaded_profile = destination.name
        ui._refresh_zone_selector()
        return {"ok": True, "filename": destination.name, "status": ui.status.get(), "applied": applied}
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
    import tempfile

    size = 0
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target_dir, suffix=".upload", delete=False) as output:
            temporary = Path(output.name)
            while block := await file.read(1024 * 1024):
                size += len(block)
                if size > 12 * 1024 * 1024 * 1024:
                    raise HTTPException(413, "Fichier trop volumineux (limite 12 Go).")
                output.write(block)
        if not size:
            raise HTTPException(400, "Le fichier importé est vide.")
        if kind == "profile" and ui is not None and ui.source:
            try:
                profile_data = json.loads(temporary.read_text(encoding="utf-8"))
                if isinstance(profile_data, dict):
                    profile_data["source_name"] = Path(str(ui.source)).name
                    temporary.write_text(json.dumps(profile_data, ensure_ascii=False, indent=2), encoding="utf-8")
            except (OSError, ValueError):
                raise HTTPException(400, "Le JSON de profil ne peut pas être lu.")
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return {"ok": True, "filename": filename, "size": size}


def profile_source_name(path: Path) -> str | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        linked = data.get("source_name") if isinstance(data, dict) else None
        if linked:
            return Path(str(linked)).name
    except (OSError, json.JSONDecodeError):
        pass
    stem = path.stem
    for prefix in ("zones_", "zone_"):
        if stem.lower().startswith(prefix):
            stem = stem[len(prefix):]
            break
    for suffix in ("_comptage", "_counting", "_count", "_lignes", "_ligne", "_lines", "_line", "_map", "_zones", "_zone"):
        if stem.lower().endswith(suffix):
            stem = stem[:-len(suffix)]
            break
    if stem.lower().endswith("ligne"):
        stem = stem[:-5]
    return f"{stem}.mp4" if stem else None


@app.get("/api/assets")
def list_assets():
    def rows(directory: Path, suffixes: set[str], kind: str):
        directory.mkdir(parents=True, exist_ok=True)
        output = []
        for path in directory.iterdir():
            if not path.is_file() or path.suffix.lower() not in suffixes:
                continue
            item = {"name": path.name, "size": path.stat().st_size, "modified": path.stat().st_mtime, "kind": kind}
            if kind == "profile":
                item["source_name"] = profile_source_name(path)
            output.append(item)
        return sorted(output, key=lambda row: row["name"].casefold())
    profiles = rows(ZONE_DIR, {".json"}, "profile") + rows(DATA_DIR, {".json"}, "profile")
    profiles = list({item["name"]: item for item in profiles}.values())
    return {
        "videos": rows(DATA_DIR, set(VIDEO_EXTENSIONS), "video"),
        "profiles": profiles,
        "models": rows(DATA_DIR, {".engine", ".onnx", ".pt"}, "model"),
    }


def asset_path(kind: str, filename: str) -> tuple[Path, set[str]]:
    suffixes = {
        "video": set(VIDEO_EXTENSIONS),
        "model": {".engine", ".onnx", ".pt"},
        "profile": {".json"},
    }
    if kind not in suffixes:
        raise HTTPException(404, "Type de média inconnu.")
    if Path(filename).name != filename or filename in {".", ".."}:
        raise HTTPException(400, "Nom de fichier invalide.")
    directories = (ZONE_DIR, DATA_DIR) if kind == "profile" else (DATA_DIR,)
    for directory in directories:
        path = (directory / filename).resolve()
        if path.parent == directory.resolve() and path.suffix.lower() in suffixes[kind] and path.is_file():
            return path, suffixes[kind]
    raise HTTPException(404, "Fichier introuvable.")


model_export_lock = threading.Lock()
model_export = {"status": "idle"}


def export_tensor_rt(source: Path, destination: Path):
    import shutil
    import sys
    from tempfile import TemporaryDirectory

    try:
        with TemporaryDirectory(prefix="trt-export-", dir=DATA_DIR) as directory:
            checkpoint = Path(directory) / source.name
            shutil.copyfile(source, checkpoint)
            program = """
import sys
import numpy as np
from ultralytics import YOLO
source = YOLO(sys.argv[1])
engine = source.export(format="engine", imgsz=640, batch=1, device=0, half=True)
result = YOLO(str(engine), task=source.task).predict(np.zeros((640, 640, 3), dtype=np.uint8),
                                                     imgsz=640, device=0, verbose=False)
if not result:
    raise RuntimeError("TensorRT validation produced no result")
"""
            log = Path(directory) / "export.log"
            with log.open("wb") as output:
                process = subprocess.run([sys.executable, "-c", program, str(checkpoint)],
                                         stdout=output, stderr=subprocess.STDOUT, timeout=2700)
            if process.returncode:
                with log.open("rb") as output:
                    output.seek(max(0, log.stat().st_size - 4096))
                    print(output.read().decode(errors="replace"), flush=True)
                raise RuntimeError("TensorRT export or validation failed")
            engine = checkpoint.with_suffix(".engine")
            if not engine.stat().st_size:
                raise RuntimeError("Empty TensorRT engine")
            os.link(engine, destination)
        with model_export_lock:
            model_export["status"] = "completed"
    except Exception as error:
        print(f"TensorRT export failed: {type(error).__name__}", flush=True)
        with model_export_lock:
            model_export["status"] = "failed"
            model_export["error"] = "exists" if isinstance(error, FileExistsError) else "export_failed"


@app.get("/api/model-export")
def model_export_status():
    with model_export_lock:
        return model_export.copy()


@app.post("/api/model-export/{filename}", status_code=202)
def launch_model_export(filename: str):
    source, _ = asset_path("model", filename)
    if source.suffix.lower() != ".pt":
        raise HTTPException(400, "pt_required")
    if not torch.cuda.is_available():
        raise HTTPException(503, "cuda_required")
    gpu = torch.cuda.get_device_name(0)
    suffix = re.sub(r"[^a-zA-Z0-9]+", "-", gpu).strip("-").lower()
    destination = source.with_name(f"{source.stem}-{suffix}.engine")
    with model_export_lock:
        if model_export["status"] == "running":
            raise HTTPException(409, "busy")
        if destination.exists():
            raise HTTPException(409, "exists")
        model_export.clear()
        model_export.update(status="running", source=source.name, output=destination.name, gpu=gpu)
        thread = threading.Thread(target=export_tensor_rt, args=(source, destination), daemon=True)
        thread.start()
        return model_export.copy()


def ensure_asset_inactive(kind: str, path: Path):
    def check():
        assert ui is not None
        if kind == "video" and ui.source and Path(str(ui.source)).resolve() == path:
            raise ValueError("Chargez une autre source avant de renommer ou supprimer cette vidéo.")
        if kind == "model" and ui.weights.get() and Path(ui.weights.get()).resolve() == path:
            raise ValueError("Sélectionnez un autre modèle avant de renommer ou supprimer celui-ci.")
        if kind == "profile" and getattr(ui, "_last_loaded_profile", None) == path.name:
            raise ValueError("Sélectionnez « Sans zones » ou un autre profil avant de modifier celui-ci.")
    try:
        on_ui_thread(check)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.patch("/api/assets/{kind}/{filename}")
async def rename_asset(kind: str, filename: str, request: AssetRenameRequest):
    source, suffixes = asset_path(kind, filename)
    if kind != "profile":
        ensure_asset_inactive(kind, source)
    was_active_profile = kind == "profile" and getattr(ui, "_last_loaded_profile", None) == source.name
    new_name = Path(request.name).name
    if new_name != request.name or new_name in {".", ".."}:
        raise HTTPException(400, "Le nouveau nom doit être un nom de fichier simple.")
    if Path(new_name).suffix.lower() not in suffixes:
        raise HTTPException(400, "L’extension du fichier doit être conservée.")
    destination = source.with_name(new_name)
    if destination.exists():
        raise HTTPException(409, "Un fichier porte déjà ce nom.")
    try:
        source.rename(destination)
    except OSError as exc:
        raise HTTPException(500, "Renommage impossible.") from exc
    if was_active_profile:
        def update_active_profile_name():
            assert ui is not None
            ui._last_loaded_profile = destination.name
            ui.zone_choice.set(destination.name)
            ui._refresh_zone_selector()
        await asyncio.to_thread(on_ui_thread, update_active_profile_name)
    if kind == "video":
        for directory in (ZONE_DIR, DATA_DIR):
            if not directory.exists():
                continue
            for profile_file in directory.glob("*.json"):
                if profile_source_name(profile_file) != source.name:
                    continue
                try:
                    profile_data = json.loads(profile_file.read_text(encoding="utf-8"))
                    profile_data["source_name"] = destination.name
                    profile_file.write_text(json.dumps(profile_data, ensure_ascii=False, indent=2), encoding="utf-8")
                except (OSError, json.JSONDecodeError):
                    continue
    return {"ok": True, "name": destination.name}


@app.delete("/api/assets/{kind}/{filename}")
async def delete_asset(kind: str, filename: str):
    source, _ = asset_path(kind, filename)
    ensure_asset_inactive(kind, source)
    try:
        source.unlink()
    except OSError as exc:
        raise HTTPException(500, "Suppression impossible.") from exc
    return {"ok": True, "deleted": filename}


@app.get("/api/cameras")
def cameras_read(country: str = ""):
    cameras = camera_repository.list(country)
    for camera in cameras:
        key = hashlib.sha256(str(camera["id"]).encode()).hexdigest()
        camera["telegram_configured"] = (CAMERA_TELEGRAM_DIR / (key + ".json")).is_file()
    live_path = MAP_LIVE_DIR / "live.json"
    try:
        active = json.loads(live_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        active = None
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        threshold = int(config.get("camera_vehicle_threshold", 0))
    except (OSError, ValueError, TypeError, AttributeError):
        threshold = 0
    if isinstance(active, dict) and threshold >= 1:
        active["camera_vehicle_threshold"] = threshold
    feeds = []
    for item in list(analyses.items.values()):
        if item.process.poll() is not None:
            continue
        try:
            snapshot = json.loads((item.map_dir / "live.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        feeds.append({**snapshot, "analysis_id": item.id, "camera_id": item.camera_id})
    return {"cameras": cameras, "active": active, "feeds": feeds, "camera_vehicle_threshold": threshold or None}


def camera_profile_path(profile_name: str) -> Path:
    if Path(profile_name).name != profile_name or Path(profile_name).suffix.lower() != ".json":
        raise ValueError("Choisissez un profil de zones JSON.")
    path = (ZONE_DIR / profile_name).resolve()
    if path.parent != ZONE_DIR.resolve() or not path.is_file():
        raise ValueError(f"Le profil « {profile_name} » est introuvable. Choisissez un autre profil.")
    ZoneProfile.model_validate_json(path.read_text(encoding="utf-8"))
    return path


@app.post("/api/cameras")
async def cameras_write(item: dict[str, Any], request: Request):
    try:
        name = str(item.get("name", "")).strip()[:80]
        source = str(item.get("source", "")).strip()[:400]
        latitude, longitude = float(item["latitude"]), float(item["longitude"])
        if not name or not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError("Nom ou coordonnées invalides.")
        camera_id = str(item.get("id") or f"cam-{int(time.time() * 1000)}")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", camera_id):
            raise ValueError("Identifiant caméra invalide.")
        telegram_mode = item.get("telegram_mode", "keep")
        if telegram_mode not in {"keep", "custom", "default", "reuse"}:
            raise ValueError("Mode Telegram invalide.")
        secret_path = CAMERA_TELEGRAM_DIR / (hashlib.sha256(camera_id.encode()).hexdigest() + ".json")
        if telegram_mode != "keep":
            if request.url.hostname not in {"localhost", "127.0.0.1", "::1"} or any(
                header in request.headers for header in ("forwarded", "x-forwarded-for", "x-forwarded-host")
            ):
                raise HTTPException(403, "Configurez Telegram depuis l’interface locale de Traffic AI.")
        if telegram_mode == "reuse":
            source_id = str(item.get("telegram_source_camera") or "")
            source_key = hashlib.sha256(source_id.encode()).hexdigest()
            try:
                credentials = json.loads((CAMERA_TELEGRAM_DIR / (source_key + ".json")).read_text(encoding="utf-8"))
                token, chat_id = credentials["bot_token"], credentials["chat_id"]
            except (OSError, ValueError, KeyError, TypeError):
                raise ValueError("Cette destination Telegram n’est plus disponible.")
        elif telegram_mode == "custom":
            token = str(item.get("telegram_token") or "").strip()
            chat_id = str(item.get("telegram_chat_id") or "").strip()
            if not re.fullmatch(r"[0-9]{5,20}:[A-Za-z0-9_-]{20,100}", token):
                raise ValueError("Jeton du bot Telegram invalide.")
            if not re.fullmatch(r"-?[0-9]{1,20}|@[A-Za-z0-9_]{5,32}", chat_id):
                raise ValueError("Identifiant du chat Telegram invalide.")
        cameras = camera_repository.list()
        camera = {"id": camera_id, "name": name, "source": source, "latitude": latitude, "longitude": longitude, "place": str(item.get("place", "")).strip()[:160]}
        previous = next((entry for entry in cameras if str(entry.get("id")) == camera_id), {})
        camera["country"] = item.get("country", previous.get("country")) or camera_country_at(
            ROOT / "web" / "country-boundaries.geojson", latitude, longitude
        )
        raw_threshold = item.get("camera_vehicle_threshold")
        if raw_threshold in (None, ""):
            raw_threshold = previous.get("camera_vehicle_threshold")
        if raw_threshold is not None:
            threshold = int(raw_threshold)
            if not 1 <= threshold <= 10000 or float(raw_threshold) != threshold:
                raise ValueError("Le seuil de congestion doit être un entier de 1 à 10 000 véhicules.")
            camera["camera_vehicle_threshold"] = threshold
        profile_name = str(item.get("profile") or "").strip()
        if profile_name:
            if profile_name != NO_ZONES:
                if not source:
                    raise ValueError("Associez une source avant de choisir son profil de zones.")
                camera_profile_path(profile_name)
            camera["profile"] = profile_name
        camera_repository.save(camera)
        if telegram_mode in {"custom", "reuse"}:
            CAMERA_TELEGRAM_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=CAMERA_TELEGRAM_DIR, delete=False) as secret:
                temporary = Path(secret.name)
                try:
                    json.dump({"bot_token": token, "chat_id": chat_id}, secret)
                    secret.close()
                    temporary.replace(secret_path)
                finally:
                    temporary.unlink(missing_ok=True)
        elif telegram_mode == "default":
            secret_path.unlink(missing_ok=True)
        return {"ok": True, "camera": camera}
    except (ValueError, KeyError, TypeError, OverflowError, OSError) as exc:
        raise HTTPException(400, str(exc)) from exc


@app.delete("/api/cameras")
def cameras_delete(id: str):
    if any(item.camera_id == id and item.process.poll() is None for item in list(analyses.items.values())):
        raise HTTPException(409, "Terminez l’écran de cette caméra dans la salle avant de la supprimer.")
    if not id or len(id) > 64 or any(not (char.isalnum() or char in "-_") for char in id):
        raise HTTPException(400, "Identifiant caméra invalide.")
    if not camera_repository.delete(id):
        raise HTTPException(404, "Caméra absente.")
    (CAMERA_TELEGRAM_DIR / (hashlib.sha256(id.encode()).hexdigest() + ".json")).unlink(missing_ok=True)
    return {"ok": True}


@app.post("/api/cameras/{camera_id}/select")
async def select_map_camera(camera_id: str):
    """Start the selected source with its saved zone profile and alert location."""
    if camera_id == "__active__":
        def active_selection():
            assert ui is not None
            if not ui.running:
                if ui.cap is None:
                    raise ValueError("Chargez d’abord une vidéo ou une caméra.")
                if ui.model is None and not torch.cuda.is_available():
                    raise ValueError("CUDA n’est pas disponible dans le conteneur.")
                ui.start()
                if not ui.running:
                    raise ValueError(ui.status.get())
            return {"ok": True, "camera": ui.camera_location_var.get(),
                    "source": Path(str(ui.source or "")).name,
                    "profile": getattr(ui, "_last_loaded_profile", None) or NO_ZONES,
                    "location": ui.camera_location_var.get()}
        try:
            return await asyncio.to_thread(on_ui_thread, active_selection)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    cameras = camera_repository.list()
    camera = next((item for item in cameras if str(item.get("id")) == camera_id), None)
    if camera is None:
        raise HTTPException(404, "Caméra absente de la carte.")
    source = str(camera.get("source", "")).strip()
    if not source:
        raise HTTPException(400, "Cette caméra n’a pas de vidéo ou de flux associé. Modifiez-la sur la carte pour lui attribuer une source.")
    if source == "Caméra USB (direct)":
        resolved = os.environ.get("TRICOLOR_CAMERA_URL", "")
        if not resolved:
            raise HTTPException(400, "Aucune URL de caméra USB n’est configurée dans le conteneur.")
    elif source.startswith(("rtsp://", "http://", "https://", "udp://", CAMERA_PREFIX)):
        resolved = source
    else:
        resolved_path = (DATA_DIR / Path(source).name).resolve()
        if resolved_path.parent != DATA_DIR.resolve() or not resolved_path.is_file():
            raise HTTPException(404, "La vidéo associée est introuvable parmi les médias importés.")
        resolved = str(resolved_path)
    source_name = Path(source).name
    saved_profile = camera.get("profile")
    if saved_profile == NO_ZONES:
        profile_path = None
    elif saved_profile:
        try:
            profile_path = camera_profile_path(saved_profile)
        except (ValueError, OSError) as exc:
            raise HTTPException(400, str(exc)) from exc
    else:
        source_stem = Path(source_name).stem.casefold()
        matching_profiles = []
        for profile_path in sorted(ZONE_DIR.glob("*.json")):
            try:
                profile_data = json.loads(profile_path.read_text(encoding="utf-8"))
                ZoneProfile.model_validate(profile_data)
            except (OSError, json.JSONDecodeError):
                continue
            except Exception:
                continue
            associated = Path(str(profile_data.get("source_name") or profile_path.stem.removeprefix("zones_") + Path(source_name).suffix)).name
            if Path(associated).stem.casefold() == source_stem or profile_path.stem.casefold() == f"zones_{source_stem}":
                matching_profiles.append(profile_path)
        exact = next((path for path in matching_profiles if path.stem.casefold() == f"zones_{source_stem}"), None)
        profile_path = exact or (matching_profiles[0] if matching_profiles else None)

    def apply_selection():
        assert ui is not None
        if ui.model is None and not torch.cuda.is_available():
            raise ValueError("CUDA n’est pas disponible dans le conteneur.")
        previous_capture = ui.cap
        ui.load_video(resolved, str(profile_path) if profile_path else "")
        if ui.cap is previous_capture or ui.cap is None or ui.frame is None:
            raise ValueError(f"Impossible d’ouvrir la source associée « {source_name} ».")
        if profile_path and getattr(ui, "_last_loaded_profile", None) != profile_path.name:
            raise ValueError(f"Impossible d’appliquer le profil « {profile_path.name} ».")
        ui.camera_location_var.set(str(camera.get("place") or camera.get("name") or "")[:160])
        ui.map_lat_var.set(f"{float(camera['latitude']):.6f}")
        ui.map_lon_var.set(f"{float(camera['longitude']):.6f}")
        ui._save_camera_location()
        ui.telegram_camera_id = camera_id
        ui.start()
        if not ui.running:
            raise ValueError(ui.status.get())
        return {"ok": True, "camera": camera.get("name"), "source": source_name,
                "profile": profile_path.name if profile_path else NO_ZONES,
                "location": ui.camera_location_var.get()}
    try:
        return await asyncio.to_thread(on_ui_thread, apply_selection)
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/recordings")
def recordings():
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted((path for path in EXPORT_DIR.iterdir() if path.is_file() and path.suffix.lower() in {".mp4", ".webm", ".mov"}), key=lambda item: item.stat().st_mtime, reverse=True)
    return [{"name": p.name, "size": p.stat().st_size, "modified": p.stat().st_mtime, "url": f"/recordings/{quote(p.name)}"} for p in files]


@app.get("/api/reports")
def processing_reports():
    report_dir = EXPORT_DIR / "rapports"
    report_dir.mkdir(parents=True, exist_ok=True)
    files = sorted((path for path in report_dir.iterdir() if path.is_file() and path.suffix.lower() == ".json"), key=lambda item: item.stat().st_mtime, reverse=True)
    return [{"name": path.name, "size": path.stat().st_size, "modified": path.stat().st_mtime,
             "url": f"/api/reports/{quote(path.name)}",
             "markdown": path.with_suffix(".md").name if path.with_suffix(".md").is_file() else None} for path in files]


@app.get("/api/reports/{filename}")
def download_processing_report(filename: str):
    if Path(filename).name != filename or Path(filename).suffix.lower() not in {".json", ".md"}:
        raise HTTPException(400, "Nom de rapport invalide.")
    report_dir = (EXPORT_DIR / "rapports").resolve()
    path = (report_dir / filename).resolve()
    if path.parent != report_dir or not path.is_file():
        raise HTTPException(404, "Rapport introuvable.")
    media_type = "application/json" if path.suffix.lower() == ".json" else "text/markdown; charset=utf-8"
    return FileResponse(path, media_type=media_type, filename=path.name, content_disposition_type="attachment")


@app.get("/api/reports/{filename}/content")
def read_processing_report(filename: str):
    if Path(filename).name != filename or Path(filename).suffix.lower() != ".json":
        raise HTTPException(400, "Nom de rapport invalide.")
    report_dir = (EXPORT_DIR / "rapports").resolve()
    path = (report_dir / filename).resolve()
    if path.parent != report_dir or not path.is_file():
        raise HTTPException(404, "Rapport introuvable.")
    try:
        return ReportRepository(Path(os.environ["TRICOLOR_JOURNAL_PATH"])).read(path)
    except (OSError, ValueError) as exc:
        raise HTTPException(422, "Le rapport JSON est illisible.") from exc
    except sqlite3.Error as exc:
        raise HTTPException(503, "La base SQLite des rapports est indisponible.") from exc


@app.delete("/api/reports/{filename}")
def delete_processing_report(filename: str):
    if Path(filename).name != filename or Path(filename).suffix.lower() != ".json":
        raise HTTPException(400, "Nom de rapport invalide.")
    report_dir = (EXPORT_DIR / "rapports").resolve()
    path = (report_dir / filename).resolve()
    if path.parent != report_dir or not path.is_file():
        raise HTTPException(404, "Rapport introuvable.")
    path.unlink()
    path.with_suffix(".md").unlink(missing_ok=True)
    ReportRepository(Path(os.environ["TRICOLOR_JOURNAL_PATH"])).delete(path)
    return {"ok": True}


@app.post("/api/reports/{filename}/telegram")
async def send_processing_report_telegram(filename: str):
    if Path(filename).name != filename or Path(filename).suffix.lower() != ".json":
        raise HTTPException(400, "Nom de rapport invalide.")
    report_dir = (EXPORT_DIR / "rapports").resolve()
    path = (report_dir / filename).resolve()
    if path.parent != report_dir or not path.is_file():
        raise HTTPException(404, "Rapport introuvable.")
    if ui is None:
        raise HTTPException(503, "Moteur local indisponible.")
    token, chat_id = await asyncio.to_thread(ui.telegram_credentials)
    if not token or not chat_id:
        raise HTTPException(409, "Identifiants Telegram absents du volume persistant.")
    def send():
        documents = [path]
        markdown_path = path.with_suffix(".md")
        if markdown_path.is_file():
            documents.append(markdown_path)
        for document_path in documents:
            with document_path.open("rb") as document:
                response = requests.post(
                    f"https://api.telegram.org/bot{token}/sendDocument",
                    data={"chat_id": chat_id, "caption": telegram_report_caption(document_path.name, ui.telegram_language())},
                    files={"document": (document_path.name, document, "application/json" if document_path.suffix == ".json" else "text/markdown")}, timeout=30,
                )
            response.raise_for_status()
            result = response.json()
            if not result.get("ok"):
                raise RuntimeError("Telegram a refusé le rapport.")
    try:
        await asyncio.to_thread(send)
    except Exception as exc:
        raise HTTPException(502, f"Envoi Telegram échoué : {type(exc).__name__}.") from exc
    return {"ok": True, "message": f"Rapport {filename} envoyé sur Telegram."}


@app.get("/recordings/{filename:path}")
def play_recording(filename: str, download: bool = False):
    if Path(filename).name != filename or filename in {".", ".."}:
        raise HTTPException(400, "Nom de fichier invalide.")
    path = (EXPORT_DIR / filename).resolve()
    if path.parent != EXPORT_DIR.resolve() or not path.is_file() or path.suffix.lower() not in {".mp4", ".webm", ".mov"}:
        raise HTTPException(404, "Enregistrement introuvable.")
    return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream", filename=path.name if download else None, content_disposition_type="attachment" if download else "inline")


@app.get("/api/recordings/{filename}/play")
def play_recording_browser(filename: str, download: bool = False):
    """Serve an H.264 browser-compatible copy of OpenCV's mp4v recording."""
    if Path(filename).name != filename or filename in {".", ".."}:
        raise HTTPException(400, "Nom de fichier invalide.")
    source = (EXPORT_DIR / filename).resolve()
    if source.parent != EXPORT_DIR.resolve() or not source.is_file() or source.suffix.lower() not in {".mp4", ".webm", ".mov"}:
        raise HTTPException(404, "Enregistrement introuvable.")
    identity = f"{source.name}:{source.stat().st_size}:{source.stat().st_mtime_ns}".encode()
    cache_key = hashlib.sha256(identity).hexdigest()[:20]
    cache_dir = Path(os.environ.get("TRICOLOR_PLAYBACK_CACHE", "/tmp/tricolor-playback"))
    cache_dir.mkdir(parents=True, exist_ok=True)
    browser_copy = cache_dir / f"{cache_key}.mp4"
    if not browser_copy.is_file():
        temporary = browser_copy.with_suffix(".tmp.mp4")
        try:
            subprocess.run(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source), "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(temporary)],
                check=True, capture_output=True, timeout=900,
            )
            temporary.replace(browser_copy)
        except (OSError, subprocess.SubprocessError) as exc:
            temporary.unlink(missing_ok=True)
            raise HTTPException(503, "Conversion vidéo impossible pour la lecture dans le navigateur.") from exc
    disposition = "attachment" if download else "inline"
    return FileResponse(browser_copy, media_type="video/mp4", filename=source.name, content_disposition_type=disposition)


@app.delete("/api/recordings/{filename}")
async def delete_recording(filename: str):
    if Path(filename).name != filename or filename in {".", ".."}:
        raise HTTPException(400, "Nom de fichier invalide.")
    source = (EXPORT_DIR / filename).resolve()
    if source.parent != EXPORT_DIR.resolve() or not source.is_file() or source.suffix.lower() not in {".mp4", ".webm", ".mov"}:
        raise HTTPException(404, "Enregistrement introuvable.")
    def ensure_not_recording():
        assert ui is not None
        active = getattr(ui, "recording_path", None)
        if ui.writer is not None and active and Path(active).resolve() == source:
            raise ValueError("Arrêtez l’enregistrement avant de supprimer ce fichier.")
    try:
        await asyncio.to_thread(on_ui_thread, ensure_not_recording)
        source.unlink()
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(500, "Suppression de l’enregistrement impossible.") from exc
    return {"ok": True, "deleted": filename}


def analysis_entry(item, state=None):
    state = state or {}
    return {
        "id": item.id, "label": item.label, "camera_id": item.camera_id,
        "source": state.get("source_name", item.source), "source_option": state.get("source_option"), "profile": state.get("profile_name"),
        "running": state.get("running", False), "status": item.error or state.get("status"),
        "preparing": item.preparing, "failed": item.error is not None,
        "fps": state.get("fps", 0), "objects": state.get("objects", 0),
        "alerts": sum(len(state.get(key, [])) for key in ("stops", "forbidden_alerts", "wrong_way_alerts", "zone_wait_alerts", "slowdown_alerts", "capacity_events")),
    }


@app.get("/room", response_class=HTMLResponse)
def surveillance_room():
    return FileResponse(ROOT / "web" / "room.html", headers={"Cache-Control": "no-store"})


@app.get("/camera-map", response_class=HTMLResponse)
def standalone_camera_map():
    return map_page()


@app.get("/api/analyses")
async def list_analyses():
    def status(item):
        if item.preparing or item.error:
            return analysis_entry(item)
        if item.process.poll() is None:
            try:
                response = requests.get(item.url("state"), timeout=2)
                if response.ok:
                    return analysis_entry(item, response.json())
            except (requests.RequestException, ValueError):
                pass
        return analysis_entry(item, {"status": "Moteur indisponible"})

    return await asyncio.gather(*(asyncio.to_thread(status, item) for item in list(analyses.items.values())))


def map_camera(camera_id: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", camera_id):
        raise HTTPException(400, "Identifiant caméra invalide.")
    camera = next((entry for entry in cameras_read()["cameras"] if entry.get("id") == camera_id), None)
    if camera is None:
        raise HTTPException(404, "Caméra absente de la carte.")
    if not str(camera.get("source") or "").strip():
        raise HTTPException(400, "Associez une vidéo ou un flux à cette caméra sur la carte.")
    return camera


@app.post("/api/analyses")
async def create_analysis(spec: AnalysisRequest):
    if IS_WORKER:
        raise HTTPException(404, "Action disponible dans la salle de surveillance.")
    if not spec.camera_id or spec.source or spec.profile != NO_ZONES:
        raise HTTPException(400, "Choisissez une caméra enregistrée sur la carte.")
    camera = map_camera(spec.camera_id)
    spec = spec.model_copy(update={"source": camera["source"], "profile": camera.get("profile") or NO_ZONES})
    model = await asyncio.to_thread(on_ui_thread, lambda: ui.weights.get())
    item = await analyses.launch(spec, camera["name"], model, camera)
    return analysis_entry(item)


@app.delete("/api/analyses/{analysis_id}")
async def close_analysis(analysis_id: str):
    item = analyses.get(analysis_id)
    if item.preparing:
        raise HTTPException(409, "La caméra est encore en préparation.")
    if item.process.poll() is None:
        try:
            await asyncio.to_thread(item.control, "finish_analysis")
        except (requests.RequestException, ValueError) as exc:
            raise HTTPException(409, f"L’analyse n’a pas pu être finalisée : {exc}") from exc
    await asyncio.to_thread(analyses.stop, item)
    analyses.items.pop(analysis_id, None)
    return {"ok": True}


@app.get("/api/analysis-archives")
def analysis_archives():
    reports = (EXPORT_DIR / "analyses").glob("*/rapports/*.json")
    session_by_report = {}
    connection = journal_connection()
    if connection is not None:
        try:
            session_by_report = dict(connection.execute("""
                SELECT json_extract(payload_json, '$.file'), session_id
                FROM events WHERE kind='report' ORDER BY processed_at_utc
            """))
        finally:
            connection.close()
    items = []
    for path in reports:
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
            items.append({
                "source": report.get("source") or path.stem,
                "camera_id": path.parent.parent.name.removeprefix("camera-") if path.parent.parent.name.startswith("camera-") else None,
                "profile": report.get("zone_profile"),
                "completed_at": report.get("completed_at"),
                "frames": report.get("processed_frames", 0),
                "session_id": session_by_report.get(str(path)),
                "url": f"/api/analysis-archives/{quote(path.parent.parent.name)}/{quote(path.name)}",
            })
        except (OSError, ValueError):
            continue
    return sorted(items, key=lambda item: item["completed_at"] or "", reverse=True)


@app.get("/api/analysis-archives/{archive_id}/{filename}")
def analysis_archive(archive_id: str, filename: str):
    directory = (EXPORT_DIR / "analyses").resolve()
    path = (directory / archive_id / "rapports" / filename).resolve()
    if not path.is_relative_to(directory) or path.parent.name != "rapports" or path.suffix != ".json" or not path.is_file():
        raise HTTPException(404, "Rapport introuvable.")
    try:
        return ReportRepository(Path(os.environ["TRICOLOR_JOURNAL_PATH"])).read(path)
    except (OSError, ValueError) as exc:
        raise HTTPException(422, "Le rapport JSON est illisible.") from exc
    except sqlite3.Error as exc:
        raise HTTPException(503, "La base SQLite des rapports est indisponible.") from exc


def refresh_analysis_camera(item, camera: dict) -> None:
    """Apply the map assignment before starting the next run."""
    profile = camera.get("profile") or NO_ZONES
    response = requests.get(item.url("state"), timeout=5)
    response.raise_for_status()
    state = response.json()
    if item.source != camera["source"] or state.get("profile_name") != profile:
        item.control("load_source", {"source": camera["source"], "profile": profile})
        item.source = camera["source"]
    analyses.apply_location(item, camera)
    threshold = camera.get("camera_vehicle_threshold")
    if threshold is not None and threshold != state.get("adaptive", {}).get("camera_vehicle_threshold"):
        item.control("save_config", {"camera_vehicle_threshold": threshold})
    item.label = camera["name"]


@app.api_route("/api/analyses/{analysis_id}/{path:path}", methods=["GET", "POST", "DELETE"])
async def analysis_api(analysis_id: str, path: str, request: Request):
    allowed = {"state", "control", "zones", "frame.jpg", "frame.mjpg", "stream.mjpg", "line-analytics", "reports", "recordings"}
    if path not in allowed and not re.fullmatch(r"(?:reports|recordings|evidence)/[^/]+(?:/(?:content|play|telegram|download))?|events/[^/]+/image\.jpg", path):
        raise HTTPException(404, "Commande d’analyse inconnue.")
    item = analyses.get(analysis_id)
    if item.preparing:
        raise HTTPException(409, "La caméra est encore en préparation.")
    if item.process.poll() is not None:
        raise HTTPException(503, "Le moteur de cette analyse est arrêté.")
    body = await request.body()
    camera_threshold = None
    camera_profile = None
    if item.camera_id and request.method == "POST" and path == "control":
        try:
            command = json.loads(body)
            action = command.get("action")
        except (ValueError, AttributeError) as exc:
            raise HTTPException(400, "Commande invalide.") from exc
        if action in {"load_source", "camera_location"}:
            raise HTTPException(409, "Modifiez la vidéo ou la position depuis la carte.")
        if action == "load_profile":
            options = command.get("payload")
            if isinstance(options, dict) and isinstance(options.get("profile"), str):
                camera_profile = options["profile"].strip()
        if action == "save_config":
            payload = command.get("payload")
            if isinstance(payload, dict):
                camera_threshold = payload.get("camera_vehicle_threshold")
        if action == "start":
            camera = map_camera(item.camera_id)
            try:
                await asyncio.to_thread(refresh_analysis_camera, item, camera)
            except (ValueError, requests.RequestException) as exc:
                raise HTTPException(409, str(exc)) from exc
    try:
        upstream = await asyncio.to_thread(
            requests.request, request.method, item.url(path), params=list(request.query_params.multi_items()),
            data=body, headers={key: request.headers[key] for key in ("content-type", "range") if key in request.headers},
            stream=True, timeout=(3, 45),
        )
    except requests.RequestException as exc:
        raise HTTPException(503, "Le moteur de cette analyse ne répond pas.") from exc
    headers = {key: upstream.headers[key] for key in ("Content-Type", "Content-Length", "Cache-Control", "Content-Disposition", "Content-Range", "Accept-Ranges") if key in upstream.headers}
    if headers.get("Content-Type", "").startswith(("application/json", "image/jpeg")):
        try:
            result = await asyncio.to_thread(lambda: upstream.content)
            if upstream.ok and (camera_threshold is not None or camera_profile is not None):
                cameras = camera_repository.list()
                camera = next((entry for entry in cameras if entry.get("id") == item.camera_id), None)
                if camera is not None:
                    if camera_threshold is not None:
                        camera["camera_vehicle_threshold"] = int(camera_threshold)
                    if camera_profile is not None:
                        camera["profile"] = camera_profile
                    camera_repository.save(camera)
            return Response(result, upstream.status_code, headers=headers)
        finally:
            upstream.close()

    async def forward():
        chunks = upstream.iter_content(4096)
        try:
            while chunk := await asyncio.to_thread(next, chunks, None):
                yield chunk
        except requests.RequestException:
            return
        finally:
            upstream.close()

    return StreamingResponse(forward(), status_code=upstream.status_code, headers=headers)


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
    uvicorn.run(app, host="127.0.0.1" if IS_WORKER else "0.0.0.0", port=int(os.environ.get("TRICOLOR_API_PORT", "8000")), log_level="warning", access_log=False)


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
    try:
        ui.mainloop()
    finally:
        analyses.close()


if __name__ == "__main__":
    main()
