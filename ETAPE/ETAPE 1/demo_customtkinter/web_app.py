from __future__ import annotations

import json
import math
import os
import queue
import threading
import time
from collections import defaultdict
from pathlib import Path

import av
import cv2
import numpy as np
import pandas as pd
import requests
import streamlit as st
from streamlit_drawable_canvas import st_canvas
import supervision as sv
import torch
from PIL import Image
from aiortc.contrib.media import MediaPlayer, MediaRecorder
from streamlit_webrtc import WebRtcMode, webrtc_streamer
from ultralytics import YOLO

from app import AdaptiveConfig, BGR, COLORS, DIRECTIONS, VEHICLES, ZoneMetrics, in_polygon

DATA_DIR = Path(os.environ.get("TRICOLOR_DATA_DIR", "/data"))
CONFIG_PATH = Path(os.environ.get("TRICOLOR_CONFIG", "/root/.config/tricolorai/control_config.json"))
EXPORT_DIR = Path(os.environ.get("TRICOLOR_EXPORT_DIR", "/exports"))
DEFAULT_ZONES = Path(os.environ.get("TRICOLOR_ZONES", "/data/zones_video2_horizontal.json"))


def load_config() -> AdaptiveConfig:
    try:
        return AdaptiveConfig.model_validate_json(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return AdaptiveConfig()


def save_config(config: AdaptiveConfig) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(config.model_dump_json(indent=2), encoding="utf-8")


def model_files() -> list[str]:
    return sorted(p.name for p in DATA_DIR.iterdir() if p.suffix.lower() in {".engine", ".onnx", ".pt"})


def video_files() -> list[str]:
    return sorted(p.name for p in DATA_DIR.iterdir() if p.suffix.lower() in {".mp4", ".mov", ".avi", ".mkv"})


def zone_profiles() -> list[str]:
    return sorted(p.name for p in DATA_DIR.glob("*.json"))


def persist_upload(uploaded, allowed: set[str]) -> str | None:
    if uploaded is None:
        return None
    suffix = Path(uploaded.name).suffix.lower()
    if suffix not in allowed:
        st.error(f"Format non pris en charge : {suffix}")
        return None
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    destination = DATA_DIR / Path(uploaded.name).name
    destination.write_bytes(uploaded.getbuffer())
    return destination.name


@st.cache_resource(show_spinner="Chargement du modèle sur CUDA…")
def load_model(path: str):
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA n'est pas disponible dans le conteneur.")
    model = YOLO(path, task="detect")
    if Path(path).suffix.lower() == ".pt":
        model.to("cuda:0")
    return model


class TrafficProcessor:
    def __init__(self, model_path: str, zones_path: Path | None, config: AdaptiveConfig):
        self.model_path = model_path
        self.model = load_model(model_path)
        self.config = config
        self.profile = json.loads(zones_path.read_text(encoding="utf-8")) if zones_path and zones_path.exists() else {}
        self.zones = self.profile.get("zones", {d: {"in": [], "out": []} for d in DIRECTIONS})
        self.custom_zones = self.profile.get("custom_zones", {})
        self.custom_zone_classes = self.profile.get("custom_zone_classes", {})
        self.count_lines = self.profile.get("count_lines", {})
        self.zone_metrics = {name: {"count": 0, "max_dwell": 0.0, "classes": {}} for name in self.custom_zones}
        self.line_counts = {name: defaultdict(int) for name in self.count_lines}
        self.tracker = sv.ByteTrack()
        self.lock = threading.RLock()
        self.tracks: dict[int, dict] = {}
        self.routes = defaultdict(set)
        self.metrics = {direction: ZoneMetrics(direction=direction) for direction in DIRECTIONS}
        self.frame_index = 0
        self.video_fps = 30.0
        self.processing_fps = 0.0
        self.gpu_util = 0
        self.active_stops: dict[int, dict] = {}
        self.latest_raw: np.ndarray | None = None
        self.latest_annotated: np.ndarray | None = None
        self.telegram_status = "Alertes Telegram prêtes"
        self.alert_queue: queue.Queue = queue.Queue(maxsize=32)
        self.alert_state: dict[int, float] = {}
        self.telegram_thread = threading.Thread(target=self._telegram_worker, daemon=True, name="web-telegram-alerts")
        self.telegram_thread.start()
        self.last_started = time.perf_counter()
        self.annotators = {
            direction: sv.BoxCornerAnnotator(
                color=sv.Color.from_hex(COLORS[direction]), thickness=2, corner_length=20
            )
            for direction in DIRECTIONS
        }
        self.unknown_annotator = sv.BoxCornerAnnotator(
            color=sv.Color.from_hex("#CBD5E1"), thickness=2, corner_length=20
        )

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "fps": self.processing_fps,
                "gpu": self.gpu_util,
                "metrics": {key: value.model_dump() for key, value in self.metrics.items()},
                "routes": {
                    f"{origin}>{destination}": len(self.routes[(origin, destination)])
                    for origin in DIRECTIONS
                    for destination in DIRECTIONS
                },
                "named_zones": self.zone_metrics,
                "lines": {name: dict(counts) for name, counts in self.line_counts.items()},
                "stops": [dict(item) for item in self.active_stops.values()],
                "telegram": self.telegram_status,
                "recording": False,
            }

    def _send_telegram(self, item: dict) -> None:
        credentials_path = Path(os.environ.get("TRICOLOR_TELEGRAM_CONFIG", str(CONFIG_PATH.parent / "telegram.json")))
        credentials = json.loads(credentials_path.read_text(encoding="utf-8"))
        token = credentials.get("bot_token", credentials.get("token", ""))
        chat_id = credentials.get("chat_id", "")
        if not token or not chat_id:
            raise RuntimeError("Identifiants Telegram absents du volume persistant.")
        ok, crop = cv2.imencode(".jpg", item["crop"])
        ok2, full = cv2.imencode(".jpg", item["frame"])
        if not ok or not ok2:
            raise RuntimeError("Encodage JPEG de l’alerte impossible.")
        caption = (f"🚨 VÉHICULE IMMOBILE\nLieu : {item['location']}\nClasse : {item['class']}\n"
                   f"Zone : {item['zone']}\nArrêt : {item['delay']:.1f} s")
        url = f"https://api.telegram.org/bot{token}/sendMediaGroup"
        files = {"photo1": ("crop.jpg", crop.tobytes(), "image/jpeg"), "photo2": ("frame.jpg", full.tobytes(), "image/jpeg")}
        media = [{"type":"photo", "media":"attach://photo1", "caption":caption}, {"type":"photo", "media":"attach://photo2"}]
        response = requests.post(url, data={"chat_id": chat_id, "media": json.dumps(media)}, files=files, timeout=20)
        response.raise_for_status()
        if not response.json().get("ok"):
            raise RuntimeError("Telegram a refusé l’envoi.")

    def _telegram_worker(self) -> None:
        while True:
            payload = self.alert_queue.get()
            try:
                self._send_telegram(payload)
                self.telegram_status = f"Alerte Telegram envoyée · {payload['class']} · {payload['delay']:.1f} s"
            except Exception as exc:
                self.telegram_status = f"Échec Telegram : {exc}"
            finally:
                self.alert_queue.task_done()

    def send_manual_alerts(self) -> str:
        if not self.active_stops or self.latest_raw is None or self.latest_annotated is None:
            return "Aucun véhicule immobilisé confirmé à envoyer."
        if not self.config.camera_location.strip():
            return "Renseignez la localisation de la caméra."
        for ident, stop in list(self.active_stops.items()):
            item = self._alert_payload(ident, stop)
            try:
                self.alert_queue.put_nowait(item)
            except queue.Full:
                return "File d’alertes occupée, réessayez."
        return "Alerte manuelle mise en file d’envoi."

    def _alert_payload(self, ident: int, stop: dict) -> dict:
        h, w = self.latest_raw.shape[:2]
        x1, y1, x2, y2 = [int(v) for v in stop["xyxy"]]
        pad = 20
        crop = self.latest_raw[max(0,y1-pad):min(h,y2+pad), max(0,x1-pad):min(w,x2+pad)].copy()
        return {"crop": crop, "frame": self.latest_annotated.copy(), "location": self.config.camera_location,
                "class": stop["class"], "zone": stop["zone"], "delay": stop["delay"]}

    def __call__(self, frame: av.VideoFrame) -> av.VideoFrame:
        started = time.perf_counter()
        image = frame.to_ndarray(format="bgr24")
        self.video_fps = float(frame.rate) if frame.rate else self.video_fps
        self.frame_index += 1
        now = self.frame_index / max(self.video_fps, 1.0)

        use_half = Path(self.model_path).suffix.lower() != ".onnx"
        predictions = self.model(image, verbose=False, conf=getattr(self, "confidence", 0.15), device=0, half=use_half, imgsz=640)[0]
        detected = sv.Detections.from_ultralytics(predictions)
        if detected.class_id is not None:
            mask = np.array(
                [str(predictions.names[int(class_id)]).lower() in getattr(self, "selected_classes", VEHICLES) for class_id in detected.class_id],
                dtype=bool,
            )
            detected = detected[mask]
        tracked = self.tracker.update_with_detections(detected)

        counts = {direction: 0 for direction in DIRECTIONS}
        waits = {direction: [] for direction in DIRECTIONS}
        named_counts = {name: 0 for name in self.custom_zones}
        named_classes = {name: defaultdict(int) for name in self.custom_zones}
        named_dwell = {name: 0.0 for name in self.custom_zones}
        line_counts = {name: defaultdict(int) for name in self.count_lines}
        annotation_indices = {direction: [] for direction in DIRECTIONS}
        unknown_indices: list[int] = []
        raw_frame = image.copy()

        with self.lock:
            if tracked.tracker_id is not None:
                for index, identifier in enumerate(tracked.tracker_id):
                    track_id = int(identifier)
                    if track_id < 0:
                        continue
                    x1, y1, x2, y2 = tracked.xyxy[index]
                    center = ((float(x1) + float(x2)) / 2, (float(y1) + float(y2)) / 2)
                    state = self.tracks.setdefault(
                        track_id,
                        {"origin": None, "center": None, "last": None, "still": 0.0, "wait": 0.0, "outs": set(), "zones": set(), "class": ""},
                    )
                    class_name = str(predictions.names[int(tracked.class_id[index])]).lower() if tracked.class_id is not None else "objet"
                    state["class"] = class_name
                    entries = [d for d in DIRECTIONS if in_polygon(self.zones[d]["in"], center)]
                    exits = [d for d in DIRECTIONS if in_polygon(self.zones[d]["out"], center)]
                    in_named = [name for name, poly in self.custom_zones.items() if in_polygon(poly, center)
                                and (not self.custom_zone_classes.get(name) or class_name in self.custom_zone_classes[name])]
                    for name in in_named:
                        named_counts[name] += 1
                        named_classes[name][class_name] += 1
                        named_dwell[name] = max(named_dwell[name], state["wait"] + state["still"])
                    previous_center = state["center"]
                    if previous_center is not None:
                        for line_name, endpoints in self.count_lines.items():
                            (ax, ay), (bx, by) = endpoints
                            a = (int(ax), int(ay)); b = (int(bx), int(by))
                            p = (int(previous_center[0]), int(previous_center[1])); q = (int(center[0]), int(center[1]))
                            old_side = (b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0])
                            new_side = (b[0]-a[0])*(q[1]-a[1])-(b[1]-a[1])*(q[0]-a[0])
                            if old_side * new_side < 0:
                                line_counts[line_name][class_name] += 1
                    if state["origin"] is None and entries:
                        state["origin"] = entries[0]
                    if state["origin"]:
                        for destination in exits:
                            if destination not in state["outs"]:
                                self.routes[(state["origin"], destination)].add(track_id)
                                state["outs"].add(destination)
                    if state["last"] is not None and state["center"] is not None:
                        delta = now - state["last"]
                        if 0 < delta <= 2 and math.dist(center, state["center"]) / delta < 5:
                            state["still"] += delta
                        else:
                            state["still"] = 0.0
                    state["center"], state["last"] = center, now
                    for direction in entries:
                        counts[direction] += 1
                        waits[direction].append(state["wait"])
                    if state["origin"] in DIRECTIONS:
                        annotation_indices[state["origin"]].append(index)
                    else:
                        unknown_indices.append(index)

            for direction in DIRECTIONS:
                metric = self.metrics[direction]
                metric.vehicle_count = counts[direction]
                metric.average_wait_seconds = (
                    sum(waits[direction]) / len(waits[direction]) if waits[direction] else 0.0
                )
                metric.exited_vehicles = len(
                    set().union(*(self.routes[(direction, other)] for other in DIRECTIONS))
                )
            self.zone_metrics = {name: {"count": named_counts[name], "max_dwell": round(named_dwell[name], 1),
                                        "classes": dict(named_classes[name])} for name in self.custom_zones}
            self.line_counts = {name: defaultdict(int, line_counts[name]) for name in self.count_lines}
            active = {}
            for index, identifier in enumerate(tracked.tracker_id if tracked.tracker_id is not None else []):
                track_id = int(identifier)
                state = self.tracks.get(track_id)
                if not state or state["still"] < self.config.stationary_alert_delay:
                    continue
                x1,y1,x2,y2 = tracked.xyxy[index].tolist()
                active[track_id] = {"class": state["class"], "delay": round(state["still"],1),
                                    "zone": next(iter(in_named), "Voie surveillée"), "xyxy": [x1,y1,x2,y2]}
                interval = self.config.telegram_reminder_interval
                last_sent = self.alert_state.get(track_id, now - interval)
                if self.config.telegram_alerts_enabled and self.config.camera_location.strip() and now-last_sent >= interval:
                    self.alert_state[track_id] = now
                    try:
                        self.alert_queue.put_nowait({"crop": raw_frame[max(0,int(y1)-20):min(raw_frame.shape[0],int(y2)+20), max(0,int(x1)-20):min(raw_frame.shape[1],int(x2)+20)].copy(),
                                                     "frame": image.copy(), "location": self.config.camera_location,
                                                     "class": state["class"], "zone": active[track_id]["zone"], "delay": state["still"]})
                    except queue.Full:
                        self.telegram_status = "File Telegram pleine : rappel reporté."
            self.active_stops = active
            for ident in list(self.alert_state):
                if ident not in active:
                    self.alert_state.pop(ident, None)

        annotation_color = sv.Color.from_hex(getattr(self, "annotation_color", "#00E838"))
        style = getattr(self, "annotation_style", "Coins")
        box_annotator = {
            "Cadre + label": sv.BoxAnnotator(color=annotation_color, thickness=3),
            "Cadre arrondi": sv.RoundBoxAnnotator(color=annotation_color, thickness=3),
            "Coins": sv.BoxCornerAnnotator(color=annotation_color, thickness=3, corner_length=16),
            "Triangle": sv.TriangleAnnotator(color=annotation_color, base=18, height=18),
            "Point": sv.DotAnnotator(color=annotation_color, radius=6),
        }[style]
        for direction, indices in annotation_indices.items():
            if indices:
                subset = tracked[np.asarray(indices, dtype=int)]
                image = box_annotator.annotate(scene=image, detections=subset)
                labels = [str(predictions.names[int(class_id)]) for class_id in subset.class_id]
                image = sv.LabelAnnotator(color=annotation_color, text_color=sv.Color.WHITE).annotate(
                    scene=image, detections=subset, labels=labels
                )
        if unknown_indices:
            image = self.unknown_annotator.annotate(
                scene=image, detections=tracked[np.asarray(unknown_indices, dtype=int)]
            )
        image = self.draw_zones(image)
        for stop in self.active_stops.values():
            x1,y1,x2,y2 = [int(v) for v in stop["xyxy"]]
            cv2.rectangle(image, (x1,y1), (x2,y2), (0,0,255), 3)
            cv2.putText(image, f"STOP {stop['delay']:.1f}s", (x1,max(24,y1-8)), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (255,255,255), 3, cv2.LINE_AA)
            cv2.putText(image, f"STOP {stop['delay']:.1f}s", (x1,max(24,y1-8)), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0,0,255), 2, cv2.LINE_AA)
        with self.lock:
            self.latest_raw = raw_frame
            self.latest_annotated = image.copy()

        elapsed = max(time.perf_counter() - started, 1e-6)
        with self.lock:
            self.processing_fps = 1.0 / elapsed
            if self.frame_index % 12 == 0:
                try:
                    self.gpu_util = int(torch.cuda.utilization())
                except Exception:
                    self.gpu_util = 0
        return av.VideoFrame.from_ndarray(image, format="bgr24")

    def draw_zones(self, image: np.ndarray) -> np.ndarray:
        for direction in DIRECTIONS:
            for role in ("in", "out"):
                points = self.zones[direction][role]
                if len(points) < 3:
                    continue
                shape = np.asarray(points, dtype=np.int32)
                overlay = image.copy()
                cv2.fillPoly(overlay, [shape], BGR[direction])
                alpha = 0.18 if role == "in" else 0.08
                image = cv2.addWeighted(overlay, alpha, image, 1 - alpha, 0)
                cv2.polylines(image, [shape], True, BGR[direction], 2)
        return image


class HttpVideoRunner:
    """Traite la vidéo en arrière-plan et publie la dernière image via HTTP Streamlit."""

    def __init__(self, video_path: str, processor: TrafficProcessor, recording_path: Path):
        self.video_path = video_path
        self.processor = processor
        self.recording_path = recording_path
        self.lock = threading.RLock()
        self.latest_frame: np.ndarray | None = None
        self.running = False
        self.record = False
        self.thread: threading.Thread | None = None
        self.error: str | None = None

    def start(self) -> None:
        self.stop()
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True, name="tricolor-http-video")
        self.thread.start()

    def stop(self) -> None:
        self.running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2.0)
        self.thread = None

    def frame(self) -> np.ndarray | None:
        with self.lock:
            return None if self.latest_frame is None else self.latest_frame.copy()

    def _run(self) -> None:
        capture = cv2.VideoCapture(self.video_path)
        if not capture.isOpened():
            self.error = f"Impossible d’ouvrir la source : {self.video_path}"
            self.running = False
            return
        fps = capture.get(cv2.CAP_PROP_FPS)
        fps = fps if math.isfinite(fps) and fps >= 1 else 30.0
        writer = None
        try:
            while self.running:
                started = time.perf_counter()
                ok, image = capture.read()
                if not ok:
                    capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    self.processor.tracker = sv.ByteTrack()
                    self.processor.tracks.clear()
                    continue
                source = av.VideoFrame.from_ndarray(image, format="bgr24")
                source.rate = round(fps)
                processed = self.processor(source).to_ndarray(format="bgr24")
                with self.lock:
                    self.latest_frame = processed
                if self.record:
                    if writer is None:
                        self.recording_path.parent.mkdir(parents=True, exist_ok=True)
                        height, width = processed.shape[:2]
                        writer = cv2.VideoWriter(
                            str(self.recording_path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height)
                        )
                    writer.write(processed)
                elif writer is not None:
                    writer.release()
                    writer = None
                delay = (1.0 / fps) - (time.perf_counter() - started)
                if delay > 0:
                    time.sleep(delay)
        except Exception as exc:
            self.error = f"Échec du traitement : {type(exc).__name__} — {exc}"
            self.running = False
        finally:
            capture.release()
            if writer is not None:
                writer.release()


st.set_page_config(page_title="Tricolor AI Web", page_icon="🚦", layout="wide")
st.title("🚦 Tricolor AI — Analyse adaptative du trafic")
st.caption("Interface navigateur · inférence CUDA · traitement en arrière-plan · données persistantes")

config = load_config()
with st.sidebar:
    st.header("Configuration")
    models = model_files()
    videos = video_files()
    with st.expander("Importer depuis cet ordinateur"):
        model_upload = st.file_uploader("Modèle (.engine, .onnx, .pt)", type=["engine", "onnx", "pt"])
        if st.button("Importer le modèle") and model_upload:
            persist_upload(model_upload, {".engine", ".onnx", ".pt"})
            st.rerun()
        video_upload = st.file_uploader("Vidéo (.mp4, .mov, .avi, .mkv)", type=["mp4", "mov", "avi", "mkv"])
        if st.button("Importer la vidéo") and video_upload:
            persist_upload(video_upload, {".mp4", ".mov", ".avi", ".mkv"})
            st.rerun()
    if not models:
        st.error("Aucun modèle trouvé dans /data. Importez un modèle.")
        st.stop()
    default_model = next((name for name in ("traffic-P1.pt", "traffic-P1.engine", "traffic-P1.onnx") if name in models), models[0])
    default_video = videos[0] if videos else ""
    selected_model = st.selectbox("Modèle", models, index=models.index(default_model), key="model_select_web_v2")
    if videos:
        selected_video = st.selectbox("Source vidéo", videos, index=videos.index(default_video))
    else:
        st.error("Aucune vidéo trouvée dans /data. Importez une vidéo.")
        st.stop()
    source_camera = st.text_input("Ou flux caméra / RTSP", placeholder="rtsp://… ou http://…")
    if source_camera.strip():
        selected_video = source_camera.strip()
    profile_names = zone_profiles()
    profile_choice = st.selectbox("Profil de zones", ["Sans zones", *profile_names])
    profile_upload = st.file_uploader("Importer un profil JSON", type=["json"], key="zone_upload")
    if st.button("Importer le profil") and profile_upload:
        persist_upload(profile_upload, {".json"})
        st.rerun()
    profile_path = DATA_DIR / profile_choice if profile_choice != "Sans zones" else None
    annotation_style = st.selectbox("Style d’annotation", ["Cadre + label", "Cadre arrondi", "Coins", "Triangle", "Point"])
    annotation_color = st.selectbox("Couleur des annotations", ["Vert vif", "Rouge vif", "Bleu", "Violet"])
    class_names = ["car", "truck", "motorcycle", "person", "bus"]
    selected_classes = st.multiselect("Classes à détecter", class_names, default=class_names)
    confidence = st.slider("Seuil de confiance", 0.01, 0.99, 0.15, 0.01)
    max_vehicles = st.number_input("Véhicules max / zone", 1, 500, config.max_vehicles)
    max_wait = st.number_input("Attente maximale (s)", 0.0, 600.0, config.max_wait)
    min_green = st.number_input("Vert minimum (s)", 0.0, 300.0, config.min_green)
    max_green = st.number_input("Vert maximum (s)", 0.0, 600.0, config.max_green)
    yellow_time = st.number_input("Temps jaune (s)", 0.0, 30.0, config.yellow_time)
    all_red_time = st.number_input("Rouge intégral (s)", 0.0, 30.0, config.all_red_time)
    stop_delay = st.number_input("Délai arrêt véhicule (s)", 1.0, 3600.0, config.stationary_alert_delay)
    telegram_enabled = st.toggle("Alertes et rappels Telegram", value=config.telegram_alerts_enabled)
    reminder_seconds = st.number_input("Intervalle de rappel (s)", 5, 3600, config.telegram_reminder_interval, step=5)
    camera_location = st.text_input("Localisation de la caméra", config.camera_location)
    current_config = AdaptiveConfig(
        max_vehicles=max_vehicles,
        max_wait=max_wait,
        min_green=min_green,
        max_green=max_green,
        yellow_time=yellow_time,
        all_red_time=all_red_time,
        stationary_alert_delay=stop_delay,
        telegram_alerts_enabled=telegram_enabled,
        telegram_reminder_interval=reminder_seconds,
        camera_location=camera_location,
    )
    if st.button("Enregistrer la configuration", use_container_width=True):
        save_config(current_config)
        st.success("Configuration enregistrée dans le volume persistant.")
    record_output = st.toggle("Enregistrer la vidéo traitée", value=False)

    st.subheader("Dessiner les zones et les lignes")
    if True:
        try:
            zone_doc = json.loads(profile_path.read_text(encoding="utf-8")) if profile_path and profile_path.exists() else {"size":[1280,720], "zones":{d:{"in":[],"out":[]} for d in DIRECTIONS}, "custom_zones":{},"custom_zone_classes":{},"count_lines":{}}
            base_image = cv2.imread(str(DATA_DIR / selected_video)) if Path(selected_video).suffix.lower() in {".jpg", ".png", ".jpeg"} else None
            if base_image is None:
                cap = cv2.VideoCapture(str(DATA_DIR / selected_video))
                ok, base_image = cap.read()
                cap.release()
            if base_image is not None:
                rgb = cv2.cvtColor(base_image, cv2.COLOR_BGR2RGB)
                h, w = rgb.shape[:2]
                scale = min(900 / w, 520 / h, 1.0)
                editor_bg = cv2.resize(rgb, (int(w * scale), int(h * scale)))
                draw_mode = st.selectbox("Outil", ["polygon", "line"])
                zone_label = st.text_input("Nom de la zone / ligne", "Zone 1")
                st.image(editor_bg, caption="Image de référence — tracez la zone ou la ligne dans la surface juste en dessous.", use_container_width=True)
                canvas = st_canvas(drawing_mode=draw_mode, stroke_color="#00E838", stroke_width=3, key=f"canvas:{selected_video}:{profile_choice}:{draw_mode}", height=editor_bg.shape[0], width=editor_bg.shape[1], update_streamlit=True)
                if st.button("Enregistrer le dessin", type="primary") and canvas.json_data:
                    objects = canvas.json_data.get("objects", [])
                    if objects:
                        coords = []
                        for obj in objects:
                            if obj.get("type") == "line":
                                coords = [[obj.get("x1",0)/scale,obj.get("y1",0)/scale],[obj.get("x2",0)/scale,obj.get("y2",0)/scale]]
                            elif obj.get("type") == "path":
                                coords = [[pt[1][1]/scale,pt[1][2]/scale] for pt in obj.get("path",[]) if len(pt)>2]
                        if coords:
                            if draw_mode == "line":
                                zone_doc.setdefault("count_lines", {})[zone_label] = coords[:2]
                            else:
                                zone_doc.setdefault("custom_zones", {})[zone_label] = coords
                                zone_doc.setdefault("custom_zone_classes", {})[zone_label] = selected_classes
                            zone_doc["size"] = [w, h]
                            save_to = DATA_DIR / f"zones_{Path(selected_video).stem}_web.json"
                            save_to.write_text(json.dumps(zone_doc, indent=2), encoding="utf-8")
                            st.success(f"Dessin enregistré : {zone_label}")
                            st.rerun()
        except Exception as exc:
            st.warning(f"Éditeur de zones indisponible pour cette source : {exc}")

processor_key = f"processor::{selected_model}::{selected_video}"
if processor_key not in st.session_state:
    st.session_state[processor_key] = TrafficProcessor(
        str(DATA_DIR / selected_model), profile_path, current_config
    )
processor: TrafficProcessor = st.session_state[processor_key]
processor.config = current_config
processor.confidence = confidence
processor.selected_classes = set(selected_classes)
processor.annotation_style = annotation_style
processor.annotation_color = {"Vert vif":"#00E838", "Rouge vif":"#FF1010", "Bleu":"#2563EB", "Violet":"#A855F7"}[annotation_color]

video_path = selected_video if source_camera.strip() else str(DATA_DIR / selected_video)
EXPORT_DIR.mkdir(parents=True, exist_ok=True)
recording_path = EXPORT_DIR / f"{Path(selected_video).stem}_web_traitee.mp4"

left, right = st.columns([2.2, 1])
runner_key = f"runner::{selected_model}::{selected_video}"
if runner_key not in st.session_state:
    st.session_state[runner_key] = HttpVideoRunner(video_path, processor, recording_path)
runner: HttpVideoRunner = st.session_state[runner_key]
runner.record = record_output

with left:
    st.subheader("Vidéo traitée")
    start_col, stop_col = st.columns(2)
    if start_col.button("Démarrer / Recommencer", type="primary", width="stretch"):
        runner.start()
    if stop_col.button("Arrêter", width="stretch"):
        runner.stop()

    @st.fragment(run_every=0.2)
    def live_video():
        latest = runner.frame()
        if latest is None:
            st.info("Cliquez sur « Démarrer / Recommencer » pour lancer le traitement.")
        else:
            st.image(latest, channels="BGR", width="stretch")

    live_video()
    if recording_path.exists() and not runner.running:
        with recording_path.open("rb") as recording:
            st.download_button(
                "Télécharger la vidéo traitée",
                data=recording,
                file_name=recording_path.name,
                mime="video/mp4",
                width="stretch",
            )

with right:
    @st.fragment(run_every=1.0)
    def live_dashboard():
        snapshot = processor.snapshot()
        metrics = snapshot["metrics"]
        metric_columns = st.columns(2)
        metric_columns[0].metric("Inférence", f"{snapshot['fps']:.1f} FPS")
        metric_columns[1].metric("GPU", f"{snapshot['gpu']} %")

        rows = []
        alerts = []
        for direction in DIRECTIONS:
            item = metrics[direction]
            alert = item["vehicle_count"] >= current_config.max_vehicles or item["average_wait_seconds"] >= current_config.max_wait
            if alert:
                alerts.append(direction)
            rows.append(
                {
                    "Direction": direction,
                    "Véhicules": item["vehicle_count"],
                    "Attente (s)": round(item["average_wait_seconds"], 1),
                    "Sortis": item["exited_vehicles"],
                }
            )
        if alerts:
            st.error("Seuil dépassé : " + ", ".join(alerts))
        else:
            st.success("État des zones : normal")
        frame = pd.DataFrame(rows).set_index("Direction")
        st.subheader("Nombre de voitures dans la zone")
        st.bar_chart(frame["Véhicules"], color="#22c55e")
        st.subheader("Temps moyen dans la zone")
        st.bar_chart(frame["Attente (s)"], color="#f59e0b")
        st.dataframe(frame, use_container_width=True)
        if snapshot["named_zones"]:
            st.subheader("Zones nommées · présence et durée maximale")
            zrows = [{"Zone":name,"Objets présents":value["count"],"Durée max (s)":value["max_dwell"],
                      "Classes":", ".join(f"{k}: {v}" for k,v in value["classes"].items()) or "—"}
                     for name,value in snapshot["named_zones"].items()]
            st.dataframe(pd.DataFrame(zrows), use_container_width=True, hide_index=True)
        if snapshot["lines"]:
            st.subheader("Passages comptés par ligne et classe")
            st.dataframe(pd.DataFrame([{"Ligne": n, **counts} for n,counts in snapshot["lines"].items()]).fillna(0), use_container_width=True, hide_index=True)
        st.subheader("Arrêts confirmés")
        if snapshot["stops"]:
            st.dataframe(pd.DataFrame([{k:v for k,v in item.items() if k != "xyxy"} for item in snapshot["stops"]]), use_container_width=True, hide_index=True)
        else:
            st.caption("Aucun objet immobile confirmé.")
        st.caption(snapshot["telegram"])

    live_dashboard()

with left:
    if st.button("Envoyer l’alerte Telegram maintenant", help="Envoie le crop et la frame complète pour chaque arrêt confirmé."):
        st.session_state["manual_alert_status"] = processor.send_manual_alerts()
    if st.session_state.get("manual_alert_status"):
        st.info(st.session_state["manual_alert_status"])
    if runner.error:
        st.error(runner.error)
