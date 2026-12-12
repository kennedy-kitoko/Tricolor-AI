from __future__ import annotations

import json
import logging
import math
import os
import sqlite3
from contextlib import closing
import uuid
import hashlib
import subprocess
import queue
import shutil
import threading
import time
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from tkinter import Canvas, filedialog, messagebox, ttk

import cv2
import customtkinter as ctk
import numpy as np
import requests
from PIL import Image, ImageTk
from ultralytics import YOLO
import torch
import supervision as sv

from traffic_capture import CAMERA_PREFIX, VIDEO_EXTENSIONS, discover_camera_sources, open_video_capture
from traffic_video_layers import TRACE_THICKNESS, Observation, VideoLayers
from traffic_slowdown import LaneSlowdown, SlowdownMonitor
from traffic_plate import PlateOCR
from traffic_models import (
    AdaptiveConfig, DIRECTIONS, LineMetrics, NO_ZONES, ProcessingReport, ReportRepository, SourceSpec,
    ZoneMetrics, ZoneProfile, ZoneWaitAlert, approach_polygons, read_interface_language, telegram_alert_caption,
)


def draw_movement(video_layers, image, lines, now):
    route = video_layers.options["route"]
    origin, _, destination = route.partition(" → ")
    if origin == destination or origin not in lines or destination not in lines:
        return
    height, width = image.shape[:2]
    start, end = (np.mean(lines[name], axis=0) for name in (origin, destination))
    manual = getattr(video_layers, "movement_points", None)
    points = manual[1] if manual and manual[0] == route else []
    polygon = np.rint([start, *points, end]).astype(np.int32)
    polygon[:, 0] = np.clip(polygon[:, 0], 0, width - 1)
    polygon[:, 1] = np.clip(polygon[:, 1], 0, height - 1)
    cv2.polylines(image, [polygon], False, (28, 235, 115), 3, cv2.LINE_AA)
    spacing = max(22, width / 40)
    offset = now * spacing * 1.5 % spacing
    for start, end in zip(polygon[:-1], polygon[1:]):
        delta = end - start
        length = np.linalg.norm(delta)
        if not length:
            continue
        direction = delta / length
        for distance in np.arange(offset, length, spacing):
            tip = start + direction * distance
            tail = tip - direction * min(spacing * .35, distance)
            if distance > 2:
                cv2.arrowedLine(image, tuple(np.rint(tail).astype(int)), tuple(np.rint(tip).astype(int)),
                                (255, 255, 255), 3, cv2.LINE_AA, tipLength=.65)
        offset = (offset - length) % spacing
    for point in polygon:
        cv2.circle(image, tuple(point), 5, (28, 235, 115), -1, cv2.LINE_AA)
        cv2.circle(image, tuple(point), 5, (255, 255, 255), 1, cv2.LINE_AA)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
LOGGER = logging.getLogger("tricolorai")

COLORS = {"N": "#E6194B", "S": "#3CB44B", "E": "#FFE119", "O": "#3C76D1"}
BGR = {k: tuple(int(v[i:i+2], 16) for i in (5,3,1)) for k,v in COLORS.items()}
# Classes conservées pour l'affichage et le suivi.  Les modèles entraînés
# peuvent nommer la moto « motorcycle », « motorbike » ou « bike ».
DETECTABLE_CLASSES = {"car", "truck", "bus", "motorcycle", "motorbike", "bike", "person"}
CLASS_NAME_ALIASES = {
    "men": "person", "man": "person", "human": "person", "personne": "person",
    "camion": "truck", "voiture": "car", "moto": "motorcycle",
    "motorbike": "motorcycle", "bike": "motorcycle", "autobus": "bus",
}


def canonical_class_name(value: object) -> str:
    name = str(value).lower().strip()
    return CLASS_NAME_ALIASES.get(name, name)
VEHICLES = {"car", "truck", "bus", "motorcycle", "motorbike", "bike"}
TRAFFIC_GREEN = "#72F000"
TRAFFIC_RED = "#FF1010"
UI = {
    "header": "#062e24",
    "panel": "#0b3b2e",
    "surface": "#124b3a",
    "surface_alt": "#165744",
    "canvas": "#06251e",
    "green": "#16a34a",
    "green_hover": "#15803d",
    "green_light": "#86efac",
    "teal": "#0f766e",
    "blue": "#0f766e",
    "purple": "#047857",
    "muted": "#28594a",
}


def occupancy_ratio(zone_mask: np.ndarray, detections: sv.Detections) -> float:
    """Fraction of zone pixels covered by the union of the selected boxes."""
    zone_pixels = int(np.count_nonzero(zone_mask))
    if zone_pixels == 0 or not len(detections):
        return 0.0
    covered = np.zeros(zone_mask.shape, dtype=bool)
    height, width = zone_mask.shape
    for x1, y1, x2, y2 in detections.xyxy:
        left = max(0, min(width, int(np.floor(x1))))
        top = max(0, min(height, int(np.floor(y1))))
        right = max(0, min(width, int(np.ceil(x2))))
        bottom = max(0, min(height, int(np.ceil(y2))))
        if right > left and bottom > top:
            covered[top:bottom, left:right] = True
    return float(np.count_nonzero(covered & zone_mask) / zone_pixels)


class TrafficIconAnnotator:
    """Render bundled PNG icons on both current and legacy Supervision versions."""

    def __init__(self, size: int = 32):
        self.size = size
        self.directory = Path(__file__).resolve().parent / "web" / "icons"
        factory = getattr(sv, "IconAnnotator", None)
        self.annotator = factory(icon_resolution_wh=(size, size)) if factory else None
        self.images: dict[tuple[str, int], np.ndarray] = {}

    def annotate(self, frame: np.ndarray, detections: sv.Detections, keys: list[str], *, keep_visible: bool = False, size: int | None = None) -> np.ndarray:
        paths = [self.directory / f"{key}.png" for key in keys]
        if not paths or any(not path.is_file() for path in paths):
            return frame
        if self.annotator is not None and not keep_visible and size is None:
            return self.annotator.annotate(frame, detections, icon_path=[str(path) for path in paths])
        size = self.size if size is None else size
        height, width = frame.shape[:2]
        for box, path in zip(detections.xyxy, paths):
            key = (path.stem, size)
            if key not in self.images:
                sprite = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
                if sprite is None or sprite.ndim != 3 or sprite.shape[2] != 4:
                    continue
                self.images[key] = cv2.resize(sprite, (size, size), interpolation=cv2.INTER_AREA)
            sprite = self.images[key]
            x = round((box[0] + box[2]) / 2 - size / 2)
            y = round(box[1]) - size
            if keep_visible and width >= size and height >= size:
                x = min(max(0, x), width - size)
                y = min(max(0, y), height - size)
            left, top = max(0, x), max(0, y)
            right, bottom = min(width, x + size), min(height, y + size)
            if right <= left or bottom <= top:
                continue
            overlay = sprite[top-y:bottom-y, left-x:right-x]
            opacity = overlay[:, :, 3:4] / 255.0
            roi = frame[top:bottom, left:right]
            roi[:] = overlay[:, :, :3] * opacity + roi * (1 - opacity)
        return frame


def in_polygon(points, point):
    return len(points) >= 3 and cv2.pointPolygonTest(np.array(points, np.float32), point, False) >= 0


class Demo(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Tricolor AI — ETAPE 1 : Observer")
        self.geometry("1450x850")
        self.minsize(1180, 720)
        self.configure(fg_color="#08111f")
        self.cap = None
        self.source = None
        self.frame = None
        self.photo = None
        self.running = False
        self.tick_job = None
        self.writer = None
        self.recording_path = None
        self.startup_zones_loaded = False
        self.fps = 25.0
        self.index = 0
        self.model = None
        self.tracker = None
        self.tracked_for_click = None
        self.crop_click_enabled = ctk.BooleanVar(value=False)
        data_dir = Path(os.environ.get("TRICOLOR_DATA_DIR", "/data"))
        plate_engine = data_dir / "license-plate-detector.engine"
        default_plate_model = plate_engine if plate_engine.is_file() else data_dir / "license-plate-detector.pt"
        self.plate_ocr = PlateOCR(Path(os.environ.get("TRICOLOR_PLATE_MODEL", str(default_plate_model))))
        self.selected_track_id = None
        self.crop_size = (300, 220)
        self.zones = {d: {"in": [], "out": []} for d in DIRECTIONS}
        self.custom_zones = {}
        self.named_zone_names = set()
        self.parking_zones = set()
        self.parking_active = {}
        self.parking_visits = defaultdict(list)
        self.custom_zone_class_filters = {}
        self.forbidden_zone_classes = {}
        self.forbidden_zone_names = set()
        self.forbidden_zone_mode = ctk.BooleanVar(value=False)
        self.custom_zone_metrics = {}
        self.stationary_thresholds = {}
        self.zone_vehicle_thresholds = {}
        self.forbidden_thresholds = {}
        self.forbidden_distance_px = {}
        self.stationary_alerts = {}
        self.forbidden_zone_alerts = {}
        self.event_snapshots = {}
        self.event_snapshot_files = {}
        self.clip_frames = deque(maxlen=160)
        self.clip_pending = {}
        self.clip_slot = -1
        self.report_event_history = []
        self.report_line_passages = []
        self.report_event_keys = set()
        self.report_class_frames = {}
        self.report_class_minutes = {}
        self.report_zone_max = {}
        self.report_speed_sum = 0.0
        self.report_speed_samples = 0
        self.report_speed_max = 0.0
        self.report_fps_sum = 0.0
        self.report_fps_max = 0.0
        self.report_fps_samples = 0
        self.report_object_peak = 0
        self.report_started_at = None
        self.report_finished = False
        self.last_processing_report = None
        self.custom_zone_detectors = {}
        self.count_lines = {}
        self.count_line_directions = {}
        self.count_line_classes: dict[str, set[str]] = {}
        self.wrong_way_lines = set()
        self.illegal_movements = set()
        self.movement_crossings = {}
        self.line_wrong_way_enabled = ctk.BooleanVar(value=False)
        self.line_counters = {}
        self.line_wrong_way_alerts = {}
        self.zone_wait_alerts = {}
        self.show_speed_labels = ctk.BooleanVar(value=False)
        self.speed_calibration_mode = False
        self.speed_calibration_points = []
        self.speed_width_var = ctk.StringVar(value="3.5")
        self.speed_length_var = ctk.StringVar(value="20")
        self.speed_calibration = {}
        self.speed_transform = None
        self.speed_histories = {}
        self.track_speeds = {}
        self.line_annotators = {}
        self.line_cards = {}
        self.zone_occupancy = {}
        self.zone_occupancy_history = {}
        self.drawing_line = ctk.BooleanVar(value=False)
        self.custom_zone_mode = ctk.BooleanVar(value=False)
        self.named_zone_enabled = ctk.BooleanVar(value=False)
        self.custom_zone_name = ctk.StringVar(value="Zone 1")
        self.custom_zone_classes = ctk.StringVar(value="car,person,motorcycle")
        self.stationary_threshold_var = ctk.StringVar(value="6")
        self.zone_vehicle_threshold_var = ctk.StringVar(value="20")
        self.forbidden_threshold_var = ctk.StringVar(value="6")
        self.zones_enabled = False
        self.zone_detectors = {d: {"in": None, "out": None} for d in DIRECTIONS}
        self.draft = []
        self.routes = defaultdict(set)
        self.route_classes = defaultdict(Counter)
        self.tracks = {}
        self.traversal_history = deque(maxlen=120)
        self.total_crossed_vehicles = 0
        self.average_traversal_seconds = 0.0
        self.zone_metrics = {d: ZoneMetrics(direction=d) for d in DIRECTIONS}
        self.card_frames = {}
        self.card_titles = {}
        self.processing_fps = 0.0
        self.gpu_util = 0
        self.display_every = max(1, int(os.environ.get("TRICOLOR_DISPLAY_EVERY", "1")))
        self.perf_history = deque(maxlen=60)
        self.data_dir = Path(os.environ.get("TRICOLOR_DATA_DIR", "/data"))
        self.zone_data_dir = Path(os.environ.get("TRICOLOR_ZONE_DIR", "/data_zone"))
        self.zone_data_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = Path(os.environ.get("TRICOLOR_CONFIG", "/root/.config/tricolorai/control_config.json"))
        self.telegram_config_path = Path(
            os.environ.get("TRICOLOR_TELEGRAM_CONFIG", str(self.config_path.parent / "telegram.json"))
        )
        config = self.read_control_config()
        self.slowdowns = SlowdownMonitor()
        self.video_layers = VideoLayers()
        self.slowdown_heatmap_opacity_by_source = config.slowdown_heatmap_opacity_by_source.copy()
        self.person_blur_by_source = config.person_blur_by_source.copy()
        self.zone_vehicle_threshold_var.set(str(config.max_vehicles))
        self.forbidden_threshold_var.set(str(config.stationary_alert_delay))
        self.direction = ctk.StringVar(value="N")
        self.role = ctk.StringVar(value="in")
        preferred_model = self.data_dir / "traffic-P1.engine"
        self.weights = ctk.StringVar(value=str(preferred_model) if preferred_model.is_file() else os.environ.get("TRICOLOR_MODEL", "yolo26n.pt"))
        self.model_choice = ctk.StringVar(value=Path(self.weights.get()).name)
        startup_source = os.environ.get("TRICOLOR_VIDEO", "")
        self.video_choice = ctk.StringVar(
            value="Caméra USB (direct)" if startup_source.startswith(("http://", "https://")) else Path(startup_source).name
        )
        self.zone_choice = ctk.StringVar(value=Path(os.environ.get("TRICOLOR_ZONES", "")).name)
        self.annotation_style = ctk.StringVar(value=config.annotation_style)
        self.label_size_percent = config.label_size_percent
        self.marker_size_percent = config.marker_size_percent
        self.marker_glow_enabled = config.marker_glow_enabled
        self.marker_glow_percent = config.marker_glow_percent
        self.line_count_size_percent = config.line_count_size_percent
        self.line_count_label_style = config.line_count_label_style
        self.line_count_thickness = config.line_count_thickness
        self.count_line_stroke = config.count_line_stroke
        self.annotation_red = ctk.BooleanVar(value=config.annotation_red)
        self.annotation_color_text = ctk.StringVar(value="Annotations : vert")
        self.show_traces = ctk.BooleanVar(value=config.show_traces)
        self.show_detection_labels = ctk.BooleanVar(value=config.show_detection_labels)
        self.show_speed_labels = ctk.BooleanVar(value=config.show_speed_labels)
        self.crop_click_enabled = ctk.BooleanVar(value=config.crop_click_enabled)
        self.confidence_var = ctk.StringVar(value=str(config.confidence_threshold))
        selected_classes = set(config.selected_classes)
        self.class_selection = {name: ctk.BooleanVar(value=name in selected_classes) for name in ("car", "truck", "motorcycle", "person", "bus")}
        self.status = ctk.StringVar(value="Ouvrir une vidéo et dessiner les zones.")
        self.backend_status = ctk.StringVar(value=self.backend_name())
        self.gpu_status = ctk.StringVar(value="GPU · initialisation")
        self.performance_status = ctk.StringVar(value="0.0 FPS")
        self.record_button_text = ctk.StringVar(value="Enregistrer vidéo")
        self.max_vehicles_var = ctk.StringVar(value=str(config.max_vehicles))
        self.camera_vehicle_threshold_var = ctk.StringVar(value=str(config.camera_vehicle_threshold))
        self.max_wait_var = ctk.StringVar(value=str(config.max_wait))
        self.min_green_var = ctk.StringVar(value=str(config.min_green))
        self.max_green_var = ctk.StringVar(value=str(config.max_green))
        self.yellow_time_var = ctk.StringVar(value=str(config.yellow_time))
        self.all_red_time_var = ctk.StringVar(value=str(config.all_red_time))
        self.phase_green_time_vars = {
            name: ctk.StringVar(value=str(config.phase_green_times[name]))
            for name in ("ETWT", "NTST", "ELWL", "NLSL")
        }
        self.telegram_alerts_enabled = ctk.BooleanVar(value=config.telegram_alerts_enabled)
        self.camera_stop_alerts_enabled = ctk.BooleanVar(value=False)
        self.telegram_reminder_interval_var = ctk.StringVar(value=str(config.telegram_reminder_interval))
        self.stationary_alert_delay_var = ctk.StringVar(value=str(config.stationary_alert_delay))
        self.camera_location_var = ctk.StringVar(value=config.camera_location)
        self.telegram_status_var = ctk.StringVar(value="Alertes Telegram : configuration à vérifier")
        self._last_telegram_status = ""
        self.telegram_queue = queue.Queue(maxsize=16)
        self.telegram_alert_state = {}
        self.telegram_generation = 0
        self.last_stop_source_frame = None
        self.last_stop_annotated_frame = None
        self.last_stop_alerts = {}
        self.last_stop_capture_monotonic = 0.0
        self.telegram_worker_stop = threading.Event()
        self.congestion_status = ctk.StringVar(value="État des zones : normal")
        self.config_entries = []
        # Quatre angles bien visibles, sans rectangle plein autour du véhicule.
        self.corner_annotators = {
            d: sv.BoxCornerAnnotator(
                color=sv.Color.from_hex(COLORS[d]),
                thickness=4,
                corner_length=30,
            )
            for d in DIRECTIONS
        }
        self.unknown_corner_annotator = sv.BoxCornerAnnotator(
            # En mode « Sans zones », les cadres restent clairement visibles
            # et sont volontairement verts.
            color=sv.Color.from_hex(TRAFFIC_GREEN),
            thickness=4,
            corner_length=30,
        )
        self.class_annotation_colors = {
            "car": TRAFFIC_GREEN,
            "truck": "#3B82F6",
            "motorcycle": "#F59E0B",
            "motorbike": "#F59E0B",
            "bike": "#F59E0B",
            "person": "#EF4444",
            "bus": "#A855F7",
        }
        self.base_class_annotation_colors = dict(self.class_annotation_colors)
        annotator_classes = {
            "car": "car", "truck": "truck", "motorcycle": "motorcycle",
            "motorbike": "motorbike", "bike": "bike", "person": "person", "bus": "bus",
        }
        self.box_annotators = {
            mode: {
                name: (
                    annotator(
                        color=sv.Color.from_hex(self.class_annotation_colors[name]),
                        radius=8,
                        outline_thickness=2,
                    )
                    if mode == "Points"
                    else annotator(color=sv.Color.from_hex(self.class_annotation_colors[name]), thickness=4)
                )
                for name in annotator_classes
            }
            for mode, annotator in (
                ("Boîtes", sv.BoxAnnotator),
                ("Boîtes arrondies", sv.RoundBoxAnnotator),
                ("Ellipses", sv.EllipseAnnotator),
                ("Points", sv.DotAnnotator),
            )
        }
        green = sv.Color.from_hex(TRAFFIC_GREEN)
        self.no_zone_box_annotators = {
            "Boîtes": sv.BoxAnnotator(color=green, thickness=4),
            "Boîtes arrondies": sv.RoundBoxAnnotator(color=green, thickness=4),
            "Ellipses": sv.EllipseAnnotator(color=green, thickness=4),
            "Points": sv.DotAnnotator(color=green, radius=8, outline_thickness=2),
        }
        self.triangle_annotator = sv.TriangleAnnotator(
            color=green, base=22, height=22, outline_thickness=2
        )
        self.line_annotator = sv.LineZoneAnnotator(thickness=3, text_scale=0.7, text_thickness=3)
        self.triangle_class_annotators = {
            "person": sv.TriangleAnnotator(color=sv.Color.from_hex("#EF4444"), base=22, height=22, outline_thickness=2),
            "motorcycle": sv.TriangleAnnotator(color=sv.Color.from_hex("#F59E0B"), base=22, height=22, outline_thickness=2),
            "vehicle": sv.TriangleAnnotator(color=green, base=22, height=22, outline_thickness=2),
        }
        self.label_annotators = {
            name: sv.LabelAnnotator(
                color=sv.Color.from_hex(color),
                text_color=sv.Color.WHITE,
                text_scale=0.68,
                text_thickness=2,
                text_padding=5,
                text_position=sv.Position.CENTER,
            )
            for name, color in self.class_annotation_colors.items()
        }
        self.no_zone_label_annotator = sv.LabelAnnotator(
            color=green,
            text_color=sv.Color.WHITE,
            text_scale=0.68,
            text_thickness=2,
            text_padding=5,
            text_position=sv.Position.CENTER,
        )
        self.origin_annotators = {}
        for direction, hex_color in COLORS.items():
            color = sv.Color.from_hex(hex_color)
            self.origin_annotators[direction] = {
                "Triangles": sv.TriangleAnnotator(color=color, base=22, height=22, outline_thickness=2),
                "Points": sv.DotAnnotator(color=color, radius=8, outline_thickness=2),
                "Boîtes": sv.BoxAnnotator(color=color, thickness=4),
                "Boîtes arrondies": sv.RoundBoxAnnotator(color=color, thickness=4),
                "Ellipses": sv.EllipseAnnotator(color=color, thickness=4),
                "Actuelle": sv.BoxCornerAnnotator(color=color, thickness=4, corner_length=30),
            }
        self.traffic_icons = TrafficIconAnnotator()
        self.class_icons = TrafficIconAnnotator(size=max(1, round(32 * self.marker_size_percent / 100)))
        self.stop_panel_icons = TrafficIconAnnotator(size=20)
        self.person_blur_annotator = sv.BlurAnnotator()
        self.heat_map_annotator = sv.HeatMapAnnotator()
        self.trace_annotator = sv.TraceAnnotator(
            color=green,
            position=sv.Position.CENTER,
            trace_length=50,
            thickness=TRACE_THICKNESS,
            color_lookup=sv.ColorLookup.CLASS,
        )
        self.build_ui()
        self.telegram_worker_thread = threading.Thread(
            target=self.telegram_worker, name="tricolor-telegram-alerts", daemon=True
        )
        self.telegram_worker_thread.start()
        self.protocol("WM_DELETE_WINDOW", self.close)
        startup_video = os.environ.get("TRICOLOR_VIDEO")
        if startup_video:
            self.after(150, lambda: self.load_video(startup_video))

    def build_ui(self):
        font = "Segoe UI"
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Tricolor.TCombobox", font=(font, 11), foreground="#0f172a", fieldbackground="#f8fafc", background="#e2e8f0", padding=7)
        header = ctk.CTkFrame(self, height=76, corner_radius=0, fg_color=UI["header"])
        header.pack(fill="x")
        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.pack(side="left", padx=24, pady=13)
        ctk.CTkLabel(title_box, text="TRICOLOR AI", font=(font, 24, "bold"), text_color="#f8fafc").pack(anchor="w")
        ctk.CTkLabel(title_box, text="Analyse intelligente des flux routiers", font=(font, 12), text_color="#8fa4c4").pack(anchor="w")
        badges = ctk.CTkFrame(header, fg_color="transparent")
        badges.pack(side="right", padx=22)
        ctk.CTkLabel(badges, textvariable=self.backend_status, font=(font, 12, "bold"), fg_color=UI["surface"], corner_radius=8, padx=12, pady=6).pack(side="left", padx=4)
        ctk.CTkLabel(badges, textvariable=self.gpu_status, font=(font, 12, "bold"), fg_color=UI["teal"], text_color=UI["green_light"], corner_radius=8, padx=12, pady=6).pack(side="left", padx=4)
        ctk.CTkLabel(badges, textvariable=self.performance_status, font=(font, 12, "bold"), fg_color=UI["purple"], text_color="#bbf7d0", corner_radius=8, padx=12, pady=6).pack(side="left", padx=4)

        controls = ctk.CTkFrame(self, fg_color=UI["panel"], corner_radius=12)
        controls.pack(fill="x", padx=16, pady=(12, 8))
        for column in range(9):
            controls.grid_columnconfigure(column, weight=1 if column < 3 else 0)
        model_values = self.asset_names({".pt", ".onnx", ".engine"}) or [self.model_choice.get()]
        video_values = self.asset_names(VIDEO_EXTENSIONS)
        video_values.extend(discover_camera_sources())
        if os.environ.get("TRICOLOR_CAMERA_URL"):
            video_values.insert(0, "Caméra USB (direct)")
        video_values = video_values or [self.video_choice.get() or "Aucune vidéo"]
        zone_values = [NO_ZONES, *self.asset_names({".json"})]

        # Rangée 1 : les trois choix qui définissent une analyse.
        for column, label in enumerate(("Modèle d’inférence", "Vidéo / caméra", "Profil de zones")):
            ctk.CTkLabel(controls, text=label, font=(font, 12, "bold")).grid(
                row=0, column=column, padx=(16 if column == 0 else 8, 8), pady=(12, 3), sticky="w"
            )
        self.model_menu = ttk.Combobox(controls, textvariable=self.model_choice, values=model_values, state="readonly", style="Tricolor.TCombobox")
        self.model_menu.bind("<<ComboboxSelected>>", lambda _: self.select_model(self.model_choice.get()))
        self.model_menu.grid(row=1, column=0, padx=(16, 8), pady=(0, 10), sticky="ew")
        self.video_menu = ttk.Combobox(controls, textvariable=self.video_choice, values=video_values, state="readonly", style="Tricolor.TCombobox")
        self.video_menu.bind("<<ComboboxSelected>>", lambda _: self.select_video_source())
        self.video_menu.grid(row=1, column=1, padx=8, pady=(0, 10), sticky="ew")
        self.zone_menu = ttk.Combobox(controls, textvariable=self.zone_choice, values=zone_values, state="readonly", style="Tricolor.TCombobox")
        self.zone_menu.bind("<<ComboboxSelected>>", lambda _: self.load_selected_zones())
        self.zone_menu.grid(row=1, column=2, padx=8, pady=(0, 10), sticky="ew")

        # Rangée 2 : commandes principales, dans l’ordre d’utilisation.
        action_specs = [
            ("Charger la source", self.load_selected_video, UI["teal"]),
            ("Parcourir le PC", self.open_video, UI["muted"]),
            ("Démarrer", self.start, UI["green"]),
            ("Pause", self.pause, "#475569"),
            ("Réinitialiser", self.reset, UI["purple"]),
        ]
        for column, (label, command, color) in enumerate(action_specs):
            ctk.CTkButton(
                controls, text=label, command=command, height=36, font=(font, 12, "bold"),
                fg_color=color, hover_color=UI["green_hover"] if color != "#475569" else "#334155",
            ).grid(row=2, column=column, padx=(16 if column == 0 else 6, 6), pady=(0, 10), sticky="ew")
        ctk.CTkButton(
            controls, textvariable=self.record_button_text, command=self.toggle_recording,
            height=36, font=(font, 12, "bold"), fg_color="#dc2626", hover_color="#b91c1c",
        ).grid(row=2, column=5, columnspan=2, padx=6, pady=(0, 10), sticky="ew")

        # Rangée 3 : import persistant et réglages d’annotation regroupés.
        import_specs = [
            ("Importer un modèle", self.open_model),
            ("Importer une vidéo", self.open_video),
            ("Importer un profil", self.open_zone_profile),
        ]
        for column, (label, command) in enumerate(import_specs):
            ctk.CTkButton(
                controls, text=label, command=command, height=30, font=(font, 11),
                fg_color=UI["muted"], hover_color=UI["teal"],
            ).grid(row=3, column=column, padx=(16 if column == 0 else 8, 8), pady=(0, 10), sticky="ew")
        ctk.CTkLabel(controls, text="Style d’annotation", font=(font, 11, "bold")).grid(
            row=3, column=3, padx=8, pady=(0, 3), sticky="w"
        )
        self.annotation_menu = ttk.Combobox(
            controls, textvariable=self.annotation_style,
            values=["Aucun", "Actuelle", "Boîtes", "Boîtes arrondies", "Ellipses", "Points", "Triangles", "Icônes", "Carte de chaleur"],
            state="readonly", style="Tricolor.TCombobox",
        )
        self.annotation_menu.grid(row=4, column=3, padx=8, pady=(0, 10), sticky="ew")
        ctk.CTkButton(
            controls, text="Actualiser les caméras", command=lambda: self.refresh_media_choices(self.video_choice.get()),
            height=30, font=(font, 11), fg_color=UI["muted"], hover_color=UI["teal"],
        ).grid(row=3, column=5, columnspan=2, padx=6, pady=(0, 10), sticky="ew")
        ctk.CTkCheckBox(
            controls, text="Crop par clic", variable=self.crop_click_enabled,
            command=lambda: self.status.set("Cliquez sur un objet détecté pour afficher son crop." if self.crop_click_enabled.get() else "Crop par clic désactivé."),
            fg_color=UI["green"], hover_color=UI["green_hover"], font=(font, 11, "bold"),
        ).grid(row=4, column=4, padx=8, pady=(0, 10), sticky="w")
        ctk.CTkCheckBox(
            controls, text="Afficher les trajectoires", variable=self.show_traces,
            command=lambda: self.status.set("Trajectoires affichées." if self.show_traces.get() else "Trajectoires masquées."),
            fg_color=UI["green"], hover_color=UI["green_hover"], font=(font, 11, "bold"),
        ).grid(row=4, column=5, columnspan=2, padx=6, pady=(0, 10), sticky="w")
        self.annotation_color_button = ctk.CTkButton(
            controls,
            textvariable=self.annotation_color_text,
            command=self.toggle_annotation_color,
            width=170,
            height=32,
            font=(font, 11, "bold"),
            fg_color=TRAFFIC_GREEN,
            hover_color=UI["green_hover"],
            text_color="#06120a",
        )
        self.annotation_color_button.grid(row=4, column=7, padx=(6, 16), pady=(0, 10), sticky="e")

        detection_controls = ctk.CTkFrame(controls, fg_color=UI["surface"], corner_radius=8)
        detection_controls.grid(row=5, column=0, columnspan=9, padx=16, pady=(0, 12), sticky="ew")
        ctk.CTkLabel(detection_controls, text="Détection", font=(font, 11, "bold")).pack(side="left", padx=(10, 12))
        ctk.CTkLabel(detection_controls, text="Confiance", font=(font, 11)).pack(side="left", padx=(0, 6))
        confidence_input = ttk.Spinbox(detection_controls, from_=0.01, to=1.0, increment=0.05, textvariable=self.confidence_var, width=7)
        confidence_input.pack(side="left", padx=(0, 14), pady=7)
        for class_name, selected in self.class_selection.items():
            ctk.CTkCheckBox(detection_controls, text=class_name, variable=selected, width=84, font=(font, 11), fg_color=UI["green"]).pack(side="left", padx=5)

        main = ctk.CTkFrame(self, fg_color="transparent")
        main.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(0, weight=1)
        left = ctk.CTkFrame(main, fg_color=UI["panel"], corner_radius=12)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.canvas = Canvas(left, bg="#07111f", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=10, pady=(10, 6))
        self.canvas.bind("<Button-1>", self.handle_canvas_click)
        self.canvas.bind("<Button-3>", lambda _: self.finish())
        self.canvas.bind("<Configure>", lambda _: self.draw())

        edit = ctk.CTkFrame(left, fg_color=UI["surface"], corner_radius=10)
        edit.pack(fill="x", padx=10, pady=(0, 6))
        ctk.CTkLabel(edit, text="Dessin des zones", font=(font, 12, "bold")).pack(side="left", padx=(12, 8))
        ctk.CTkLabel(edit, text="Direction").pack(side="left", padx=(6, 3))
        ctk.CTkSegmentedButton(edit, variable=self.direction, values=list(DIRECTIONS), width=150, height=30).pack(side="left", padx=3, pady=8)
        ctk.CTkLabel(edit, text="Type").pack(side="left", padx=(10, 3))
        ctk.CTkSegmentedButton(edit, variable=self.role, values=["in", "out"], width=100, height=30).pack(side="left", padx=3)
        ctk.CTkCheckBox(edit, text="Zone nommée", variable=self.custom_zone_mode, fg_color=UI["green"], hover_color=UI["green_hover"], command=self.toggle_custom_zone_mode).pack(side="left", padx=(10, 3))
        ctk.CTkCheckBox(edit, text="Tracer une ligne", variable=self.drawing_line, command=self.toggle_line_drawing, fg_color=UI["green"]).pack(side="left", padx=3)
        ttk.Entry(edit, textvariable=self.custom_zone_name, width=14).pack(side="left", padx=3)
        ctk.CTkLabel(edit, text="Alerte immobile (s)").pack(side="left", padx=(5, 1))
        ttk.Spinbox(edit, from_=1, to=3600, increment=1, textvariable=self.stationary_threshold_var, width=5).pack(side="left", padx=2)
        ctk.CTkLabel(edit, text="classes").pack(side="left", padx=(4, 1))
        self.zone_class_buttons = {}
        for class_name in ("car", "truck", "motorcycle", "person", "bus"):
            selected = ctk.BooleanVar(value=class_name in {"car", "motorcycle"})
            self.zone_class_buttons[class_name] = selected
            ctk.CTkCheckBox(edit, text=class_name, variable=selected, width=75, fg_color=UI["green"]).pack(side="left", padx=1)
        actions = ctk.CTkFrame(left, fg_color="transparent")
        actions.pack(fill="x", padx=10, pady=(0, 6))
        ctk.CTkButton(actions, text="Terminer", command=self.finish, width=110, height=32, font=(font, 12, "bold"), fg_color=UI["green"], hover_color=UI["green_hover"]).pack(side="left", padx=4)
        ctk.CTkButton(actions, text="Annuler", command=self.undo, width=100, height=32, font=(font, 12), fg_color=UI["muted"], hover_color=UI["teal"]).pack(side="left", padx=4)
        for name, command in [("Effacer", self.clear), ("Sauvegarder", self.save), ("Charger zones", self.load)]:
            ctk.CTkButton(actions, text=name, command=command, width=100, height=32, font=(font, 11), fg_color=UI["muted"], hover_color=UI["teal"]).pack(side="left", padx=4)
        ctk.CTkLabel(left, textvariable=self.status, anchor="w", font=(font, 12), text_color="#b8c7df").pack(fill="x", padx=14, pady=(2, 8))

        sidebar = ctk.CTkScrollableFrame(main, width=355, fg_color=UI["panel"], corner_radius=12)
        sidebar.grid(row=0, column=1, sticky="ns")
        ctk.CTkLabel(sidebar, text="Tableau de bord", font=(font, 20, "bold")).pack(anchor="w", padx=10, pady=(12, 8))
        self.cards = {}
        for d in DIRECTIONS:
            card = ctk.CTkFrame(sidebar, fg_color=UI["surface"], corner_radius=10, border_width=1, border_color=COLORS[d])
            card.pack(fill="x", padx=8, pady=4)
            self.card_frames[d] = card
            title = ctk.CTkLabel(card, text=f"Voie {d}", font=(font, 14, "bold"), text_color=COLORS[d])
            title.pack(anchor="w", padx=12, pady=(7, 1))
            self.card_titles[d] = title
            self.cards[d] = ctk.CTkLabel(
                card,
                text="0 présents\nTemps maximal : 0.0 s\nSortis : 0",
                font=(font, 12),
                anchor="w",
                justify="left",
                wraplength=310,
            )
            self.cards[d].pack(anchor="w", padx=12, pady=(0, 8))
        ctk.CTkLabel(sidebar, text="Passages par ligne et par classe", font=(font, 14, "bold")).pack(anchor="w", padx=10, pady=(12, 4))
        self.line_dashboard = ctk.CTkFrame(sidebar, fg_color="transparent")
        self.line_dashboard.pack(fill="x")
        ctk.CTkLabel(sidebar, text="Nombre de voitures dans la zone", font=(font, 14, "bold")).pack(anchor="w", padx=10, pady=(14, 5))
        self.activity_chart = Canvas(sidebar, width=325, height=110, bg=UI["canvas"], highlightthickness=0)
        self.activity_chart.pack(padx=8)
        ctk.CTkLabel(sidebar, text="Temps maximal dans la zone", font=(font, 14, "bold")).pack(anchor="w", padx=10, pady=(14, 5))
        self.wait_chart = Canvas(sidebar, width=325, height=110, bg=UI["canvas"], highlightthickness=0)
        self.wait_chart.pack(padx=8)
        self.crossed_label = ctk.CTkLabel(sidebar, text="Véhicules ayant traversé le carrefour : 0", font=(font, 13, "bold"), text_color="#93c5fd")
        self.crossed_label.pack(anchor="w", padx=10, pady=(14, 2))
        self.traversal_label = ctk.CTkLabel(sidebar, text="Temps moyen de traversée : 0.0 s", font=(font, 13, "bold"), text_color="#bbf7d0")
        self.traversal_label.pack(anchor="w", padx=10, pady=(0, 5))
        self.traversal_chart = Canvas(sidebar, width=325, height=110, bg=UI["canvas"], highlightthickness=0)
        self.traversal_chart.pack(padx=8)
        self.congestion_label = ctk.CTkLabel(sidebar, textvariable=self.congestion_status, font=(font, 11, "bold"), text_color="#86efac")
        self.congestion_label.pack(anchor="w", padx=10, pady=(6, 0))

        ctk.CTkLabel(sidebar, text="Alertes d’immobilité · Telegram", font=(font, 14, "bold")).pack(anchor="w", padx=10, pady=(14, 5))
        telegram_panel = ctk.CTkFrame(sidebar, fg_color=UI["surface"], corner_radius=10)
        telegram_panel.pack(fill="x", padx=8)
        ctk.CTkCheckBox(
            telegram_panel,
            text="Rappels automatiques Telegram",
            variable=self.telegram_alerts_enabled,
            fg_color=UI["green"],
            hover_color=UI["green_hover"],
            command=self.save_control_config,
        ).pack(anchor="w", padx=10, pady=(8, 4))
        ctk.CTkButton(
            telegram_panel,
            text="Envoyer l’alerte maintenant",
            command=self.send_manual_stop_alert,
            height=30,
            font=(font, 11, "bold"),
            fg_color="#dc2626",
            hover_color="#b91c1c",
        ).pack(fill="x", padx=10, pady=(2, 7))
        alert_delay_row = ctk.CTkFrame(telegram_panel, fg_color="transparent")
        alert_delay_row.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(alert_delay_row, text="Délai d’immobilité par défaut (s)", font=(font, 11)).pack(side="left", anchor="w")
        ttk.Spinbox(alert_delay_row, from_=1, to=3600, increment=1, textvariable=self.stationary_alert_delay_var, width=6).pack(side="right")
        ctk.CTkLabel(
            telegram_panel,
            text="Un seuil réglé sur une zone précise reste prioritaire.",
            font=(font, 9),
            text_color="#94a3b8",
            wraplength=300,
            justify="left",
        ).pack(anchor="w", padx=10, pady=(0, 2))
        reminder_row = ctk.CTkFrame(telegram_panel, fg_color="transparent")
        reminder_row.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(reminder_row, text="Intervalle des rappels (s, min. 5)", font=(font, 11)).pack(side="left", anchor="w")
        ttk.Spinbox(reminder_row, from_=5, to=3600, increment=5, textvariable=self.telegram_reminder_interval_var, width=6).pack(side="right")
        ctk.CTkLabel(telegram_panel, text="Localisation de la caméra", font=(font, 11)).pack(anchor="w", padx=10, pady=(3, 1))
        ctk.CTkEntry(
            telegram_panel,
            textvariable=self.camera_location_var,
            placeholder_text="Ex. Boulevard du 30 Juin, sens centre-ville",
        ).pack(fill="x", padx=10, pady=(2, 5))
        ctk.CTkButton(
            telegram_panel,
            text="Enregistrer les réglages d’alerte",
            command=self.save_control_config,
            height=28,
            font=(font, 11),
            fg_color=UI["teal"],
            hover_color=UI["green_hover"],
        ).pack(fill="x", padx=10, pady=(2, 6))
        ctk.CTkLabel(
            telegram_panel,
            textvariable=self.telegram_status_var,
            font=(font, 10),
            text_color="#bbf7d0",
            wraplength=300,
            justify="left",
        ).pack(anchor="w", padx=10, pady=(0, 8))

        ctk.CTkLabel(sidebar, text="Configuration adaptative", font=(font, 14, "bold")).pack(anchor="w", padx=10, pady=(14, 5))
        config_panel = ctk.CTkFrame(sidebar, fg_color=UI["surface"], corner_radius=10)
        config_panel.pack(fill="x", padx=8)
        config_fields = [
            ("Véhicules max / zone", self.max_vehicles_var, "véh."),
            ("Attente maximale", self.max_wait_var, "s"),
            ("Vert minimum", self.min_green_var, "s"),
            ("Vert maximum", self.max_green_var, "s"),
            ("Temps jaune", self.yellow_time_var, "s"),
            ("Rouge intégral", self.all_red_time_var, "s"),
        ]
        for row, (label, variable, unit) in enumerate(config_fields):
            ctk.CTkLabel(config_panel, text=label, font=(font, 11)).grid(row=row, column=0, padx=(10, 6), pady=4, sticky="w")
            entry = ttk.Entry(config_panel, textvariable=variable, width=8, justify="center")
            entry.grid(row=row, column=1, padx=4, pady=4)
            self.config_entries.append(entry)
            ctk.CTkLabel(config_panel, text=unit, width=28, font=(font, 10), text_color="#94a3b8").grid(row=row, column=2, padx=(0, 8), pady=4)
        ctk.CTkButton(config_panel, text="Enregistrer la configuration", command=self.save_control_config, height=30, font=(font, 11, "bold"), fg_color=UI["teal"], hover_color=UI["green_hover"]).grid(row=len(config_fields), column=0, columnspan=3, padx=10, pady=(8, 10), sticky="ew")
        ctk.CTkLabel(sidebar, text="Performance", font=(font, 14, "bold")).pack(anchor="w", padx=10, pady=(14, 5))
        self.performance_chart = Canvas(sidebar, width=325, height=85, bg=UI["canvas"], highlightthickness=0)
        self.performance_chart.pack(padx=8)
        ctk.CTkLabel(sidebar, text="Matrice entrée -> sortie", font=(font, 14, "bold")).pack(anchor="w", padx=10, pady=(14, 5))
        table = ctk.CTkFrame(sidebar, fg_color=UI["surface"])
        table.pack(padx=8, pady=6)
        self.cells = {}
        for j, col in enumerate(("", *DIRECTIONS)):
            ctk.CTkLabel(table, text=col, width=54, font=(font, 11, "bold")).grid(row=0, column=j, padx=2, pady=4)
        for i, origin in enumerate(DIRECTIONS, 1):
            ctk.CTkLabel(table, text=origin, width=54, text_color=COLORS[origin], font=(font, 11, "bold")).grid(row=i, column=0)
            for j, dest in enumerate(DIRECTIONS, 1):
                cell = ctk.CTkLabel(table, text="0", width=54, fg_color=UI["surface_alt"], corner_radius=5, font=(font, 11))
                cell.grid(row=i, column=j, padx=2, pady=3)
                self.cells[(origin, dest)] = cell
        ctk.CTkLabel(sidebar, text="L'attente est estimée par l'immobilité des véhicules.\nCette application n'agit pas sur les feux.", font=(font, 10), text_color="#d6b773", justify="left").pack(anchor="w", padx=10, pady=10)

    def asset_names(self, extensions):
        if not self.data_dir.exists():
            return []
        return sorted(p.name for p in self.data_dir.iterdir() if p.is_file() and p.suffix.lower() in extensions)

    def read_control_config(self):
        try:
            if self.config_path.exists():
                return AdaptiveConfig.model_validate_json(self.config_path.read_text(encoding="utf-8"))
        except Exception:
            pass
        return AdaptiveConfig()

    def control_values(self):
        return AdaptiveConfig(
            max_vehicles=int(self.max_vehicles_var.get()),
            camera_vehicle_threshold=int(self.camera_vehicle_threshold_var.get()),
            max_wait=float(self.max_wait_var.get()),
            min_green=float(self.min_green_var.get()),
            max_green=float(self.max_green_var.get()),
            yellow_time=float(self.yellow_time_var.get()),
            all_red_time=float(self.all_red_time_var.get()),
            phase_green_times={name: float(var.get()) for name, var in self.phase_green_time_vars.items()},
            telegram_alerts_enabled=bool(self.telegram_alerts_enabled.get()),
            telegram_reminder_interval=int(self.telegram_reminder_interval_var.get()),
            stationary_alert_delay=float(self.stationary_alert_delay_var.get().replace(",", ".")),
            camera_stop_alerts_enabled=bool(self.camera_stop_alerts_enabled.get()),
            camera_location=self.camera_location_var.get().strip(),
            confidence_threshold=self.detection_confidence(),
            selected_classes=[name for name, variable in self.class_selection.items() if variable.get()],
            annotation_style=self.annotation_style.get(),
            label_size_percent=self.label_size_percent,
            marker_size_percent=self.marker_size_percent,
            marker_glow_enabled=self.marker_glow_enabled,
            marker_glow_percent=self.marker_glow_percent,
            line_count_size_percent=self.line_count_size_percent,
            line_count_label_style=self.line_count_label_style,
            line_count_thickness=self.line_count_thickness,
            count_line_stroke=self.count_line_stroke,
            annotation_red=bool(self.annotation_red.get()),
            annotation_palette=self.annotation_palette.get() if hasattr(self, "annotation_palette") else None,
            show_detection_labels=bool(self.show_detection_labels.get()),
            show_traces=bool(self.show_traces.get()),
            show_speed_labels=bool(self.show_speed_labels.get()),
            crop_click_enabled=bool(self.crop_click_enabled.get()),
            slowdown_heatmap_opacity_by_source=self.slowdown_heatmap_opacity_by_source,
            person_blur_by_source=self.person_blur_by_source,
        )

    def safe_control_values(self):
        try:
            return self.control_values()
        except (TypeError, ValueError):
            return self.read_control_config()

    def save_control_config(self):
        try:
            values = self.control_values()
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            self.config_path.write_text(values.model_dump_json(indent=2), encoding="utf-8")
            self.status.set(f"Configuration adaptative enregistrée : {self.config_path}")
            self.dashboard()
        except ValueError as exc:
            messagebox.showerror("Configuration", str(exc))

    def is_live_source(self) -> bool:
        source = str(self.source or "")
        return source.startswith(("http://", "https://", "rtsp://", "udp://", CAMERA_PREFIX))

    def stationary_threshold(self, zone_name: str) -> float:
        if zone_name in self.stationary_thresholds:
            return self.stationary_thresholds[zone_name]
        try:
            value = float(self.stationary_alert_delay_var.get().replace(",", "."))
            return value if math.isfinite(value) and 1.0 <= value <= 3600.0 else 6.0
        except (TypeError, ValueError):
            return 6.0

    def forbidden_threshold(self, zone_name: str) -> float:
        """Délai propre à la zone interdite, indépendant du suivi d’arrêt ZN."""
        if zone_name in self.forbidden_thresholds:
            return self.forbidden_thresholds[zone_name]
        try:
            value = float(self.forbidden_threshold_var.get().replace(",", "."))
            return value if math.isfinite(value) and 1.0 <= value <= 3600.0 else 6.0
        except (TypeError, ValueError):
            return 6.0

    def telegram_reminder_interval(self) -> int:
        try:
            value = int(self.telegram_reminder_interval_var.get())
            return value if 5 <= value <= 3600 else 20
        except (TypeError, ValueError):
            return 20

    def telegram_credentials(self) -> tuple[str, str]:
        """Lit les identifiants depuis le volume persistant, sans les afficher ni les journaliser."""
        camera_id = os.environ.get("TRICOLOR_ANALYSIS_CAMERA_ID") or getattr(self, "telegram_camera_id", "")
        directory = os.environ.get("TRICOLOR_CAMERA_TELEGRAM_DIR")
        camera_config = (Path(directory) / (hashlib.sha256(camera_id.encode()).hexdigest() + ".json")
                         if directory and camera_id else None)
        try:
            if camera_config is not None and camera_config.is_file():
                values = json.loads(camera_config.read_text(encoding="utf-8"))
                return values["bot_token"], values["chat_id"]
            if self.telegram_config_path.is_file():
                values = json.loads(self.telegram_config_path.read_text(encoding="utf-8"))
                token = str(values.get("bot_token", "")).strip()
                chat_id = str(values.get("chat_id", "")).strip()
                if token and chat_id:
                    return token, chat_id
        except (OSError, ValueError, TypeError, KeyError):
            LOGGER.warning("Configuration Telegram persistante illisible.")
            return "", ""
        return (
            os.environ.get("TELEGRAM_BOT_TOKEN", "").strip(),
            os.environ.get("TELEGRAM_CHAT_ID", "").strip(),
        )

    def set_telegram_status(self, text: str) -> None:
        if text == self._last_telegram_status:
            return
        self._last_telegram_status = text
        def update():
            try:
                if self.winfo_exists():
                    self.telegram_status_var.set(text)
            except Exception:
                pass
        try:
            self.after(0, update)
        except Exception:
            pass

    def active_object_alerts(self) -> list[dict]:
        return [alert for group in (
            self.stationary_alerts, self.forbidden_zone_alerts,
            self.line_wrong_way_alerts, self.zone_wait_alerts, self.slowdowns.alerts,
        ) for alert in group.values()]

    def due_telegram_alerts(self) -> list[dict]:
        """Retourne les incidents actifs arrivés à échéance de notification."""
        active_events = self.active_object_alerts()
        source, capacity_events = getattr(self, "latest_capacity_events", ("", []))
        if source == str(self.source or ""):
            labels = {
                "capacity-frame": "SEUIL DE CONGESTION ATTEINT",
                "capacity-zone": "ZONE NOMMÉE SATURÉE",
                "capacity-parking": "PARKING COMPLET",
            }
            for event in capacity_events:
                kind = event.get("kind")
                if kind in labels and event.get("image"):
                    active_events.append({
                        **event, "type": labels[kind], "track_id": -1, "seconds": 0,
                        "event_key": f"{kind}:{event['zone']}:{event['image']}",
                    })
        active_keys = {event.get("event_key", f"stop:{event['track_id']}") for event in active_events}
        for event_key in list(self.telegram_alert_state):
            if event_key not in active_keys:
                self.telegram_alert_state.pop(event_key, None)
        if not self.telegram_alerts_enabled.get():
            return []
        source = str(self.source or "")
        is_video_file = Path(source).suffix.lower() in VIDEO_EXTENSIONS
        if not self.is_live_source() and not is_video_file:
            return []
        if not self.camera_location_var.get().strip():
            self.set_telegram_status("Saisissez et enregistrez la localisation de la caméra.")
            return []
        token, chat_id = self.telegram_credentials()
        if not token or not chat_id:
            self.set_telegram_status("Identifiants Telegram absents du volume persistant.")
            return []
        now = time.monotonic()
        if now < getattr(self, "telegram_retry_after", 0):
            return []
        return [
            alert for alert in active_events
            if (
                not self.telegram_alert_state.get(alert.get("event_key", f"stop:{alert['track_id']}"), {}).get("pending", False)
                and now - self.telegram_alert_state.get(alert.get("event_key", f"stop:{alert['track_id']}"), {}).get("last_enqueued", float("-inf")) >= self.telegram_reminder_interval()
            )
        ]

    def enqueue_telegram_alerts(self, annotated_frame: np.ndarray, source_frame: np.ndarray, alerts: list[dict]) -> None:
        """Transfère des copies de frames au worker sans bloquer l'inférence/UI."""
        now = time.monotonic()
        token, chat_id = self.telegram_credentials()
        for alert in alerts:
            track_id = int(alert["track_id"])
            event_key = alert.get("event_key", f"stop:{track_id}")
            previous_state = self.telegram_alert_state.get(event_key)
            self.telegram_alert_state[event_key] = {"last_enqueued": now, "pending": True}
            payload = {
                "alert": dict(alert),
                "event_key": event_key,
                "generation": self.telegram_generation,
                "journal_session_id": (getattr(self, "journal_session", None) or {}).get("id"),
                "annotated_frame": annotated_frame.copy(),
                "source_frame": source_frame.copy(),
                "location": self.camera_location_var.get().strip(),
                "camera": Path(str(self.source or "Caméra")).name,
                "timestamp": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z"),
                "automatic": bool(self.telegram_alerts_enabled.get()),
                "reminder_interval": self.telegram_reminder_interval(),
                "token": token,
                "chat_id": chat_id,
            }
            try:
                self.telegram_queue.put_nowait(payload)
            except queue.Full:
                if previous_state is None:
                    self.telegram_alert_state.pop(event_key, None)
                else:
                    self.telegram_alert_state[event_key] = previous_state
                self.telegram_retry_after = time.monotonic() + 2
                self.set_telegram_status("File Telegram occupée : l’alerte sera réessayée.")
                LOGGER.warning("File Telegram pleine ; rappel reporté.")
                break
            if self.telegram_alerts_enabled.get():
                self.set_telegram_status(f"Alerte envoi · {alert['zone']} · rappel dans {self.telegram_reminder_interval()} s si non dégagé.")
            else:
                self.set_telegram_status(f"Alerte manuelle envoi · {alert['zone']}.")

    def send_manual_stop_alert(self) -> None:
        if not self.last_stop_alerts or self.last_stop_source_frame is None or self.last_stop_annotated_frame is None:
            self.set_telegram_status("Aucun arrêt confirmé à envoyer pour le moment.")
            return
        if not self.camera_location_var.get().strip():
            self.set_telegram_status("Saisissez la localisation de la caméra avant l’envoi.")
            return
        token, chat_id = self.telegram_credentials()
        if not token or not chat_id:
            self.set_telegram_status("Identifiants Telegram absents du volume persistant.")
            return
        alerts = [dict(alert) for alert in self.last_stop_alerts.values()
                  if alert.get("type", "VEHICULE IMMOBILE") == "VEHICULE IMMOBILE"]
        alerts = [
            alert for alert in alerts
            if not self.telegram_alert_state.get(alert.get("event_key", f"stop:{int(alert['track_id'])}"), {}).get("pending", False)
        ]
        if not alerts:
            self.set_telegram_status("L’alerte de cet arrêt est déjà en cours d’envoi.")
            return
        self.enqueue_telegram_alerts(
            self.last_stop_annotated_frame,
            self.last_stop_source_frame,
            alerts,
        )

    @staticmethod
    def encode_jpeg(frame: np.ndarray) -> bytes:
        ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
        if not ok:
            raise RuntimeError("Encodage JPEG impossible pour l’alerte Telegram.")
        return encoded.tobytes()

    def check_illegal_movement(self, track_id, line, category, box, now):
        track = self.movement_crossings.setdefault(track_id, {"lines": {}, "fired": set()})
        track["last_seen"] = now
        for start, end in sorted(self.illegal_movements):
            pair = (start, end)
            origin_frame = track["lines"].get(start)
            if end != line or origin_frame is None or origin_frame >= self.index or pair in track["fired"]:
                continue
            track["fired"].add(pair)
            route = f"{start} → {end}"
            key = f"illegal-movement:{start}:{end}:{track_id}"
            self.line_wrong_way_alerts[key] = {
                "event_key": key, "track_id": track_id, "class": category,
                "seconds": 0.0, "box": box.tolist(), "zone": route, "line": route,
                "from_line": start, "to_line": end, "type": "MOUVEMENT INTERDIT",
                "started": now, "last_seen": now,
                "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
                "location": self.camera_location_var.get().strip(),
            }
        track["lines"].setdefault(line, self.index)

    def make_stop_crop(self, frame: np.ndarray, alert: dict) -> np.ndarray:
        height, width = frame.shape[:2]
        x1, y1, x2, y2 = map(int, alert["box"])
        pad_x = max(24, int((x2 - x1) * 0.45))
        pad_y = max(24, int((y2 - y1) * 0.45))
        left, top = max(0, x1 - pad_x), max(0, y1 - pad_y)
        right, bottom = min(width, x2 + pad_x), min(height, y2 + pad_y)
        crop = frame[top:bottom, left:right].copy()
        if crop.size == 0:
            raise RuntimeError("Le crop du véhicule arrêté est vide.")
        local_box = (x1 - left, y1 - top, x2 - left, y2 - top)
        alert_type = alert.get("type", "VEHICULE IMMOBILE")
        icon = {
            "VEHICULE IMMOBILE": "stop", "SENS INVERSE": "wrong_way",
            "MOUVEMENT INTERDIT": "illegal-movement",
            "ZONE INTERDITE": "warning", "APPROCHE ZONE INTERDITE": "zone-approach",
            "ATTENTE MAXIMALE ATTEINTE": "wait",
        }.get(alert_type, "warning")
        boxes = sv.Detections(xyxy=np.asarray([local_box], dtype=float))
        crop = self.traffic_icons.annotate(crop, boxes, [icon], keep_visible=True)
        if alert_type == "ZONE INTERDITE":
            self.draw_stop_duration(crop, (local_box[0] + local_box[2]) // 2,
                                    local_box[1], float(alert["seconds"]))
        return crop

    def telegram_worker(self) -> None:
        """Envoie crop + frame complète hors du thread CustomTkinter."""
        while not self.telegram_worker_stop.is_set():
            try:
                payload = self.telegram_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                if (
                    payload["generation"] != self.telegram_generation
                    or payload["event_key"] not in self.telegram_alert_state
                ):
                    continue
                self.send_stop_telegram(payload)
                self.journal_telegram_attempt(payload, "sent")
                LOGGER.info(
                    "Alerte Telegram envoyée : type=%s, caméra=%s, zone=%s, durée=%.1f s",
                    payload["alert"].get("type", "VEHICULE IMMOBILE"), payload["camera"], payload["alert"]["zone"], float(payload["alert"]["seconds"]),
                )
                self.set_telegram_status(
                    f"Alerte {payload['alert'].get('type', 'STOP')} envoyée · {payload['alert']['zone']} · "
                    + (f"rappel dans {payload['reminder_interval']} s si non dégagé." if payload["automatic"] else "envoi manuel.")
                )
            except Exception as exc:
                response = getattr(exc, "response", None)
                status = response.status_code if response is not None else None
                self.journal_telegram_attempt(payload, "failed", f"HTTP {status}" if status else type(exc).__name__)
                LOGGER.warning("Échec Telegram (%s, HTTP %s).", type(exc).__name__, status)
                self.set_telegram_status(f"Échec alerte Telegram · {f'HTTP {status}' if status else type(exc).__name__}.")
            finally:
                state = self.telegram_alert_state.get(payload.get("event_key"))
                if state is not None and payload["generation"] == self.telegram_generation:
                    state["pending"] = False
                self.telegram_queue.task_done()

    def journal_telegram_attempt(self, payload, status, error=None):
        session_id = payload.get("journal_session_id")
        if not session_id:
            return
        try:
            path = self.journal_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(path, timeout=5)) as connection, connection:
                connection.execute("""CREATE TABLE IF NOT EXISTS telegram_attempts (
                    id INTEGER PRIMARY KEY, session_id TEXT NOT NULL, event_key TEXT NOT NULL,
                    attempted_at TEXT NOT NULL, status TEXT NOT NULL, error TEXT)""")
                connection.execute("CREATE INDEX IF NOT EXISTS telegram_attempts_session ON telegram_attempts(session_id, id)")
                connection.execute("""INSERT INTO telegram_attempts
                    (session_id,event_key,attempted_at,status,error) VALUES (?,?,?,?,?)""",
                    (session_id, payload["event_key"], datetime.now(timezone.utc).isoformat(), status, error))
        except (sqlite3.Error, OSError):
            LOGGER.exception("Résultat Telegram non enregistré dans SQLite")

    def telegram_language(self) -> str:
        path = Path(os.environ.get("TRICOLOR_INTERFACE_LANGUAGE_PATH", str(self.config_path.parent / "interface-language")))
        return read_interface_language(path)

    def send_stop_telegram(self, payload: dict) -> None:
        alert = payload["alert"]
        if alert.get("kind") in {"capacity-frame", "capacity-zone", "capacity-parking"}:
            self.send_capacity_telegram(payload)
            return
        crop = self.make_stop_crop(payload["source_frame"], alert)
        crop_bytes = self.encode_jpeg(crop)
        full_bytes = self.encode_jpeg(payload["annotated_frame"])
        caption = telegram_alert_caption(payload, self.telegram_language())
        media = [
            {"type": "photo", "media": "attach://stop_crop.jpg", "caption": caption},
            {"type": "photo", "media": "attach://full_frame.jpg"},
        ]
        response = requests.post(
            f"https://api.telegram.org/bot{payload['token']}/sendMediaGroup",
            data={"chat_id": payload["chat_id"], "media": json.dumps(media, ensure_ascii=False)},
            files={
                "stop_crop.jpg": ("stop_crop.jpg", crop_bytes, "image/jpeg"),
                "full_frame.jpg": ("full_frame.jpg", full_bytes, "image/jpeg"),
            },
            timeout=20,
        )
        response.raise_for_status()
        result = response.json()
        if not result.get("ok"):
            raise RuntimeError("L’API Telegram a refusé le groupe d’images.")

    def send_capacity_telegram(self, payload: dict) -> None:
        alert = payload["alert"]
        image_name = Path(alert["image"]).name
        directory = Path(os.environ.get("TRICOLOR_EXPORT_DIR", "/exports")) / "alertes"
        caption = telegram_alert_caption(payload, self.telegram_language())
        with (directory / image_name).open("rb") as photo:
            response = requests.post(
                f"https://api.telegram.org/bot{payload['token']}/sendPhoto",
                data={"chat_id": payload["chat_id"], "caption": caption},
                files={"photo": (image_name, photo, "image/jpeg")},
                timeout=20,
            )
        response.raise_for_status()
        if not response.json().get("ok"):
            raise RuntimeError("L’API Telegram a refusé la capture de saturation.")

    def backend_name(self):
        suffix = Path(self.weights.get()).suffix.lower().lstrip(".") or "pt"
        return f"Backend · {suffix.upper()}"

    def report_error(self, context: str, error) -> None:
        """Gestion uniforme : journalisation backend + message discret dans le statut."""
        LOGGER.exception("%s: %s", context, error)
        self.status.set(f"{context} indisponible — détail enregistré dans les logs.")

    def select_model(self, name):
        path = self.data_dir / name
        self.pause()
        self.weights.set(str(path))
        self.model = None
        self.backend_status.set(self.backend_name())
        self.status.set(f"Modèle sélectionné : {name}")

    def load_selected_video(self):
        if self.video_choice.get().startswith(CAMERA_PREFIX):
            camera_name = self.video_choice.get()
            if camera_name == "Caméra USB (direct)":
                camera_url = os.environ.get("TRICOLOR_CAMERA_URL")
                if not camera_url:
                    self.report_error("Caméra", "Adresse de caméra réseau non configurée.")
                    return
                self.load_video(camera_url, self.selected_zone_path())
                return
            self.load_video(camera_name, self.selected_zone_path())
            return
        path = self.data_dir / self.video_choice.get()
        if not path.exists():
            messagebox.showerror("Vidéo", "La vidéo sélectionnée est introuvable.")
            return
        self.load_video(str(path), self.selected_zone_path())

    def selected_zone_path(self):
        """Retourne le profil choisi, ou une chaîne vide pour Sans zones."""
        if self.zone_choice.get() == NO_ZONES:
            return ""
        path = self.zone_data_dir / self.zone_choice.get()
        if not path.exists():
            path = self.data_dir / self.zone_choice.get()
        return str(path) if path.exists() else None

    def zone_profile_names(self):
        names = set()
        for directory in (self.zone_data_dir, self.data_dir):
            if directory.exists():
                names.update(path.name for path in directory.glob("*.json") if path.is_file())
        return sorted(names, key=str.casefold)

    def select_video_source(self):
        """Charge immédiatement la vidéo choisie dans la liste des sources."""
        name = self.video_choice.get()
        if name.startswith(CAMERA_PREFIX):
            self.sync_zone_choice(name)
            self.load_selected_video()
            return
        path = self.data_dir / name
        if not path.exists() or path.suffix.lower() not in VIDEO_EXTENSIONS:
            self.status.set("Sélectionnez une source vidéo valide.")
            return
        self.sync_zone_choice(name)
        self.load_video(str(path), self.selected_zone_path())

    def sync_zone_choice(self, video_name):
        """Associe automatiquement le profil portant le nom de la vidéo."""
        if video_name.startswith(CAMERA_PREFIX):
            self.zone_choice.set("zones_camera_usb.json")
            self.status.set("Profil associé automatiquement : zones_camera_usb.json")
            return
        stem = Path(video_name).stem.lower()
        rotated_video2 = (
            Path(video_name).name.lower() == "video2.mp4"
            and os.environ.get("TRICOLOR_ROTATE", "").lower() == "clockwise"
        )
        expected = "zones_video2_horizontal.json" if rotated_video2 else f"zones_{stem}.json"
        available = self.zone_profile_names()
        match = next((name for name in available if name.lower() == expected), None)
        if match:
            self.zone_choice.set(match)
            self.status.set(f"Profil associé automatiquement : {match}")
        else:
            self.zone_choice.set(NO_ZONES)
            self.status.set("Aucun profil associé : la vidéo sera traitée sans zones.")

    def load_selected_zones(self):
        if self.zone_choice.get() == NO_ZONES:
            self.zones = {d: {"in": [], "out": []} for d in DIRECTIONS}
            self.zones_enabled = False
            self.draft = []
            self.reset()
            self.draw()
            self.status.set("Traitement sans zones activé.")
            return
        path = self.zone_data_dir / self.zone_choice.get()
        if not path.exists():
            path = self.data_dir / self.zone_choice.get()
        if not path.exists():
            messagebox.showerror("Zones", "Le profil de zones sélectionné est introuvable.")
            return
        if self.frame is not None:
            self.load_zones(path)

    def toggle_recording(self):
        if self.writer is not None:
            self.stop_recording()
            return
        if self.frame is None or self.cap is None:
            messagebox.showinfo("Enregistrement", "Chargez une vidéo avant de démarrer l'enregistrement.")
            return
        export_dir = Path(os.environ.get("TRICOLOR_EXPORT_DIR", "/data/outputs"))
        export_dir.mkdir(parents=True, exist_ok=True)
        stem = Path(self.source).stem if self.source else "video"
        timestamp = time.strftime("%Y%m%d_%H%M%S_%f")
        self.recording_path = export_dir / f"{stem}_traitee_{timestamp}.mp4"
        height, width = self.frame.shape[:2]
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        self.writer = cv2.VideoWriter(str(self.recording_path), fourcc, self.fps, (width, height))
        if not self.writer.isOpened():
            self.writer.release()
            self.writer = None
            messagebox.showerror("Enregistrement", "Impossible de créer le fichier vidéo.")
            return
        self.record_button_text.set("Arrêter l'enregistrement")
        self.status.set(f"Enregistrement en cours : {self.recording_path.name}")

    def journal_profile(self):
        profile = {
            "name": getattr(self, "_last_loaded_profile", None) or NO_ZONES,
            "size": list(self.frame.shape[1::-1]) if self.frame is not None else None,
            "zones": self.zones,
            "custom_zones": self.custom_zones,
            "lines": self.count_lines,
            "directions": self.count_line_directions,
            "line_classes": {name: sorted(classes) for name, classes in self.count_line_classes.items()},
            "zone_capacity": self.zone_vehicle_thresholds,
            "named_zones": sorted(self.named_zone_names),
            "forbidden_zones": sorted(self.forbidden_zone_names),
            "parking_zones": sorted(self.parking_zones),
            "forbidden_thresholds": self.forbidden_thresholds,
            "stationary_thresholds": self.stationary_thresholds,
            "forbidden_classes": {name: sorted(classes) for name, classes in self.forbidden_zone_classes.items()},
            "wrong_way_lines": sorted(self.wrong_way_lines),
            "illegal_movements": sorted(self.illegal_movements),
            "speed_calibration": self.speed_calibration,
        }
        raw = json.dumps(profile, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(raw.encode()).hexdigest(), raw

    def journal_event(self, kind, data):
        if not getattr(self, "journal_session", None):
            return
        if len(self.journal_rows) >= 2000:
            return
        if getattr(self, "journal_profile_frame", None) != self.index:
            self.journal_profile_frame = self.index
            self.journal_profile_data = self.journal_profile()
        version, geometry = self.journal_profile_data
        self.journal_profiles[version] = geometry
        elapsed = None if self.is_live_source() else max(0, self.index - 1) / max(1, self.fps)
        self.journal_rows.append((uuid.uuid4().hex, self.journal_session["id"], version, kind,
                                  self.index, elapsed, datetime.now(timezone.utc).isoformat(),
                                  json.dumps(data, ensure_ascii=False, default=str)))

    @staticmethod
    def journal_path():
        return Path(os.environ.get("TRICOLOR_JOURNAL_PATH", str(Path(os.environ.get("TRICOLOR_EXPORT_DIR", "/data/outputs")) / "traffic-journal.sqlite3")))

    def flush_journal(self, status=None):
        session = getattr(self, "journal_session", None)
        if session is None:
            return
        path = self.journal_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(path, timeout=.15)
            try:
                connection.execute("PRAGMA journal_mode=WAL")
                with connection:
                    connection.execute("""CREATE TABLE IF NOT EXISTS sessions (
                        id TEXT PRIMARY KEY, camera_id TEXT, location TEXT, source TEXT,
                        model TEXT, started_at TEXT, status TEXT, finished_at TEXT)""")
                    connection.execute("CREATE TABLE IF NOT EXISTS profiles (version TEXT PRIMARY KEY, geometry_json TEXT NOT NULL)")
                    connection.execute("""CREATE TABLE IF NOT EXISTS events (
                        id TEXT PRIMARY KEY, session_id TEXT NOT NULL, profile_version TEXT NOT NULL,
                        kind TEXT NOT NULL, frame INTEGER NOT NULL, video_seconds REAL,
                        processed_at_utc TEXT NOT NULL, payload_json TEXT NOT NULL,
                        review_status TEXT NOT NULL DEFAULT 'pending')""")
                    connection.execute("CREATE INDEX IF NOT EXISTS journal_session_time ON events(session_id, kind, frame)")
                    connection.execute("INSERT OR IGNORE INTO sessions VALUES (:id,:camera_id,:location,:source,:model,:started_at,'running',NULL)", session)
                    connection.execute("""CREATE TABLE IF NOT EXISTS session_countries (
                        session_id TEXT PRIMARY KEY REFERENCES sessions(id), country TEXT NOT NULL)""")
                    if session.get("country"):
                        connection.execute("INSERT OR IGNORE INTO session_countries VALUES (?,?)",
                                           (session["id"], session["country"]))
                    connection.executemany("INSERT OR IGNORE INTO profiles VALUES (?,?)", self.journal_profiles.items())
                    connection.executemany("""INSERT OR IGNORE INTO events
                        (id,session_id,profile_version,kind,frame,video_seconds,processed_at_utc,payload_json)
                        VALUES (?,?,?,?,?,?,?,?)""", self.journal_rows)
                    if status:
                        connection.execute("UPDATE sessions SET status=?,finished_at=? WHERE id=?",
                                           (status, datetime.now(timezone.utc).isoformat(), session["id"]))
            finally:
                connection.close()
            self.journal_rows.clear()
            self.journal_profiles.clear()
            if status:
                self.journal_session = None
        except (sqlite3.Error, OSError):
            LOGGER.exception("Journal SQLite indisponible")

    def journal_zone_visits(self, tracked, names, masks, visible, now):
        previous = self.journal_zone_entries
        active = {}
        if tracked.tracker_id is not None and tracked.class_id is not None:
            for zone, mask in masks.items():
                for index in np.flatnonzero(mask):
                    track = int(tracked.tracker_id[index])
                    if track < 0:
                        continue
                    key = (zone, track)
                    if key not in previous:
                        category = canonical_class_name(names[int(tracked.class_id[index])])
                        self.journal_event("zone_entry", {"zone": zone, "track_id": track, "class": category})
                        active[key] = (now, category)
                    else:
                        active[key] = previous[key]
        for (zone, track), (entered, category) in previous.items():
            if (zone, track) not in active:
                self.journal_event("zone_exit" if track in visible else "zone_track_lost",
                                   {"zone": zone, "track_id": track, "class": category, "seconds": round(now - entered, 3)})
        self.journal_zone_entries = active

    def write_processing_report(self):
        """Écrit un rapport lisible et exploitable à la fin d'une vidéo."""
        export_dir = Path(os.environ.get("TRICOLOR_EXPORT_DIR", "/data/outputs"))
        report_dir = export_dir / "rapports"
        report_dir.mkdir(parents=True, exist_ok=True)
        completed_at = datetime.now().astimezone().isoformat(timespec="seconds")
        line_metrics = {}
        for name, counter in self.line_counters.items():
            line_metrics[name] = {
                "in_total": int(counter.in_count),
                "in_by_class": self.class_counts(counter.in_count_per_class),
                "out_total": int(counter.out_count),
                "out_by_class": self.class_counts(counter.out_count_per_class),
                "normal_direction": self.count_line_directions.get(name, "in"),
                "wrong_way_alert_enabled": name in self.wrong_way_lines,
            }
        report = {
            "schema_version": 1,
            "source": Path(str(self.source or "source_inconnue")).name,
            "zone_profile": getattr(self, "_last_loaded_profile", None) or NO_ZONES,
            "camera_location": self.camera_location_var.get().strip(),
            "started_at": self.report_started_at,
            "completed_at": completed_at,
            "duration_seconds": round(self.index / max(self.fps, 1.0), 2),
            "processed_frames": int(self.index),
            "camera_metrics": {"peak_objects_in_frame": int(self.report_object_peak),
                               "vehicle_threshold": int(self.camera_vehicle_threshold_var.get()),
                               "whole_frame_stop_alerts_enabled": bool(self.camera_stop_alerts_enabled.get()),
                               "whole_frame_stop_delay_seconds": float(self.stationary_alert_delay_var.get().replace(",", "."))},
            "class_detection_frames": dict(sorted(self.report_class_frames.items())),
            "class_detection_minutes": self.report_class_minutes,
            "lines": line_metrics,
            "line_passages": self.report_line_passages,
            "zones": [
                {"name": name, "max_objects_in_frame": int(self.report_zone_max.get(name, 0)),
                 "max_dwell_seconds": round(float(metrics.max_dwell_seconds), 2),
                 "capacity_threshold": int(self.zone_vehicle_thresholds.get(name, 20)),
                 "named": name in self.named_zone_names, "forbidden": name in self.forbidden_zone_names}
                for name, metrics in self.custom_zone_metrics.items()
            ],
            "parking": {name: self.parking_snapshot(name) for name in sorted(self.parking_zones)},
            "slowdowns": {name: lane.report() for name, lane in self.slowdowns.lanes.items()},
            "events": self.report_event_history,
            "summary": {"total_crossings": int(self.total_crossed_vehicles),
                        "average_traversal_seconds": round(float(self.average_traversal_seconds), 2),
                        "mean_inference_fps": round(self.report_fps_sum / self.report_fps_samples, 2) if self.report_fps_samples else 0.0,
                        "peak_inference_fps": round(self.report_fps_max, 2),
                        "average_speed_kmh": round(self.report_speed_sum / self.report_speed_samples, 2) if self.report_speed_samples else None,
                        "maximum_speed_kmh": round(self.report_speed_max, 2) if self.report_speed_samples else None,
                        "stop_events": sum(event.get("type") == "VEHICULE IMMOBILE" for event in self.report_event_history),
                        "forbidden_zone_events": sum("ZONE INTERDITE" in str(event.get("type", "")) for event in self.report_event_history),
                        "wrong_way_events": sum(event.get("type") == "SENS INVERSE" for event in self.report_event_history)},
        }
        report = ProcessingReport.model_validate(report).model_dump(mode="json")
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        stem = Path(str(self.source or "video")).stem[:80]
        destination = report_dir / f"{stem}_rapport_{stamp}.json"
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            ReportRepository(self.journal_path()).save(
                destination, json.dumps(report, ensure_ascii=False),
                (getattr(self, "journal_session", None) or {}).get("id"),
            )
        except (sqlite3.Error, OSError):
            LOGGER.exception("Impossible d’enregistrer le rapport dans SQLite.")
        self.journal_event("report", {"file": str(destination), "lines": line_metrics, "zones": report["zones"]})
        self.flush_journal("completed")
        lines = [f"# Rapport de traitement — {report['source']}", "", f"- Profil : {report['zone_profile']}",
                 f"- Caméra / lieu : {report['camera_location'] or 'Non renseigné'}", f"- Début : {report['started_at'] or 'Non renseigné'}",
                 f"- Fin : {completed_at}", f"- Durée analysée : {report['duration_seconds']:.2f} s", f"- Images traitées : {report['processed_frames']}", "",
                 "## Résumé", f"- Traversées : {report['summary']['total_crossings']}",
                 f"- Temps moyen de traversée : {report['summary']['average_traversal_seconds']:.2f} s",
                 f"- Inférence : moyenne {report['summary']['mean_inference_fps']:.2f} FPS, maximum {report['summary']['peak_inference_fps']:.2f} FPS",
                 f"- Vitesse estimée : {report['summary']['average_speed_kmh'] if report['summary']['average_speed_kmh'] is not None else 'non calibrée'} km/h en moyenne",
                 f"- Arrêts confirmés : {report['summary']['stop_events']}",
                 f"- Présences en zone interdite : {report['summary']['forbidden_zone_events']}",
                 f"- Sens inverses : {report['summary']['wrong_way_events']}", "", "## Détections par classe (somme des images)"]
        lines.extend(f"- {name} : {count}" for name, count in report["class_detection_frames"].items())
        lines.extend(["", "## Comptage des lignes"])
        if line_metrics:
            for name, values in line_metrics.items():
                lines.append(f"- **{name}** — IN {values['in_total']} ({values['in_by_class'] or 'aucun'}) ; OUT {values['out_total']} ({values['out_by_class'] or 'aucun'}) ; sens normal {values['normal_direction'].upper()}.")
        else:
            lines.append("Aucune ligne configurée.")
        lines.extend(["", "## Zones"])
        if report["zones"]:
            for zone in report["zones"]:
                functions = [label for label, enabled in (("ZN", zone["named"]), ("ZT", zone["forbidden"])) if enabled]
                lines.append(f"- **{zone['name']}** — maximum {zone['max_objects_in_frame']} objet(s) dans une image ; attente max {zone['max_dwell_seconds']:.1f} s ; fonctions : {', '.join(functions) or 'aucune'}")
        else:
            lines.append("Aucune zone personnalisée configurée.")
        lines.extend(["", "## Événements confirmés"])
        if report["events"]:
            lines.extend(f"- {event.get('timestamp', 'heure inconnue')} · {event.get('type', 'événement')} · {event.get('class', 'classe inconnue')} · {event.get('zone') or event.get('line') or ''} · {float(event.get('seconds', 0)):.1f} s · suivi #{event.get('track_id', '—')}" for event in report["events"])
        else:
            lines.append("Aucun événement confirmé.")
        destination.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.last_processing_report = str(destination)
        self.status.set(f"Rapport de traitement enregistré : {destination.name}")
        self.report_finished = True
        return destination

    def stop_recording(self):
        if self.writer is None:
            return
        self.writer.release()
        self.writer = None
        self.record_button_text.set("Enregistrer vidéo")
        if self.recording_path:
            self.status.set(f"Vidéo enregistrée : {self.recording_path}")

    def open_video(self):
        # Les téléchargements du PC sont montés en lecture seule dans le conteneur.
        # L’import les copie ensuite vers /data, le volume persistant de l’application.
        downloads_dir = Path("/host/Downloads")
        browse_dir = downloads_dir if downloads_dir.is_dir() else Path("/host")
        filename = filedialog.askopenfilename(
            initialdir=str(browse_dir),
            title="Sélectionner une vidéo du PC",
            filetypes=[
                ("Vidéos", "*.mp4 *.avi *.mov *.mkv *.webm *.m4v *.ts"),
                ("Tous les fichiers", "*.*"),
            ],
        )
        if not filename:
            return
        if Path(filename).suffix.lower() not in VIDEO_EXTENSIONS:
            messagebox.showwarning("Source vidéo", "Sélectionnez un fichier vidéo, pas une image.")
            return
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            destination = self.data_dir / Path(filename).name
            if Path(filename).resolve() != destination.resolve():
                shutil.copy2(filename, destination)
            self.refresh_media_choices(destination.name)
            self.sync_zone_choice(destination.name)
            self.load_video(str(destination), "" if self.zone_choice.get() == NO_ZONES else None)
        except OSError as exc:
            messagebox.showerror("Import du média", f"Impossible d'importer le fichier :\n{exc}")

    def import_to_data(self, filename):
        """Copie un fichier du PC vers le volume Docker persistant."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        destination = self.data_dir / Path(filename).name
        if Path(filename).resolve() != destination.resolve():
            shutil.copy2(filename, destination)
        return destination

    def open_model(self):
        filename = filedialog.askopenfilename(
            initialdir="/host",
            title="Importer un modèle depuis le PC",
            filetypes=[("Modèles YOLO", "*.pt *.onnx *.engine"), ("Tous les fichiers", "*.*")],
        )
        if not filename:
            return
        try:
            destination = self.import_to_data(filename)
            values = self.asset_names({".pt", ".onnx", ".engine"})
            self.model_menu.configure(values=values)
            self.model_choice.set(destination.name)
            self.select_model(destination.name)
            self.status.set(f"Modèle importé dans le volume persistant : {destination.name}")
        except OSError as exc:
            messagebox.showerror("Import du modèle", str(exc))

    def open_zone_profile(self):
        filename = filedialog.askopenfilename(
            initialdir="/host",
            title="Importer un profil de zones depuis le PC",
            filetypes=[("Profils de zones JSON", "*.json"), ("Tous les fichiers", "*.*")],
        )
        if not filename:
            return
        try:
            destination = self.zone_data_dir / Path(filename).name
            shutil.copy2(filename, destination)
            values = self.zone_profile_names() if hasattr(self, "zone_profile_names") else sorted(p.name for p in self.zone_data_dir.glob("*.json"))
            self.zone_menu.configure(values=values)
            self.zone_choice.set(destination.name)
            self.load_zones(destination)
            self.status.set(f"Profil de zones importé : {destination.name}")
        except OSError as exc:
            messagebox.showerror("Import des zones", str(exc))

    def refresh_media_choices(self, selected=None):
        values = self.asset_names(VIDEO_EXTENSIONS)
        values.extend(discover_camera_sources())
        if os.environ.get("TRICOLOR_CAMERA_URL"):
            values.insert(0, "Caméra USB (direct)")
        self.video_menu.configure(values=values)
        if selected:
            self.video_choice.set(selected)

    def load_video(self, filename, zones_path=None):
        self.pause()
        self.telegram_camera_id = ""
        if self.cap: self.cap.release()
        source_text = str(filename)
        source_kind = "camera" if source_text.startswith(CAMERA_PREFIX) else "url" if source_text.startswith(("http://", "https://", "rtsp://", "udp://")) else "file"
        try:
            SourceSpec(kind=source_kind, value=source_text)
        except Exception as exc:
            self.report_error("Source", exc)
            return
        capture, decoder_name = open_video_capture(filename)
        ok, frame = capture.read()
        if not ok:
            capture.release()
            self.report_error("Lecture média", f"Impossible d'ouvrir {filename}")
            return
        self.cap, self.source, self.frame = capture, filename, frame
        fps = capture.get(cv2.CAP_PROP_FPS)
        self.fps = fps if math.isfinite(fps) and fps >= 1 else 25.0
        self.status.set(f"Média chargé avec {decoder_name} : {Path(filename).name}")
        self.index = 0
        self.reset()
        self.draw()
        no_zones = zones_path == ""
        if no_zones:
            # A new source with "Sans zones" must not inherit another camera's
            # named zones, count lines, alert settings, or their cached counters.
            if hasattr(self, "_clear_all_zones"):
                self._clear_all_zones()
            else:
                self.zones = {d: {"in": [], "out": []} for d in DIRECTIONS}
                self.zones_enabled = False
                self.zone_choice.set(NO_ZONES)
            self.startup_zones_loaded = True
            self.reset()
        startup_zones = None if no_zones else (zones_path or os.environ.get("TRICOLOR_ZONES"))
        if startup_zones and (zones_path or not self.startup_zones_loaded):
            self.load_zones(startup_zones)
            self.zone_choice.set(Path(startup_zones).name)
            self.startup_zones_loaded = True
        if os.environ.get("TRICOLOR_AUTOSTART") == "1":
            self.after(250, self.start)

    def transform(self):
        if self.frame is None: return 1, 0, 0
        h, w = self.frame.shape[:2]
        cw, ch = max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())
        scale = min(cw/w, ch/h)
        return scale, (cw - w*scale)/2, (ch - h*scale)/2

    def click(self, event):
        if self.frame is None: return
        self.pause()
        scale, ox, oy = self.transform()
        x, y = (event.x-ox)/scale, (event.y-oy)/scale
        h, w = self.frame.shape[:2]
        if 0 <= x < w and 0 <= y < h:
            if self.speed_calibration_mode:
                self.speed_calibration_points.append([round(x, 2), round(y, 2)])
                if len(self.speed_calibration_points) == 4:
                    self._finish_speed_calibration()
                else:
                    self.status.set(f"Calibration vitesse : point {len(self.speed_calibration_points)}/4. Cliquez les coins de la surface mesurée dans l’ordre horaire.")
                    self.draw()
                return
            if self.drawing_line.get():
                self.draft.append([round(x, 2), round(y, 2)])
                if len(self.draft) == 2:
                    old_line_name = getattr(self, "_selected_line_original", None)
                    requested_name = self.custom_zone_name.get().strip()
                    name = (requested_name or old_line_name) if old_line_name else (
                        self.next_line_name() if getattr(self, "modern_line_labels", False)
                        else self.next_drawing_name("Ligne", self.count_lines)
                    )
                    if not name:
                        name = self.next_drawing_name("Ligne", self.count_lines)
                    if old_line_name and requested_name != old_line_name and requested_name in self.count_lines:
                        self.draft = []
                        self.status.set(f"Le nom « {requested_name} » existe déjà. Choisissez un nom libre.")
                        self.draw()
                        return
                    if old_line_name and old_line_name != name:
                        self.count_lines.pop(old_line_name, None)
                        self.line_counters.pop(old_line_name, None)
                        self.count_line_directions.pop(old_line_name, None)
                        self.wrong_way_lines.discard(old_line_name)
                        old_card = self.line_cards.pop(old_line_name, None)
                        if old_card:
                            old_card[0].destroy()
                    wrong_way_enabled = self.line_wrong_way_enabled.get()
                    self.count_lines[name] = tuple(tuple(point) for point in self.draft)
                    self.count_line_directions[name] = self.role.get()
                    if wrong_way_enabled:
                        self.wrong_way_lines.add(name)
                    else:
                        self.wrong_way_lines.discard(name)
                    self.line_counters[name] = sv.LineZone(
                        start=sv.Point(x=int(self.count_lines[name][0][0]), y=int(self.count_lines[name][0][1])),
                        end=sv.Point(x=int(self.count_lines[name][1][0]), y=int(self.count_lines[name][1][1])),
                    )
                    self.status.set(
                        f"Ligne {name} créée · comptage IN/OUT actif · "
                        + (f"alerte sens inverse activée (sens normal {self.role.get().upper()})." if wrong_way_enabled
                           else "alerte sens inverse désactivée.")
                    )
                    self.line_wrong_way_enabled.set(False)
                    self.custom_zone_name.set(
                        self.next_line_name() if getattr(self, "modern_line_labels", False)
                        else self.next_drawing_name("Ligne", self.count_lines)
                    )
                    self._selected_line_original = None
                    self._selected_zone_original = None
                    if getattr(self, "modern_line_labels", False):
                        self._selected_trace_active = False
                    self.draft = []
                    if hasattr(self, "_refresh_zone_selector"):
                        self._refresh_zone_selector()
                    self.draw()
                    return
                self.draw()
                return
            self.draft.append([round(x, 2), round(y, 2)])
            self.draw()

    def _finish_speed_calibration(self):
        try:
            width_m = float(self.speed_width_var.get())
            length_m = float(self.speed_length_var.get())
            if not math.isfinite(width_m) or not math.isfinite(length_m) or width_m <= 0 or length_m <= 0:
                raise ValueError
            source = np.asarray(self.speed_calibration_points, dtype=np.float32)
            target = np.asarray([[0, 0], [width_m, 0], [width_m, length_m], [0, length_m]], dtype=np.float32)
            transform = cv2.getPerspectiveTransform(source, target)
            if not np.isfinite(transform).all():
                raise ValueError
            self.speed_calibration = {
                "source_points": self.speed_calibration_points[:],
                "width_m": width_m,
                "length_m": length_m,
            }
            self.speed_transform = transform
            self.speed_calibration_mode = False
            self.speed_calibration_points = []
            self.status.set(f"Vitesse calibrée sur {width_m:g} × {length_m:g} m. Les vitesses s’afficheront en km/h lorsque l’option est activée.")
        except (TypeError, ValueError, cv2.error):
            self.speed_calibration_points = []
            self.speed_calibration_mode = False
            self.status.set("Calibration invalide : saisissez des dimensions en mètres et recommencez les quatre points.")
        self.draw()

    def start_speed_calibration(self):
        self.speed_calibration_points = []
        self.speed_calibration_mode = True
        self.status.set("Cliquez les 4 coins d’une surface plane mesurée sur la chaussée, dans l’ordre horaire (haut gauche, haut droit, bas droit, bas gauche).")
        self.draw()

    def toggle_line_drawing(self):
        self.draft = []
        if self.drawing_line.get():
            if self.custom_zone_mode.get():
                self.custom_zone_mode.set(False)
            if self.forbidden_zone_mode.get():
                self.forbidden_zone_mode.set(False)
            if hasattr(self, "zone_class_title"):
                self.zone_class_title.set("Classes ZN · suivies")
            if hasattr(self, "named_zone_enabled"):
                self.named_zone_enabled.set(False)
            self.custom_zone_name.set(
                self.next_line_name() if getattr(self, "modern_line_labels", False)
                else self.next_drawing_name("Ligne", self.count_lines)
            )
        self.status.set(
            f"Tracez la ligne · passages {self.role.get().upper()} = sens normal · sens opposé = alerte Telegram."
            if self.drawing_line.get() else "Dessin de ligne terminé."
        )
        self.draw()

    @staticmethod
    def next_drawing_name(prefix, items):
        """Retourne le prochain nom numéroté libre, sans écraser un tracé existant."""
        used = {str(name).strip().casefold() for name in items}
        index = 1
        while f"{prefix} {index}".casefold() in used:
            index += 1
        return f"{prefix} {index}"

    def handle_canvas_click(self, event):
        """Sélectionne un objet suivi, sinon conserve le dessin des zones."""
        if self.speed_calibration_mode:
            self.click(event)
            return
        if not self.crop_click_enabled.get() or self.tracked_for_click is None:
            self.click(event)
            return
        if self.frame is None:
            return
        scale, ox, oy = self.transform()
        x, y = (event.x - ox) / scale, (event.y - oy) / scale
        detections = self.tracked_for_click
        if detections.tracker_id is None:
            self.status.set("Aucun objet suivi à sélectionner.")
            return
        self.selected_track_id = None
        for index, box in enumerate(detections.xyxy):
            x1, y1, x2, y2 = map(float, box)
            if x1 <= x <= x2 and y1 <= y <= y2:
                track_id = int(detections.tracker_id[index])
                if track_id >= 0:
                    self.selected_track_id = track_id
                    self.status.set(f"Objet #{track_id} sélectionné : crop actif.")
                    self.draw()
                    return
        self.status.set("Cliquez directement sur un objet détecté.")

    def toggle_custom_zone_mode(self):
        if self.custom_zone_mode.get():
            if self.drawing_line.get():
                self.drawing_line.set(False)
            name = (
                self.next_forbidden_zone_name()
                if getattr(self, "modern_line_labels", False) and self.forbidden_zone_mode.get()
                and not self.named_zone_enabled.get()
                else self.next_zone_name() if hasattr(self, "next_zone_name")
                else self.next_drawing_name("Zone", self.custom_zones)
            )
            self.custom_zone_name.set(name)
            self.status.set("Dessinez un polygone, choisissez ses fonctions (nommée, interdite, ou les deux), puis cliquez Terminer.")
        else:
            self.status.set("Mode intersection : sélectionnez N, S, E ou O et in/out.")

    @staticmethod
    def crop_alert_style(alert_type):
        return {
            "VEHICULE IMMOBILE": ("Vehicule immobilise", "stop"),
            "ZONE INTERDITE": ("Zone interdite", "warning"),
            "APPROCHE ZONE INTERDITE": ("Approche zone interdite", "zone-approach"),
            "SENS INVERSE": ("Sens inverse", "wrong_way"),
            "MOUVEMENT INTERDIT": ("Mouvement interdit", "illegal-movement"),
            "ATTENTE MAXIMALE ATTEINTE": ("Attente maximale atteinte", "wait"),
            "RALENTISSEMENT PERSISTANT": ("Ralentissement persistant", "capacity-frame"),
        }.get(alert_type, (alert_type.capitalize(), "warning"))

    PLATE_ALERT_TYPES = {"VEHICULE IMMOBILE", "ZONE INTERDITE", "SENS INVERSE", "ATTENTE MAXIMALE ATTEINTE"}

    def submit_plate_crops(self, source, detections, model_names):
        for alert in self.active_object_alerts():
            if alert.get("type") not in self.PLATE_ALERT_TYPES:
                continue
            track, box = alert.get("track_id"), alert.get("box")
            if track is not None and box is not None and canonical_class_name(alert.get("class")) in VEHICLES:
                self.plate_ocr.submit(int(track), source, box)

        track = self.selected_track_id
        if track is None or not self.crop_click_enabled.get() or detections.tracker_id is None:
            return
        indices = np.flatnonzero(detections.tracker_id == track)
        if not len(indices):
            return
        index = int(indices[0])
        names = detections.data.get("class_name")
        if names is not None:
            class_name = names[index]
        elif detections.class_id is not None:
            class_name = model_names[int(detections.class_id[index])]
        else:
            return
        if canonical_class_name(class_name) in VEHICLES:
            self.plate_ocr.submit(int(track), source, detections.xyxy[index])


    def add_object_crops(self, image, source, detections, class_names, alerts):
        track_id = self.selected_track_id
        entries = [
            (alert["track_id"], alert.get("class") or "objet", alert["box"], alert.get("type"))
            for alert in alerts if alert.get("box") is not None and alert.get("track_id") is not None
        ]
        if track_id is not None and self.crop_click_enabled.get() and detections.tracker_id is not None:
            indices = np.flatnonzero(detections.tracker_id == track_id)
            if not len(indices):
                self.selected_track_id = None
            elif all(entry[0] != track_id for entry in entries):
                index = int(indices[0])
                entries.append((track_id, canonical_class_name(class_names[index]) or "objet",
                                detections.xyxy[index], None))

        h, w = image.shape[:2]
        if not entries or w < 300 or h < 180:
            return image
        margin = max(8, round(min(h, w) * .018))
        panel_w = min(w - 2 * margin, max(280, round(w * .61)))
        panel_h = min(h - 2 * margin, max(160, round(h * .41)))
        visible = min(len(entries), max(1, min(2, (h - margin) // (panel_h + margin))))
        start = int(time.monotonic() // 3) * visible if len(entries) > visible else 0
        for index in range(visible):
            tid, class_name, box, alert_type = entries[(start + index) % len(entries)]
            x1, y1, x2, y2 = map(int, box)
            pad = max(8, round(max(x2 - x1, y2 - y1) * .12))
            crop = source[max(0, y1 - pad):min(h, y2 + pad), max(0, x1 - pad):min(w, x2 + pad)]
            if crop.size:
                ox = w - panel_w - margin
                oy = h - (index + 1) * (panel_h + margin)
                panel = image[oy:oy + panel_h, ox:ox + panel_w]
                self.draw_object_crop_panel(panel, crop, tid, class_name, alert_type)
        return image

    def draw_object_crop_panel(self, panel, crop, track_id, class_name, alert_type):
        panel_h, panel_w = panel.shape[:2]
        cut = max(8, round(panel_h * .09))
        inset = cut + 4
        right, bottom = panel_w - 1, panel_h - 1
        outline = np.array([
            (0, cut), (cut, 0), (right * 43 // 100, 0),
            (right * 47 // 100, cut), (right * 66 // 100, cut),
            (right * 70 // 100, 0), (right - cut, 0), (right, cut),
            (right, bottom - cut), (right - cut, bottom),
            (right * 27 // 100, bottom), (right * 24 // 100, bottom - cut),
            (cut, bottom - cut), (0, bottom - 2 * cut),
        ], dtype=np.int32)
        mask = np.zeros(panel.shape[:2], dtype=np.uint8)
        cv2.fillPoly(mask, [outline], 255)
        red = np.full_like(panel, (12, 13, 120))
        cv2.addWeighted(panel, .15, red, .85, 0, dst=red)
        cv2.copyTo(red, mask, panel)
        border = (238, 241, 255)
        cv2.polylines(panel, [outline], True, border, max(1, cut // 8), cv2.LINE_AA)

        photo_w, photo_h = round(panel_w * .48) - inset, panel_h - 2 * inset - cut // 2
        photo = panel[inset:inset + photo_h, inset:inset + photo_w]
        photo[:] = (19, 19, 32)
        ch, cw = crop.shape[:2]
        scale = min(photo_w / cw, photo_h / ch)
        zoom = cv2.resize(crop, (max(1, round(cw * scale)), max(1, round(ch * scale))),
                          interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)
        zx, zy = (photo_w - zoom.shape[1]) // 2, (photo_h - zoom.shape[0]) // 2
        photo[zy:zy + zoom.shape[0], zx:zx + zoom.shape[1]] = zoom
        cv2.rectangle(panel, (inset, inset), (inset + photo_w, inset + photo_h), border, 1, cv2.LINE_AA)

        text_x = inset + photo_w + max(10, cut)
        text_right = panel_w - inset
        header_y = inset + max(3, cut // 3)
        header_h = max(26, round(panel_h * .20))
        cv2.rectangle(panel, (text_x, header_y), (text_right, header_y + header_h), (27, 27, 224), -1)
        cv2.rectangle(panel, (text_x, header_y), (text_right, header_y + header_h), border, 1, cv2.LINE_AA)
        for x in (text_x, text_right):
            for y in (header_y, header_y + header_h):
                size = max(2, cut // 5)
                cv2.rectangle(panel, (x - size, y - size), (x + size, y + size), border, -1)

        font = cv2.FONT_HERSHEY_SIMPLEX
        speed = self.track_speeds.get(track_id)
        if speed and speed[1] == "km/h":
            prefix = "~" if self.speed_calibration.get("approximate") else ""
            speed_label = f"Vitesse : {prefix}{speed[0]:.1f} km/h"
        else:
            speed_label = "Vitesse indisponible"
        now = datetime.now().astimezone()
        identity = f"ID: {track_id}  |  {class_name.capitalize()}"
        rows = [(identity, header_y + round(header_h * .70), 1.1)]
        if alert_type:
            title, icon = self.crop_alert_style(alert_type)
            icon_size = min(header_h - 4, max(12, cut * 2))
            center = text_x + icon_size // 2 + 6
            base = header_y + (header_h + icon_size) // 2
            self.traffic_icons.annotate(
                panel, sv.Detections(xyxy=np.asarray([[center, base, center + 1, base + 1]], dtype=float)),
                [icon], keep_visible=True, size=icon_size,
            )
            rows = [(title, rows[0][1], 1.0), (identity, round(panel_h * .47), .95)]
        rows.extend([
            (speed_label, round(panel_h * (.64 if alert_type else .54)), .90),
            (f"Capture : {now:%H:%M:%S %Z}", round(panel_h * .81), .80),
        ])
        if canonical_class_name(class_name) in VEHICLES and (not alert_type or alert_type in self.PLATE_ALERT_TYPES):
            plate_label = self.plate_ocr.label(int(track_id))
            if plate_label:
                rows.append((plate_label, round(panel_h * .92), .72))
        text_padding = max(6, cut // 2)
        for index, (label, y, emphasis) in enumerate(rows):
            left = text_x + text_padding + (icon_size + 5 if alert_type and index == 0 else 0)
            available = text_right - left - text_padding
            thickness = max(1, round(panel_h / 112))
            text_width = cv2.getTextSize(label, font, 1, thickness)[0][0]
            text_scale = min(panel_h / 200 * emphasis, available / max(text_width, 1))
            cv2.putText(panel, label, (left, y), font, text_scale, border,
                        thickness, cv2.LINE_AA)

    def finish(self):
        if self.drawing_line.get():
            self.status.set("Une ligne nécessite exactement deux points.")
            return
        if len(self.draft) < 3:
            messagebox.showinfo("Polygone", "Tracer au moins trois sommets.")
            return
        is_modern_zone_editor = getattr(self, "modern_line_labels", False)
        named_feature = self.named_zone_enabled.get() if is_modern_zone_editor else self.custom_zone_mode.get()
        is_zone_polygon = self.custom_zone_mode.get() and (named_feature or self.forbidden_zone_mode.get())
        if is_zone_polygon:
            name = self.custom_zone_name.get().strip()
            if not name:
                messagebox.showinfo("Zone", "Donnez un nom à la zone.")
                return
            if name in self.custom_zones and name != getattr(self, "_selected_zone_original", None):
                self.status.set(f"Le nom « {name} » existe déjà. Choisissez un nom libre.")
                return
            self.custom_zones[name] = self.draft[:]
            previous_name = getattr(self, "_selected_zone_original", None)
            if previous_name and previous_name != name:
                for collection in (self.custom_zone_class_filters, self.custom_zone_metrics, self.forbidden_zone_classes,
                                   self.stationary_thresholds, self.zone_vehicle_thresholds, self.forbidden_thresholds, self.forbidden_distance_px,
                                   self.custom_zone_detectors):
                    collection.pop(previous_name, None)
                self.named_zone_names.discard(previous_name)
                self.forbidden_zone_names.discard(previous_name)
                self.custom_zones.pop(previous_name, None)
            named_classes = {class_name for class_name, selected in self.zone_class_buttons.items() if selected.get()}
            aliases = {"moto": "motorcycle", "motorbike": "motorcycle", "men": "person", "human": "person"}
            if self.forbidden_zone_mode.get():
                prohibited_classes = {
                    aliases.get(class_name, class_name)
                    for class_name, selected in getattr(self, "forbidden_class_buttons", self.zone_class_buttons).items()
                    if selected.get()
                }
                self.forbidden_zone_classes[name] = prohibited_classes
                self.forbidden_zone_names.add(name)
            else:
                self.forbidden_zone_classes.pop(name, None)
                self.forbidden_zone_names.discard(name)
            if named_feature:
                normalized_classes = {aliases.get(class_name, class_name) for class_name in named_classes}
                self.custom_zone_class_filters[name] = normalized_classes or set(VEHICLES) | {"person"}
                self.named_zone_names.add(name)
                self.custom_zone_metrics.setdefault(name, ZoneMetrics(direction="N"))
            else:
                self.custom_zone_class_filters.pop(name, None)
                self.custom_zone_metrics.pop(name, None)
                self.named_zone_names.discard(name)
            try:
                if named_feature:
                    stop_threshold = float(self.stationary_threshold_var.get().replace(",", "."))
                    vehicle_threshold = int(self.zone_vehicle_threshold_var.get())
                    if not math.isfinite(stop_threshold) or stop_threshold <= 0 or vehicle_threshold < 1:
                        raise ValueError("Les seuils de la zone nommée doivent être supérieurs à zéro.")
                    self.stationary_thresholds[name] = stop_threshold
                    self.zone_vehicle_thresholds[name] = vehicle_threshold
                else:
                    self.stationary_thresholds.pop(name, None)
                    self.zone_vehicle_thresholds.pop(name, None)
                if self.forbidden_zone_mode.get():
                    forbidden_threshold = float(self.forbidden_threshold_var.get().replace(",", "."))
                    if not math.isfinite(forbidden_threshold) or forbidden_threshold <= 0:
                        raise ValueError("Le délai de présence interdite doit être supérieur à zéro.")
                    self.forbidden_thresholds[name] = forbidden_threshold
                else:
                    self.forbidden_thresholds.pop(name, None)
            except ValueError as exc:
                self.custom_zones.pop(name, None)
                self.custom_zone_class_filters.pop(name, None)
                self.custom_zone_metrics.pop(name, None)
                self.named_zone_names.discard(name)
                self.forbidden_zone_names.discard(name)
                self.forbidden_zone_classes.pop(name, None)
                self.stationary_thresholds.pop(name, None)
                self.zone_vehicle_thresholds.pop(name, None)
                self.forbidden_thresholds.pop(name, None)
                self.status.set(f"Seuil de zone invalide : {exc}")
                self.draft = []
                self.draw()
                return
            self.zones_enabled = True
            features = []
            if named_feature:
                features.append("Zone nommée · suivi d’arrêt")
            if self.forbidden_zone_mode.get():
                features.append("Zone interdite · alerte de présence")
            self.status.set(f"Zone {name} enregistrée : {', '.join(features)}.")
            self.custom_zone_name.set(self.next_zone_name() if named_feature else self.next_forbidden_zone_name())
        else:
            self.zones[self.direction.get()][self.role.get()] = self.draft[:]
        self.draft = []
        self.reset()
        self.draw()

    def undo(self):
        if self.draft: self.draft.pop()
        self.draw()

    def clear(self):
        if self.custom_zone_mode.get():
            name = self.custom_zone_name.get().strip()
            self.custom_zones.pop(name, None)
            self.custom_zone_class_filters.pop(name, None)
            self.custom_zone_metrics.pop(name, None)
            self.forbidden_zone_classes.pop(name, None)
            self.stationary_thresholds.pop(name, None)
            self.zone_vehicle_thresholds.pop(name, None)
            self.forbidden_thresholds.pop(name, None)
            self.named_zone_names.discard(name)
            self.forbidden_zone_names.discard(name)
        else:
            self.zones[self.direction.get()][self.role.get()] = []
        self.draft = []
        self.reset()
        self.draw()

    def save(self):
        if self.frame is None: return
        default_name = getattr(self, "_preferred_zone_save_name", None) or (
            f"zones_{Path(str(self.source)).stem}.json" if self.source else "zones.json"
        )
        path = filedialog.asksaveasfilename(
            initialdir=str(self.zone_data_dir),
            initialfile=default_name,
            defaultextension=".json",
            filetypes=[("Profil de zones JSON", "*.json")],
        )
        if path:
            h,w = self.frame.shape[:2]
            Path(path).write_text(json.dumps({"size":[w,h],"zones":self.zones,"custom_zones":self.custom_zones,"named_zones":sorted(self.named_zone_names),"parking_zones":sorted(self.parking_zones),"custom_zone_classes":{k: sorted(v) for k,v in self.custom_zone_class_filters.items()},"forbidden_zone_classes":{k: sorted(v) for k,v in self.forbidden_zone_classes.items()},"forbidden_zones":sorted(self.forbidden_zone_names),"stationary_thresholds":self.stationary_thresholds,"zone_vehicle_thresholds":self.zone_vehicle_thresholds,"forbidden_thresholds":self.forbidden_thresholds,"forbidden_distance_px":self.forbidden_distance_px,"count_lines":self.count_lines,"count_line_directions":self.count_line_directions,"count_line_classes":{name:sorted(values) for name,values in self.count_line_classes.items() if name in self.count_lines},"wrong_way_lines":sorted(self.wrong_way_lines),"speed_calibration":self.speed_calibration or None,"source_name":Path(str(self.source)).name if self.source else None}, indent=2), encoding="utf-8")
            values = self.zone_profile_names()
            self.zone_menu.configure(values=values)
            self.zone_choice.set(Path(path).name)
            self.status.set(f"Zones sauvegardées dans le volume persistant : {Path(path).name}")

    def load(self):
        path = filedialog.askopenfilename(initialdir=str(self.zone_data_dir), title="Charger un profil depuis /data_zone", filetypes=[("Profils JSON", "*.json")])
        if not path: return
        try:
            destination = Path(path)
            self.zone_menu.configure(values=self.zone_profile_names())
            self.zone_choice.set(destination.name)
            self.load_zones(destination)
        except OSError as exc:
            messagebox.showerror("Import des zones", str(exc))

    def load_zones(self, path):
        try:
            profile_text = Path(path).read_text(encoding="utf-8")
            raw_profile = json.loads(profile_text)
            has_named_zone_metadata = "named_zones" in raw_profile
            profile = ZoneProfile.model_validate(raw_profile)
            data = profile.model_dump()
            source_w, source_h = profile.size
            target_w = target_h = None
            if self.frame is not None:
                target_h, target_w = self.frame.shape[:2]
            for d in DIRECTIONS:
                for role in ("in","out"):
                    points = data["zones"][d][role]
                    # Les vidéos n'ont pas toujours la même résolution. On
                    # adapte les sommets du profil à l'image courante au lieu
                    # de provoquer une erreur de broadcasting du masque.
                    if source_w > 0 and source_h > 0 and target_w and target_h and (source_w, source_h) != (target_w, target_h):
                        sx, sy = target_w / source_w, target_h / source_h
                        data["zones"][d][role] = [[round(float(x) * sx, 2), round(float(y) * sy, 2)] for x, y in points]
            if source_w > 0 and source_h > 0 and target_w and target_h and (source_w, source_h) != (target_w, target_h):
                sx, sy = target_w / source_w, target_h / source_h
                data["custom_zones"] = {
                    name: [[round(float(x) * sx, 2), round(float(y) * sy, 2)] for x, y in points]
                    for name, points in data.get("custom_zones", {}).items()
                }
                data["count_lines"] = {
                    name: [[round(float(x) * sx, 2), round(float(y) * sy, 2)] for x, y in points]
                    for name, points in data.get("count_lines", {}).items()
                }
                saved_calibration = data.get("speed_calibration") or {}
                if len(saved_calibration.get("source_points", [])) == 4:
                    saved_calibration["source_points"] = [
                        [round(float(x) * sx, 2), round(float(y) * sy, 2)]
                        for x, y in saved_calibration["source_points"]
                    ]
                    data["speed_calibration"] = saved_calibration
            # Geometry has now been adapted to the active frame. Keep profile
            # dimensions in sync so reloads cannot scale points a second time.
            if target_w and target_h:
                data["size"] = [int(target_w), int(target_h)]
            self.zones = data["zones"]
            self.custom_zones = {str(name): points for name, points in data.get("custom_zones", {}).items()}
            self.forbidden_zone_classes = {str(name): set(values) for name, values in data.get("forbidden_zone_classes", {}).items()}
            self.parking_zones = set(data.get("parking_zones", []))
            self.forbidden_zone_names = set(data.get("forbidden_zones", self.forbidden_zone_classes.keys()))
            if has_named_zone_metadata:
                self.named_zone_names = set(data.get("named_zones", []))
            else:
                # Anciens profils : une zone était nommée par défaut, sauf
                # celles explicitement marquées interdites.
                self.named_zone_names = set(self.custom_zones) - self.forbidden_zone_names - self.parking_zones
            self.stationary_thresholds = {str(name): float(value) for name, value in data.get("stationary_thresholds", {}).items()}
            self.zone_vehicle_thresholds = {str(name): int(value) for name, value in data.get("zone_vehicle_thresholds", {}).items()}
            self.forbidden_distance_px = dict(data.get("forbidden_distance_px", {}))
            self.forbidden_thresholds = {str(name): float(value) for name, value in data.get("forbidden_thresholds", {}).items()}
            for name in self.custom_zones:
                self.stationary_thresholds.setdefault(name, 6.0)
                self.zone_vehicle_thresholds.setdefault(name, 20)
                self.forbidden_thresholds.setdefault(name, 6.0)
            self.count_lines = {str(name): tuple(tuple(point) for point in points) for name, points in data.get("count_lines", {}).items()}
            self.count_line_directions = {
                name: data.get("count_line_directions", {}).get(name, "in")
                for name in self.count_lines
            }
            self.count_line_classes = {name: set(values) for name, values in data.get("count_line_classes", {}).items() if name in self.count_lines}
            self.wrong_way_lines = set(data.get("wrong_way_lines", [])) & set(self.count_lines)
            self.illegal_movements = {
                (pair[0], pair[1]) for pair in (data.get("illegal_movements") or [])
                if isinstance(pair, (list, tuple)) and len(pair) == 2
                and all(isinstance(line, str) and line in self.count_lines for line in pair)
                and pair[0] != pair[1]
            }
            self.movement_crossings.clear()
            calibration = data.get("speed_calibration") or {}
            self.speed_calibration = calibration if isinstance(calibration, dict) else {}
            self.speed_transform = None
            if len(self.speed_calibration.get("source_points", [])) == 4:
                source_points = np.asarray(self.speed_calibration["source_points"], dtype=np.float32)
                width_m = float(self.speed_calibration.get("width_m", 0))
                length_m = float(self.speed_calibration.get("length_m", 0))
                if width_m > 0 and length_m > 0:
                    target_points = np.asarray([[0, 0], [width_m, 0], [width_m, length_m], [0, length_m]], dtype=np.float32)
                    self.speed_transform = cv2.getPerspectiveTransform(source_points, target_points)
            self.line_counters = {
                name: sv.LineZone(
                    start=sv.Point(x=int(points[0][0]), y=int(points[0][1])),
                    end=sv.Point(x=int(points[1][0]), y=int(points[1][1])),
                )
                for name, points in self.count_lines.items()
            }
            self.custom_zone_class_filters = {str(name): set(values) for name, values in data.get("custom_zone_classes", {}).items()}
            self.custom_zone_metrics = {name: ZoneMetrics(direction="N") for name in self.named_zone_names}
            self.zones_enabled = True
            self.draft = []
            self.reset()
            self.draw()
        except Exception as exc:
            messagebox.showerror("Zones", str(exc))

    def reset(self):
        self.flush_journal("interrupted")
        self.finish_alert_clips()
        self.clip_frames.clear()
        self.clip_slot = -1
        self.plate_ocr.clear()
        self.slowdowns.clear()
        self.video_layers.clear()
        self.heat_map_annotator = sv.HeatMapAnnotator()
        self.report_line_passages.clear()
        self.parking_active.clear()
        self.parking_visits.clear()
        # Recreate each Supervision LineZone so its IN/OUT totals and per-class
        # counters return to zero while keeping the line geometry intact.
        self.line_counters = {
            name: sv.LineZone(
                start=sv.Point(x=int(points[0][0]), y=int(points[0][1])),
                end=sv.Point(x=int(points[1][0]), y=int(points[1][1])),
            )
            for name, points in self.count_lines.items()
        }
        self.tracks = {}
        self.stationary_alerts = {}
        self.forbidden_zone_alerts = {}
        self.line_wrong_way_alerts = {}
        self.movement_crossings.clear()
        self.zone_wait_alerts = {}
        self.speed_histories = {}
        self.track_speeds = {}
        self.telegram_alert_state = {}
        self.telegram_generation += 1
        self.last_stop_source_frame = None
        self.last_stop_annotated_frame = None
        self.last_stop_alerts = {}
        self.last_stop_capture_monotonic = 0.0
        self.tracked_for_click = None
        self.selected_track_id = None
        self.routes = defaultdict(set)
        self.route_classes = defaultdict(Counter)
        self.traversal_history.clear()
        self.total_crossed_vehicles = 0
        self.average_traversal_seconds = 0.0
        self.tracker = None
        self.rebuild_zone_detectors()
        self.trace_annotator = sv.TraceAnnotator(
            color=sv.Color.from_hex(TRAFFIC_RED if self.annotation_red.get() else TRAFFIC_GREEN),
            position=sv.Position.CENTER,
            trace_length=50,
            thickness=TRACE_THICKNESS,
            color_lookup=sv.ColorLookup.CLASS,
        )
        for metrics in self.zone_metrics.values():
            metrics.reset()
        self.dashboard()

    def rebuild_zone_detectors(self):
        """Construit les PolygonZone Supervision sur toute la résolution vidéo."""
        self.zone_detectors = {d: {"in": None, "out": None} for d in DIRECTIONS}
        self.custom_zone_detectors = {}
        if self.frame is None:
            return
        height, width = self.frame.shape[:2]
        for direction in DIRECTIONS:
            for role in ("in", "out"):
                points = self.zones[direction][role]
                if len(points) < 3:
                    continue
                polygon = np.asarray(points, dtype=np.int32)
                # PolygonZone utilise parfois le point bas égal à height.
                # Une bordure supplémentaire dans le masque évite l'index
                # hors limites tout en gardant la résolution de l'image.
                polygon[:, 0] = np.clip(polygon[:, 0], 0, width)
                polygon[:, 1] = np.clip(polygon[:, 1], 0, height)
                detector = sv.PolygonZone(
                    polygon=polygon,
                    triggering_anchors=(sv.Position.BOTTOM_CENTER,),
                )
                # Supervision 0.25 dimensionne normalement le masque sur les maxima
                # du polygone. On l'étend à l'image entière pour éviter tout clipping.
                detector.frame_resolution_wh = (width, height)
                detector.mask = sv.polygon_to_mask(polygon=polygon, resolution_wh=(width + 1, height + 1))
                self.zone_detectors[direction][role] = detector
        for name, points in self.rule_polygons().items():
            if len(points) < 3:
                continue
            polygon = np.asarray(points, dtype=np.int32)
            polygon[:, 0] = np.clip(polygon[:, 0], 0, width)
            polygon[:, 1] = np.clip(polygon[:, 1], 0, height)
            detector = sv.PolygonZone(polygon=polygon, triggering_anchors=(sv.Position.BOTTOM_CENTER,))
            detector.frame_resolution_wh = (width, height)
            detector.mask = sv.polygon_to_mask(polygon=polygon, resolution_wh=(width + 1, height + 1))
            self.custom_zone_detectors[name] = detector

    def update_parking(self, tracked, model_names, masks, now: float) -> None:
        for zone in self.parking_zones:
            active = self.parking_active.setdefault(zone, {})
            present = set()
            if tracked.tracker_id is not None and tracked.class_id is not None and zone in masks:
                for index in np.flatnonzero(masks[zone]):
                    track_id = int(tracked.tracker_id[index])
                    name = canonical_class_name(model_names[int(tracked.class_id[index])])
                    if track_id < 0 or name not in VEHICLES:
                        continue
                    present.add(track_id)
                    visit = active.get(track_id)
                    if visit is None:
                        visit = {"track_id": track_id, "class": name, "entered_at": now, "seconds": 0.0}
                        active[track_id] = visit
                        self.parking_visits[zone].append(visit)
                    visit["seconds"] = round(max(0.0, now - visit["entered_at"]), 1)
            for track_id, visit in list(active.items()):
                if track_id not in present and now - visit["entered_at"] - visit["seconds"] > 1:
                    del active[track_id]

    def parking_capacity(self, zone: str) -> int:
        return self.zone_vehicle_thresholds.get(zone, 20)

    def parking_outline_color(self, zone: str) -> tuple[int, int, int]:
        present = len(self.parking_active.get(zone, {}))
        return (30, 30, 245) if present >= self.parking_capacity(zone) else (255, 165, 57)

    def parking_snapshot(self, zone: str, recent_limit: int | None = None) -> dict:
        active = list(self.parking_active.get(zone, {}).values())
        visits = self.parking_visits.get(zone, [])
        active_keys = {id(visit) for visit in active}
        displayed = visits if recent_limit is None else [*active, *(visit for visit in visits[-recent_limit:] if id(visit) not in active_keys)]
        return {
            "entries": len(visits),
            "capacity": self.parking_capacity(zone),
            "present": len(active),
            "vehicles": [{**visit, "present": id(visit) in active_keys} for visit in displayed],
            "classes": dict(Counter(visit["class"] for visit in active)),
        }

    def rule_polygons(self):
        approaches = approach_polygons(self.zones)
        return {**self.custom_zones, **{
            name: points for name, points in approaches.items()
            if name in self.named_zone_names or name in self.forbidden_zone_names
        }}

    def pause(self):
        self.running = False
        if self.tick_job is not None:
            try:
                self.after_cancel(self.tick_job)
            except Exception:
                pass
            self.tick_job = None

    def start(self):
        if self.cap is None:
            messagebox.showinfo("Vidéo", "Ouvrir une vidéo d'abord.")
            return
        missing = [f"{d}/{role}" for d in DIRECTIONS for role in ("in","out") if len(self.zones[d][role]) < 3]
        has_custom_zone = bool(self.custom_zones)
        is_live_camera = bool(self.source and str(self.source).startswith(("http://", "https://")))
        # Un profil explicitement "Sans zones" autorise l'inférence seule.
        # La validation des 8 polygones reste active uniquement pour un profil de zones.
        # Missing native polygons only disable their corresponding metrics.
        # Do not block video analysis: a loaded profile may intentionally
        # contain named zones or count lines rather than an 8-polygon map.
        if missing and not self.zones_enabled:
            self.status.set("Inférence sans zones : métriques de zones en attente d'un profil.")
        elif missing and self.zones_enabled:
            self.status.set("Profil chargé : analyse avec les zones et lignes dessinées; voies natives absentes ignorées.")
        elif missing and is_live_camera:
            self.status.set("Caméra en direct : inférence active, dessinez les zones pour activer les métriques.")
        self.pause()
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        ok, first_frame = self.cap.read()
        if not ok:
            messagebox.showerror("Vidéo", "Impossible de relancer la vidéo depuis le début.")
            return
        self.frame = first_frame
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        self.index = 0
        self.processing_fps = 0.0
        self.gpu_util = 0
        self.perf_history.clear()
        self.reset()
        self.report_finished = False
        self.report_started_at = datetime.now().astimezone().isoformat(timespec="seconds")
        self.report_event_history = []
        self.report_event_keys = set()
        self.report_class_frames = {}
        self.report_class_minutes = {}
        self.report_zone_max = {}
        self.report_speed_sum = 0.0
        self.report_speed_samples = 0
        self.report_speed_max = 0.0
        self.report_fps_sum = 0.0
        self.report_fps_max = 0.0
        self.report_fps_samples = 0
        self.report_object_peak = 0
        if self.model is None:
            try:
                if not torch.cuda.is_available():
                    raise RuntimeError("CUDA n'est pas disponible dans le conteneur.")
                model_path = self.weights.get().strip() or "yolo26n.pt"
                self.model = YOLO(model_path, task="detect")
                if Path(model_path).suffix.lower() == ".pt":
                    self.model.to("cuda:0")
            except Exception as exc:
                messagebox.showerror("YOLO", str(exc))
                return
        if self.tracker is None: self.tracker = sv.ByteTrack(track_activation_threshold=0.1)
        self.journal_session = {
            "country": os.environ.get("TRICOLOR_ANALYSIS_COUNTRY") or None,
            "id": uuid.uuid4().hex,
            "camera_id": os.environ.get("TRICOLOR_ANALYSIS_CAMERA_ID") or getattr(self, "telegram_camera_id", "") or None,
            "location": self.camera_location_var.get().strip(),
            "source": Path(str(self.source or "").split("?", 1)[0]).name if not self.is_live_source() else "live",
            "model": Path(self.weights.get().strip()).name,
            "started_at": datetime.now(timezone.utc).isoformat(),
        }
        self.journal_rows = []
        self.journal_profiles = {}
        self.journal_zone_entries = {}
        self.journal_plate_reads = set()
        self.journal_vehicle_tracks = set()
        self.journal_profile_frame = None
        self.journal_last_flush = time.monotonic()
        self.journal_event("session_started", {})
        self.flush_journal()
        if not self.running:
            self.running = True
            self.tick_job = self.after(1, self.tick)

    def toggle_annotation_color(self):
        """Bascule les annotations d’objet entre vert vif et rouge vif."""
        self.annotation_red.set(not self.annotation_red.get())
        self.apply_annotation_colors()
        color_name = "rouge vif" if self.annotation_red.get() else "vert"
        self.annotation_color_text.set(f"Annotations : {color_name}")
        self.status.set(f"Couleur des annotations d’objet : {color_name}.")
        self.draw()

    def apply_annotation_colors(self):
        override = self.annotation_red.get()
        active_color = TRAFFIC_RED if override else TRAFFIC_GREEN
        colors = {
            name: active_color if override else base_color
            for name, base_color in self.base_class_annotation_colors.items()
        }
        self.class_annotation_colors = colors
        green = sv.Color.from_hex(active_color)
        class_names = ("car", "truck", "motorcycle", "motorbike", "bike", "person", "bus")
        self.box_annotators = {
            mode: {
                name: (
                    sv.DotAnnotator(color=sv.Color.from_hex(colors[name]), radius=8, outline_thickness=2)
                    if mode == "Points"
                    else annotator(color=sv.Color.from_hex(colors[name]), thickness=4)
                )
                for name in class_names
            }
            for mode, annotator in (
                ("Boîtes", sv.BoxAnnotator),
                ("Boîtes arrondies", sv.RoundBoxAnnotator),
                ("Ellipses", sv.EllipseAnnotator),
                ("Points", sv.DotAnnotator),
            )
        }
        self.no_zone_box_annotators = {
            "Boîtes": sv.BoxAnnotator(color=green, thickness=4),
            "Boîtes arrondies": sv.RoundBoxAnnotator(color=green, thickness=4),
            "Ellipses": sv.EllipseAnnotator(color=green, thickness=4),
            "Points": sv.DotAnnotator(color=green, radius=8, outline_thickness=2),
        }
        self.unknown_corner_annotator = sv.BoxCornerAnnotator(
            color=green, thickness=4, corner_length=30
        )
        self.corner_annotators = {
            direction: sv.BoxCornerAnnotator(
                color=green if override else sv.Color.from_hex(COLORS[direction]),
                thickness=4,
                corner_length=30,
            )
            for direction in DIRECTIONS
        }
        self.triangle_annotator = sv.TriangleAnnotator(
            color=green, base=22, height=22, outline_thickness=2
        )
        self.triangle_class_annotators = {
            "person": sv.TriangleAnnotator(color=sv.Color.from_hex(colors["person"]), base=22, height=22, outline_thickness=2),
            "motorcycle": sv.TriangleAnnotator(color=sv.Color.from_hex(colors["motorcycle"]), base=22, height=22, outline_thickness=2),
            "vehicle": sv.TriangleAnnotator(color=sv.Color.from_hex(colors["car"]), base=22, height=22, outline_thickness=2),
        }
        self.label_annotators = {
            name: sv.LabelAnnotator(
                color=sv.Color.from_hex(color),
                text_color=sv.Color.WHITE,
                text_scale=0.68,
                text_thickness=2,
                text_padding=5,
                text_position=sv.Position.CENTER,
            )
            for name, color in colors.items()
        }
        self.no_zone_label_annotator = sv.LabelAnnotator(
            color=green,
            text_color=sv.Color.WHITE,
            text_scale=0.68,
            text_thickness=2,
            text_padding=5,
            text_position=sv.Position.CENTER,
        )
        self.trace_annotator = sv.TraceAnnotator(
            color=green,
            position=sv.Position.CENTER,
            trace_length=50,
            thickness=TRACE_THICKNESS,
            color_lookup=sv.ColorLookup.CLASS,
        )
        if hasattr(self, "annotation_color_button"):
            self.annotation_color_button.configure(
                fg_color=active_color,
                hover_color="#c90000" if override else UI["green_hover"],
                text_color="#ffffff" if override else "#06120a",
            )

    def detection_confidence(self) -> float:
        """Tolère une saisie temporairement incomplète sans arrêter la vidéo."""
        try:
            value = float(self.confidence_var.get().replace(",", "."))
            if not math.isfinite(value) or not 0.01 <= value <= 1.0:
                raise ValueError("Seuil hors limites")
            self._last_confidence = value
        except (TypeError, ValueError):
            pass
        return getattr(self, "_last_confidence", 0.15)

    @staticmethod
    def encode_alert_clip(path, frames):
        temporary = path.with_suffix(".partial.mp4")
        try:
            subprocess.run(
                ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "image2pipe",
                 "-framerate", "8", "-vcodec", "mjpeg", "-i", "pipe:0", "-an",
                 "-c:v", "libx264", "-preset", "ultrafast", "-threads", "1",
                 "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(temporary)],
                input=b"".join(frames), check=True, timeout=60,
            )
            temporary.replace(path)
            return True
        except (OSError, subprocess.SubprocessError, cv2.error):
            LOGGER.exception("Impossible de sauvegarder le clip d’alerte")
        finally:
            temporary.unlink(missing_ok=True)

    def finish_alert_clips(self, slot=None):
        for path, (start, end) in list(self.clip_pending.items()):
            if slot is not None and slot < end:
                continue
            self.clip_pending.pop(path)
            frames = [jpeg for sample, jpeg in self.clip_frames if start <= sample < end]
            if frames:
                threading.Thread(target=self.encode_alert_clip, args=(path, frames), daemon=True).start()

    def tick(self):
        self.tick_job = None
        if not self.running or self.cap is None: return
        tick_started = time.perf_counter()
        ok, image = self.cap.read()
        if not ok:
            self.finish_alert_clips()
            self.pause()
            self.stop_recording()
            report = None
            if not self.is_live_source():
                try:
                    report = self.write_processing_report()
                except Exception as exc:
                    LOGGER.exception("Échec du rapport vidéo")
                    self.status.set(f"Vidéo terminée ; rapport non créé : {exc}")
            if report is not None:
                self.status.set(f"Fin de la vidéo · rapport : {report.name}")
            elif self.is_live_source():
                self.flush_journal("source_ended")
                self.status.set("Flux terminé.")
            return
        self.index += 1
        now = self.index/self.fps
        stationary_now = time.monotonic() if self.is_live_source() else now
        try:
            model_suffix = Path(self.weights.get().strip()).suffix.lower()
            inference_options = {
                "verbose": False,
                "conf": self.detection_confidence(),
                "device": 0,
            }
            # TensorRT plans are static-shape by default. Let Ultralytics read the
            # exported engine dimensions (e.g. traffic-P1.engine is 960x960) instead
            # of forcing the 640x640 default used for PyTorch checkpoints.
            if model_suffix != ".engine":
                inference_options["imgsz"] = 640
            if model_suffix == ".pt":
                inference_options["half"] = True
            predictions = self.model(image, **inference_options)[0]
            detected = sv.Detections.from_ultralytics(predictions)
            if detected.class_id is not None:
                selected_classes = {name for name, variable in self.class_selection.items() if variable.get()}
                # Normalize model-specific labels (for example "men") before
                # applying the UI class switches (which use "person").
                mask = np.array([canonical_class_name(predictions.names[int(c)]) in selected_classes for c in detected.class_id], bool)
                detected = detected[mask]
            if self.tracker is None:
                self.tracker = sv.ByteTrack(track_activation_threshold=0.1)
            tracked = self.tracker.update_with_detections(detected)
            self.tracked_for_click = tracked
            active_track_ids = (
                {int(track_id) for track_id in tracked.tracker_id if int(track_id) >= 0}
                if tracked.tracker_id is not None else set()
            )
            if self.index % 60 == 0:
                self.speed_histories = {
                    track_id: samples for track_id, samples in self.speed_histories.items()
                    if samples and stationary_now - samples[-1][0] <= 2
                }
            self.track_speeds = {
                track_id: speed for track_id, speed in self.track_speeds.items()
                if track_id in active_track_ids
            }
            clip_slot = int(stationary_now * 8)
            sample_clip = clip_slot > self.clip_slot
            should_render = sample_clip or self.writer is not None or self.index % self.display_every == 0
            for metrics in self.zone_metrics.values():
                metrics.vehicle_count = 0
            for metrics in self.custom_zone_metrics.values():
                metrics.vehicle_count = 0
            waits = {d: [] for d in DIRECTIONS}
            custom_waits = {name: [] for name in self.named_zone_names}
            forbidden_geometry = {
                name: np.asarray(points, dtype=np.float32)
                for name, points in self.rule_polygons().items()
                if name in self.forbidden_zone_names and name in self.forbidden_zone_classes and len(points) >= 3
            }
            approach_guides = {}
            previous_wait_alerts, self.zone_wait_alerts = self.zone_wait_alerts, {}
            previous_stationary_alerts = {int(key): dict(value) for key, value in self.stationary_alerts.items()}
            previous_forbidden_alerts = {key: dict(value) for key, value in self.forbidden_zone_alerts.items()}
            self.stationary_alerts = {}
            self.forbidden_zone_alerts = {}
            annotation_indices = {d: [] for d in DIRECTIONS}
            unknown_indices = []
            empty_zone_mask = np.zeros(len(tracked), dtype=bool)
            zone_masks = {
                direction: {
                    role: (
                        self.zone_detectors[direction][role].trigger(tracked)
                        if self.zone_detectors[direction][role] is not None
                        else empty_zone_mask
                    )
                    for role in ("in", "out")
                }
                for direction in DIRECTIONS
            }
            custom_masks = {
                name: detector.trigger(tracked)
                for name, detector in self.custom_zone_detectors.items()
            }
            calibration_points = self.speed_calibration.get("source_points", [])
            slowdown_contour = (
                np.asarray(calibration_points, dtype=np.float32)
                if self.speed_transform is not None and len(calibration_points) == 4 else None
            )
            slow_points = []
            layer_observations = []
            lane_samples = defaultdict(dict)
            lane_totals = Counter()
            lane_boxes = {}
            slowdown_dt = self.slowdowns.elapsed(stationary_now)
            heat_opacity = self.slowdown_heatmap_opacity_by_source.get(str(self.source), 0)
            self.zone_occupancy = {}
            self.update_parking(tracked, predictions.names, custom_masks, stationary_now)
            for name, detector in self.custom_zone_detectors.items():
                if name not in self.named_zone_names:
                    continue
                allowed = self.custom_zone_class_filters.get(name, set(VEHICLES) | {"person"})
                class_ids = {
                    class_id for class_id, class_name in predictions.names.items()
                    if canonical_class_name(class_name) in allowed
                }
                zone_detections = tracked[custom_masks[name]]
                if zone_detections.class_id is not None:
                    zone_detections = zone_detections[np.isin(zone_detections.class_id, list(class_ids))]
                ratio = occupancy_ratio(detector.mask, zone_detections)
                self.zone_occupancy[name] = ratio
                history = self.zone_occupancy_history.setdefault(name, deque(maxlen=1800))
                history.append((now, self.custom_zone_metrics[name].vehicle_count, ratio))
            visible_track_ids = (
                {int(track_id) for track_id in tracked.tracker_id if int(track_id) >= 0}
                if tracked.tracker_id is not None else set()
            )
            if getattr(self, "journal_session", None):
                if tracked.tracker_id is not None and tracked.class_id is not None:
                    for identifier, class_id in zip(tracked.tracker_id, tracked.class_id):
                        track_id = int(identifier)
                        if track_id < 0 or track_id in self.journal_vehicle_tracks:
                            continue
                        raw_class = str(predictions.names[int(class_id)])
                        category = canonical_class_name(raw_class)
                        if category in VEHICLES and len(self.journal_rows) < 1900:
                            self.journal_event("vehicle_detection", {
                                "track_id": track_id, "class": category,
                                "class_id": int(class_id), "model_class": raw_class,
                            })
                            self.journal_vehicle_tracks.add(track_id)
                journal_masks = {f"{direction}/{role}": mask for direction, roles in zone_masks.items() for role, mask in roles.items()}
                self.journal_zone_visits(tracked, predictions.names, {**journal_masks, **custom_masks}, visible_track_ids, stationary_now)
            for event_key, alert in list(self.line_wrong_way_alerts.items()):
                track_id = int(alert["track_id"])
                if track_id in visible_track_ids:
                    alert["last_seen"] = now
                    alert["seconds"] = max(0.0, now - alert["started"])
                    matching = np.flatnonzero(tracked.tracker_id == track_id)
                    if len(matching):
                        alert["box"] = tracked.xyxy[int(matching[0])].tolist()
                elif now - float(alert.get("last_seen", now)) > 2.0:
                    self.line_wrong_way_alerts.pop(event_key, None)
            if self.illegal_movements:
                self.movement_crossings = {
                    track: crossings for track, crossings in self.movement_crossings.items()
                    if track in active_track_ids or now - crossings["last_seen"] <= 2
                }
                for track in active_track_ids & self.movement_crossings.keys():
                    self.movement_crossings[track]["last_seen"] = now
            for name, counter in self.line_counters.items():
                line_tracks = tracked
                allowed = self.count_line_classes.get(name)
                if allowed is not None:
                    if not allowed or tracked.class_id is None:
                        continue
                    class_ids = [
                        class_id for class_id, class_name in predictions.names.items()
                        if canonical_class_name(class_name) in allowed
                    ]
                    line_tracks = tracked[np.isin(tracked.class_id, class_ids)]
                crossed_in, crossed_out = counter.trigger(line_tracks)
                expected_direction = self.count_line_directions.get(name, "in")
                checks_direction = name in self.wrong_way_lines
                if line_tracks.tracker_id is not None:
                    for index in np.flatnonzero(crossed_in | crossed_out):
                        category = (
                            canonical_class_name(predictions.names[int(line_tracks.class_id[index])])
                            if line_tracks.class_id is not None else ""
                        )
                        track_id = int(line_tracks.tracker_id[index])
                        self.video_layers.cross(stationary_now, track_id, name, category)
                        direction = "in" if crossed_in[index] else "out"
                        if self.illegal_movements and track_id >= 0 and category in VEHICLES:
                            self.check_illegal_movement(track_id, name, category, line_tracks.xyxy[index], now)
                        self.journal_event("line_crossing", {"line": name, "direction": direction, "track_id": track_id,
                                                             "class": category, "speed_kmh": self.track_speeds.get(track_id),
                                                             "class_id": int(line_tracks.class_id[index]) if line_tracks.class_id is not None else None,
                                                             "model_class": str(predictions.names[int(line_tracks.class_id[index])]) if line_tracks.class_id is not None else None,
                                                             "wrong_way": checks_direction and direction != expected_direction})
                if not self.is_live_source():
                    for direction, mask in (("in", crossed_in), ("out", crossed_out)):
                        for detection_index in np.flatnonzero(mask):
                            vehicle_class = (
                                canonical_class_name(predictions.names[int(line_tracks.class_id[detection_index])])
                                if line_tracks.class_id is not None else "unknown"
                            )
                            self.report_line_passages.append({
                                "line": name,
                                "vehicle_class": vehicle_class,
                                "track_id": int(line_tracks.tracker_id[detection_index])
                                if line_tracks.tracker_id is not None else None,
                                "direction": direction,
                                "elapsed_seconds": (self.index - 1) / self.fps,
                                "wrong_way": checks_direction and direction != expected_direction,
                            })
                if not checks_direction:
                    continue
                wrong_way_mask = crossed_out if expected_direction == "in" else crossed_in
                for detection_index in np.flatnonzero(wrong_way_mask):
                    if line_tracks.tracker_id is None or line_tracks.class_id is None:
                        continue
                    track_id = int(line_tracks.tracker_id[detection_index])
                    if track_id < 0:
                        continue
                    class_name = str(predictions.names[int(line_tracks.class_id[detection_index])]).lower().strip()
                    class_name = {"camion": "truck", "motorbike": "motorcycle", "moto": "motorcycle", "men": "person"}.get(class_name, class_name)
                    event_key = f"wrong-way:{name}:{track_id}"
                    previous_event = self.line_wrong_way_alerts.get(event_key, {})
                    self.line_wrong_way_alerts[event_key] = {
                        "event_key": event_key,
                        "track_id": track_id,
                        "class": class_name,
                        "seconds": 0.0,
                        "box": line_tracks.xyxy[detection_index].tolist(),
                        "zone": name,
                        "line": name,
                        "type": "SENS INVERSE",
                        "started": now,
                        "last_seen": now,
                        "timestamp": previous_event.get("timestamp") or datetime.now().astimezone().isoformat(timespec="seconds"),
                        "location": self.camera_location_var.get().strip(),
                    }
            if tracked.tracker_id is not None:
                for i, identifier in enumerate(tracked.tracker_id):
                    tid = int(identifier)
                    if tid < 0: continue
                    raw_speed_class = canonical_class_name(predictions.names[int(tracked.class_id[i])]) if tracked.class_id is not None else ""
                    x1,y1,x2,y2 = tracked.xyxy[i]
                    center = ((float(x1)+float(x2))/2,(float(y1)+float(y2))/2)
                    if raw_speed_class in VEHICLES:
                        foot = np.asarray([[[center[0], float(y2)]]], dtype=np.float32)
                        on_calibrated_road = slowdown_contour is not None and cv2.pointPolygonTest(
                            slowdown_contour, (center[0], float(y2)), False
                        ) >= 0
                        speed_kmh = None
                        if self.speed_transform is not None and not on_calibrated_road:
                            self.speed_histories.pop(tid, None)
                            self.track_speeds.pop(tid, None)
                        else:
                            measured = (
                                cv2.perspectiveTransform(foot, self.speed_transform)[0, 0]
                                if on_calibrated_road else foot[0, 0]
                            )
                            if not np.isfinite(measured).all():
                                self.speed_histories.pop(tid, None)
                                self.track_speeds.pop(tid, None)
                            else:
                                history = self.speed_histories.setdefault(tid, deque())
                                if history and stationary_now - history[-1][0] > 0.75:
                                    history.clear()
                                    self.track_speeds.pop(tid, None)
                                history.append((stationary_now, float(measured[0]), float(measured[1])))
                                while len(history) > 2 and stationary_now - history[1][0] > 1.0:
                                    history.popleft()
                                elapsed = history[-1][0] - history[0][0]
                                if 0.5 <= elapsed <= 2:
                                    speed_value = math.dist(history[0][1:], history[-1][1:]) / elapsed
                                    if on_calibrated_road:
                                        speed_kmh = speed_value * 3.6
                                        self.track_speeds[tid] = (speed_kmh, "km/h")
                                        self.report_speed_sum += speed_kmh
                                        self.report_speed_samples += 1
                                        self.report_speed_max = max(self.report_speed_max, speed_kmh)
                                    else:
                                        self.track_speeds[tid] = (speed_value, "px/s")
                        layer_lanes = tuple(
                            [f"Voie {direction}" for direction in DIRECTIONS
                             if zone_masks[direction]["in"][i] or zone_masks[direction]["out"][i]]
                            + [name for name, mask in custom_masks.items() if mask[i]]
                        )
                        layer_observations.append(Observation(
                            tid, raw_speed_class, (round(center[0]), round(float(y2))), speed_kmh,
                            self.video_layers.stopped(tid, stationary_now, speed_kmh), layer_lanes,
                        ))
                        if on_calibrated_road and not any(mask[i] for name, mask in custom_masks.items() if name in self.parking_zones):
                            lanes = [f"Voie {direction}" for direction in DIRECTIONS if zone_masks[direction]["in"][i]]
                            lanes.extend(name for name, mask in custom_masks.items() if name in self.named_zone_names and mask[i])
                            for lane in set(lanes):
                                lane_totals[lane] += 1
                                if speed_kmh is not None:
                                    lane_samples[lane][tid] = speed_kmh
                                    lane_boxes[lane] = (tid, tracked.xyxy[i].tolist())
                            if heat_opacity and speed_kmh is not None:
                                slow_points.append((center[0], float(y2), speed_kmh))
                    state = self.tracks.setdefault(tid, {"origin":None,"center":None,"last":None,"still":0.0,"wait":0.0,"outs":set(),"entry_time":None,"counted_crossing":False,"custom_entries":{},"custom_stationary":{},"forbidden_entries":{}})
                    here_in = [d for d in DIRECTIONS if zone_masks[d]["in"][i]]
                    here_out = [d for d in DIRECTIONS if zone_masks[d]["out"][i]]
                    if state["origin"] is None and here_in:
                        state["origin"] = here_in[0]
                        state["entry_time"] = now
                    if state["origin"]:
                        for dest in here_out:
                            if dest not in state["outs"]:
                                self.routes[(state["origin"],dest)].add(tid)
                                self.route_classes[(state["origin"], dest)][raw_speed_class or "unknown"] += 1
                                state["outs"].add(dest)
                                if not state["counted_crossing"] and state["entry_time"] is not None:
                                    traversal = max(0.0, now - state["entry_time"])
                                    self.traversal_history.append(traversal)
                                    self.total_crossed_vehicles += 1
                                    state["counted_crossing"] = True
                    if state["last"] is not None and state["center"] is not None:
                        delta = now-state["last"]
                        if 0 < delta <= 2 and math.dist(center,state["center"])/delta < 14 and here_in:
                            state["still"] += delta
                            if state["still"] >= 1.5: state["wait"] += delta
                        else:
                            state["still"] = 0.0
                    state["center"], state["last"] = center, now
                    for d in here_in:
                        self.zone_metrics[d].vehicle_count += 1
                        waits[d].append(state["wait"])
                    raw_class = canonical_class_name(predictions.names[int(tracked.class_id[i])]) if tracked.class_id is not None else ""
                    custom_candidates = []
                    for name, mask in custom_masks.items():
                        if name not in self.named_zone_names:
                            state["custom_entries"].pop(name, None)
                            continue
                        allowed = self.custom_zone_class_filters.get(name, set(VEHICLES) | {"person"})
                        if mask[i] and raw_class in allowed:
                            custom_candidates.append(name)
                            state["custom_entries"].setdefault(name, now)
                            dwell = max(0.0, now - state["custom_entries"][name])
                            threshold = self.stationary_threshold(name)
                            if ZoneWaitAlert.is_due(dwell, threshold):
                                entered = state["custom_entries"][name]
                                key = f"wait:{name}:{tid}:{entered:.6f}"
                                previous = previous_wait_alerts.get(key, {})
                                event = ZoneWaitAlert(
                                    event_key=key, track_id=tid, zone=name, vehicle_class=raw_class,
                                    seconds=dwell, threshold_s=threshold,
                                    box=tuple(map(float, tracked.xyxy[i])),
                                    timestamp=previous.get("timestamp") or datetime.now().astimezone().isoformat(timespec="seconds"),
                                    location=self.camera_location_var.get().strip(),
                                )
                                self.zone_wait_alerts[key] = event.model_dump(mode="json", by_alias=True)
                            self.custom_zone_metrics[name].vehicle_count += 1
                            custom_waits[name].append(state["wait"])
                            self.custom_zone_metrics[name].max_dwell_seconds = max(self.custom_zone_metrics[name].max_dwell_seconds, dwell)
                        elif not mask[i]:
                            state["custom_entries"].pop(name, None)

                    # Une zone interdite alerte lorsqu’une classe exclue y reste
                    # au-delà du délai défini pour cette zone.
                    forbidden_entries = state.setdefault("forbidden_entries", {})
                    for name, forbidden_classes in self.forbidden_zone_classes.items():
                        polygon = forbidden_geometry.get(name)
                        if polygon is None or raw_class not in forbidden_classes:
                            forbidden_entries.pop(name, None)
                            continue
                        bx1, by1, bx2, by2 = map(float, tracked.xyxy[i])
                        anchor = ((bx1 + bx2) / 2, by2)
                        inside = cv2.pointPolygonTest(polygon, anchor, False) >= 0
                        boundary, distance_px = self.distance_to_zone(anchor, polygon)
                        threshold_px = self.forbidden_distance_px.get(name, 30.0)
                        distance_m = None
                        if not inside and threshold_px > 0 and distance_px <= threshold_px:
                            distance_m = self.zone_distance_meters(anchor, polygon)
                            guide = approach_guides.get(tid)
                            if guide is None or distance_px < guide[2]:
                                approach_guides[tid] = (anchor, boundary, distance_px, distance_m, tracked.xyxy[i])
                        is_violation = inside or (threshold_px > 0 and distance_px <= threshold_px)
                        if is_violation:
                            status = "inside" if inside else "approach"
                            previous_status, entered_at = forbidden_entries.get(name, (status, now))
                            if previous_status != status:
                                entered_at = now
                            forbidden_entries[name] = (status, entered_at)
                            elapsed_in_zone = max(0.0, now - entered_at)
                            if elapsed_in_zone >= self.forbidden_threshold(name):
                                event_key = f"forbidden:{status}:{name}:{tid}:{entered_at:.6f}"
                                previous_event = previous_forbidden_alerts.get(event_key, {})
                                self.forbidden_zone_alerts[event_key] = {
                                    "event_key": event_key, "track_id": tid, "class": raw_class,
                                    "seconds": elapsed_in_zone, "box": tracked.xyxy[i].tolist(),
                                    "zone": name,
                                    "type": "ZONE INTERDITE" if inside else "APPROCHE ZONE INTERDITE",
                                    "distance_px": 0.0 if inside else round(distance_px, 1),
                                    "distance_m": distance_m,
                                    "distance_threshold_px": threshold_px,
                                    "timestamp": previous_event.get("timestamp") or datetime.now().astimezone().isoformat(timespec="seconds"),
                                    "location": self.camera_location_var.get().strip(),
                                }
                        else:
                            forbidden_entries.pop(name, None)

                    # Une zone nommée est prioritaire. À défaut, les quatre zones
                    # directionnelles d'entrée servent aussi à détecter un arrêt.
                    stop_zone = custom_candidates[0] if custom_candidates else None
                    if raw_class in VEHICLES and any(custom_masks[name][i] for name in self.parking_zones if name in custom_masks):
                        stop_zone = None
                    active_stop_zones = [stop_zone] if stop_zone else []
                    for name in list(state["custom_stationary"]):
                        if name not in active_stop_zones:
                            state["custom_stationary"].pop(name, None)
                    if stop_zone:
                        stationary = state["custom_stationary"].get(stop_zone)
                        if stationary is None:
                            stationary = {"started": stationary_now, "anchor": center, "last": stationary_now, "elapsed": 0.0}
                            state["custom_stationary"][stop_zone] = stationary
                        else:
                            delta = stationary_now - stationary["last"]
                            box = tracked.xyxy[i]
                            box_diagonal = math.hypot(float(box[2] - box[0]), float(box[3] - box[1]))
                            # Une ancre stable évite que la vibration du détecteur
                            # réinitialise le délai d'un véhicule réellement arrêté.
                            movement_tolerance = max(18.0, box_diagonal * 0.20)
                            moved = math.dist(center, stationary["anchor"]) > movement_tolerance
                            if 0 < delta <= 2 and not moved:
                                stationary["elapsed"] += delta
                            elif moved or delta > 2 or delta <= 0:
                                stationary["started"] = stationary_now
                                stationary["anchor"] = center
                                stationary["elapsed"] = 0.0
                            stationary["last"] = stationary_now
                        if stationary["elapsed"] >= self.stationary_threshold(stop_zone):
                            if tid not in previous_stationary_alerts:
                                LOGGER.info(
                                    "Arrêt confirmé : classe=%s, zone=%s, durée=%.1f s",
                                    raw_class, stop_zone, float(stationary["elapsed"]),
                                )
                            previous_event = previous_stationary_alerts.get(tid, {})
                            self.stationary_alerts[tid] = {
                                "event_key": f"stop:{tid}",
                                "track_id": tid,
                                "class": raw_class,
                                "seconds": stationary["elapsed"],
                                "box": tracked.xyxy[i].tolist(),
                                "zone": stop_zone,
                                "type": "VEHICULE IMMOBILE",
                                "timestamp": previous_event.get("timestamp") or datetime.now().astimezone().isoformat(timespec="seconds"),
                                "location": self.camera_location_var.get().strip(),
                            }
                            self.selected_track_id = tid
                    if state["origin"] in DIRECTIONS:
                        annotation_indices[state["origin"]].append(i)
                    else:
                        unknown_indices.append(i)
            previous_alerts = self.slowdowns.alerts
            self.slowdowns.alerts = {}
            if lane_totals or self.slowdowns.lanes:
                try:
                    default_capacity = max(1, int(self.zone_vehicle_threshold_var.get()))
                except ValueError:
                    default_capacity = 20
                for name in lane_totals.keys() | self.slowdowns.lanes.keys():
                    if name not in self.slowdowns.lanes:
                        self.slowdowns.lanes[name] = LaneSlowdown()
                    lane = self.slowdowns.lanes[name]
                    capacity = self.zone_vehicle_thresholds.get(name, default_capacity)
                    lane.update(lane_samples[name], lane_totals[name], capacity, slowdown_dt)
                    if lane.current["congested"] and not self.speed_calibration.get("approximate", False):
                        tid, box = lane_boxes[name]
                        key = f"slowdown:{self.slowdowns.generation}:{name}:{lane.episode}"
                        self.slowdowns.alerts[key] = {
                            **lane.current, "event_key": key, "type": "RALENTISSEMENT PERSISTANT",
                            "zone": name, "class": "véhicules", "track_id": tid, "box": box,
                            "seconds": lane.current["slowdown_seconds"],
                            "timestamp": previous_alerts.get(key, {}).get("timestamp") or datetime.now().astimezone().isoformat(timespec="seconds"),
                            "location": self.camera_location_var.get().strip(),
                        }
            self.video_layers.record(stationary_now, layer_observations)
            if heat_opacity and slowdown_contour is not None:
                height, width = image.shape[:2]
                self.slowdowns.accumulate(slow_points, width, height, slowdown_dt)
            else:
                self.slowdowns.heat.fill(0)
            if not self.stationary_alerts:
                self.last_stop_source_frame = None
                self.last_stop_annotated_frame = None
                self.last_stop_alerts = {}
            manual_capture_due = (
                bool(self.active_object_alerts())
                and time.monotonic() - self.last_stop_capture_monotonic >= 1.0
            )
            telegram_due = self.due_telegram_alerts()
            self.submit_plate_crops(image, tracked, predictions.names)
            if self.person_blur_by_source.get(str(self.source), True) and detected.class_id is not None and len(detected):
                person_mask = np.asarray([
                    canonical_class_name(predictions.names[int(class_id)]) == "person"
                    for class_id in detected.class_id
                ], dtype=bool)
                if person_mask.any():
                    image = self.person_blur_annotator.annotate(
                        scene=image, detections=detected[person_mask]
                    )
            telegram_source_frame = image.copy() if (telegram_due or manual_capture_due) else None
            if telegram_due or manual_capture_due:
                # Garde une capture fraîche pour l'envoi automatique ou manuel.
                should_render = True
            # Les annotations sont dessinées uniquement sur les images affichées
            # ou enregistrées ; le suivi et les métriques restent calculés à chaque image.
            if should_render:
                crop_source = (
                    image.copy() if self.active_object_alerts()
                    or (self.selected_track_id is not None and self.crop_click_enabled.get()) else image
                )
                self.video_layers.draw(image, stationary_now, slowdown_contour)
                draw_movement(self.video_layers, image, self.count_lines, stationary_now)
                if slowdown_contour is not None and heat_opacity and self.video_layers.options["mode"] == "off":
                    self.slowdowns.overlay(image, heat_opacity)
                icon_alerts = [
                    *((alert, "stop") for alert in self.stationary_alerts.values()),
                    *((alert, self.crop_alert_style(alert.get("type"))[1])
                      for alert in self.line_wrong_way_alerts.values()),
                    *((alert, "warning") for alert in self.forbidden_zone_alerts.values()
                      if alert.get("type") == "ZONE INTERDITE"),
                ]
                icon_only_ids = {alert.get("track_id") for alert, _ in icon_alerts} - {None}
                annotation_mode = self.annotation_style.get()
                marker_hidden_ids = icon_only_ids | approach_guides.keys()
                visible = [i for i in range(len(tracked)) if tracked.tracker_id is None
                           or int(tracked.tracker_id[i]) not in marker_hidden_ids]
                visible_tracks = tracked[np.asarray(visible, dtype=int)]
                if visible_tracks.tracker_id is not None and self.show_traces.get():
                    image = self.trace_annotator.annotate(scene=image, detections=visible_tracks)
                if (self.marker_glow_enabled and self.marker_glow_percent > 0
                        and annotation_mode in {"Actuelle", "Boîtes", "Boîtes arrondies"}
                        and tracked.class_id is not None):
                    rounded = annotation_mode == "Boîtes arrondies"
                    origins = {index: origin for origin, indices in annotation_indices.items() for index in indices}
                    for index in visible:
                        name = canonical_class_name(predictions.names[int(tracked.class_id[index])])
                        origin = origins.get(index)
                        color = COLORS[origin] if origin and not (name == "person" and annotation_mode == "Actuelle") else (
                            self.class_annotation_colors.get(name, TRAFFIC_GREEN)
                        )
                        self.draw_marker_glow(image, tracked.xyxy[index], color, rounded=rounded)
                if annotation_mode == "Actuelle" and tracked.class_id is not None:
                    vehicle_indices = []
                    for index in visible:
                        name = canonical_class_name(predictions.names[int(tracked.class_id[index])])
                        if name == "person":
                            self.draw_person_corners(image, tracked.xyxy[index])
                        else:
                            vehicle_indices.append(index)
                    visible = vehicle_indices
                visible_tracks = tracked[np.asarray(visible, dtype=int)]
                visible_positions = {index: position for position, index in enumerate(visible)}
                visible_unknown = [visible_positions[i] for i in unknown_indices if i in visible_positions]
                visible_origins = {
                    origin: [visible_positions[i] for i in indices if i in visible_positions]
                    for origin, indices in annotation_indices.items()
                }
                if annotation_mode != "Aucun":
                    if annotation_mode == "Icônes":
                        class_names = [
                            canonical_class_name(predictions.names[int(class_id)])
                            for class_id in visible_tracks.class_id
                        ] if visible_tracks.class_id is not None else []
                        indices = [i for i, name in enumerate(class_names)
                                   if name in {"car", "truck", "motorcycle", "person", "bus"}]
                        if indices:
                            image = self.class_icons.annotate(
                                image, visible_tracks[np.asarray(indices, dtype=int)],
                                [class_names[i] for i in indices], keep_visible=True,
                            )
                    elif annotation_mode == "Triangles":
                        if not self.zones_enabled:
                            if getattr(self, "per_class_no_zone_annotations", False):
                                class_names = visible_tracks.data.get("class_name")
                                if class_names is None and visible_tracks.class_id is not None:
                                    class_names = [predictions.names[int(class_id)] for class_id in visible_tracks.class_id]
                                class_names = list(class_names) if class_names is not None else []
                                for class_name, annotator in self.no_zone_class_triangle_annotators.items():
                                    indices = [i for i, raw_name in enumerate(class_names)
                                               if str(raw_name).lower().strip() == class_name]
                                    if indices:
                                        image = annotator.annotate(scene=image, detections=visible_tracks[np.asarray(indices, dtype=int)])
                            else:
                                image = self.triangle_annotator.annotate(scene=image, detections=visible_tracks)
                        else:
                            # En mode zoné, les triangles gardent leur couleur par classe.
                            class_names = visible_tracks.data.get("class_name")
                            groups = {"person": [], "motorcycle": [], "truck": [], "bus": [], "vehicle": []}
                            for idx in visible_unknown:
                                if class_names is not None:
                                    raw_name = str(class_names[idx])
                                elif visible_tracks.class_id is not None:
                                    raw_name = str(predictions.names[int(visible_tracks.class_id[idx])])
                                else:
                                    raw_name = ""
                                normalized = canonical_class_name(raw_name)
                                if normalized == "person":
                                    groups["person"].append(idx)
                                elif normalized in {"truck", "bus"}:
                                    groups[normalized].append(idx)
                                elif normalized == "motorcycle":
                                    groups["motorcycle"].append(idx)
                                else:
                                    groups["vehicle"].append(idx)
                            for group, indices in groups.items():
                                if indices:
                                    image = (getattr(self, "no_zone_class_triangle_annotators", {}).get(group) or self.triangle_class_annotators.get(group, self.triangle_class_annotators["vehicle"])).annotate(
                                        scene=image,
                                        detections=visible_tracks[np.asarray(indices, dtype=int)],
                                    )
                    elif annotation_mode in self.box_annotators:
                        if not self.zones_enabled:
                            if getattr(self, "per_class_no_zone_annotations", False):
                                class_names = visible_tracks.data.get("class_name")
                                if class_names is None and visible_tracks.class_id is not None:
                                    class_names = [predictions.names[int(class_id)] for class_id in visible_tracks.class_id]
                                class_names = list(class_names) if class_names is not None else []
                                for name, annotator in self.no_zone_class_box_annotators[annotation_mode].items():
                                    indices = [i for i, raw_name in enumerate(class_names)
                                               if canonical_class_name(raw_name) == name]
                                    if indices:
                                        image = annotator.annotate(scene=image, detections=visible_tracks[np.asarray(indices, dtype=int)])
                            else:
                                image = self.no_zone_box_annotators[annotation_mode].annotate(
                                    scene=image, detections=visible_tracks
                                )
                        else:
                            class_names = visible_tracks.data.get("class_name")
                            if class_names is None and visible_tracks.class_id is not None:
                                class_names = [predictions.names[int(class_id)] for class_id in visible_tracks.class_id]
                            class_names = list(class_names) if class_names is not None else []
                            for name, annotator in self.box_annotators[annotation_mode].items():
                                indices = [
                                    idx for idx in visible_unknown
                                    if canonical_class_name(class_names[idx]) == name
                                ]
                                if indices:
                                    image = annotator.annotate(
                                        scene=image,
                                        detections=visible_tracks[np.asarray(indices, dtype=int)],
                                    )
                    elif annotation_mode == "Carte de chaleur":
                        vehicle_mask = np.asarray([
                            canonical_class_name(predictions.names[int(class_id)]) in VEHICLES
                            for class_id in visible_tracks.class_id
                        ], dtype=bool) if visible_tracks.class_id is not None else np.zeros(len(visible_tracks), dtype=bool)
                        image = self.heat_map_annotator.annotate(scene=image, detections=visible_tracks[vehicle_mask])
                    else:
                        if not self.zones_enabled:
                            if getattr(self, "per_class_no_zone_annotations", False):
                                class_names = visible_tracks.data.get("class_name")
                                if class_names is None and visible_tracks.class_id is not None:
                                    class_names = [predictions.names[int(class_id)] for class_id in visible_tracks.class_id]
                                class_names = list(class_names) if class_names is not None else []
                                for name, annotator in self.no_zone_class_corner_annotators.items():
                                    indices = [i for i, raw_name in enumerate(class_names)
                                               if str(raw_name).lower().strip() == name]
                                    if indices:
                                        image = annotator.annotate(scene=image, detections=visible_tracks[np.asarray(indices, dtype=int)])
                            else:
                                image = self.unknown_corner_annotator.annotate(
                                    scene=image, detections=visible_tracks
                                )
                        else:
                            if visible_unknown:
                                image = self.unknown_corner_annotator.annotate(
                                    scene=image, detections=visible_tracks[np.asarray(visible_unknown, dtype=int)]
                                )
                    if self.zones_enabled and annotation_mode not in {"Carte de chaleur", "Icônes"}:
                        for origin, indices in visible_origins.items():
                            if indices:
                                styles = self.origin_annotators[origin]
                                image = styles.get(annotation_mode, styles["Actuelle"]).annotate(
                                    scene=image, detections=visible_tracks[np.asarray(indices, dtype=int)]
                                )
                for name, counter in self.line_counters.items():
                    self.draw_line_counts(image, name, counter)
                # Étiquette centrée dans chaque détection, avec sa classe et son score.
                class_names = tracked.data.get("class_name")
                if class_names is None and tracked.class_id is not None:
                    class_names = [predictions.names[int(class_id)] for class_id in tracked.class_id]
                class_names = list(class_names) if class_names is not None else []
                detection_labels = []
                for detection_index, box in enumerate(tracked.xyxy):
                    if class_names is not None:
                        class_name = str(class_names[detection_index])
                    elif tracked.class_id is not None:
                        class_name = str(predictions.names[int(tracked.class_id[detection_index])])
                    else:
                        class_name = ""
                    class_name = canonical_class_name(class_name)
                    if class_name not in DETECTABLE_CLASSES or (annotation_mode == "Carte de chaleur" and class_name not in VEHICLES):
                        detection_labels.append("")
                        continue
                    if tracked.tracker_id is not None and int(tracked.tracker_id[detection_index]) in marker_hidden_ids:
                        detection_labels.append("")
                        continue
                    display_name = {
                        "person": "men",
                        "truck": "camion",
                        "motorcycle": "moto",
                        "motorbike": "moto",
                        "bike": "moto",
                    }.get(class_name, class_name)
                    if (
                        self.show_speed_labels.get()
                        and class_name in VEHICLES
                        and self.speed_transform is not None
                        and tracked.tracker_id is not None
                    ):
                        speed = self.track_speeds.get(int(tracked.tracker_id[detection_index]))
                        if speed is not None and speed[1] == "km/h":
                            prefix = "~" if self.speed_calibration.get("approximate", False) else ""
                            self.draw_class_badge(image, box, f"{prefix}{speed[0]:.1f} km/h", class_name, speed=True)
                    detection_labels.append(display_name)

                if self.show_detection_labels.get():
                    for index, label in enumerate(detection_labels):
                        if label:
                            self.draw_class_badge(image, tracked.xyxy[index], label, canonical_class_name(class_names[index]))

                approach_labels = []
                label_ratio = self.label_size_percent / 100
                icon_size = max(1, round(self.traffic_icons.size * label_ratio))
                padding = max(2, round(4 * label_ratio))
                thickness = max(1, round(2 * label_ratio))
                for track_id, (anchor, boundary, _, distance_m, box) in sorted(
                    approach_guides.items(), key=lambda item: item[1][3] if item[1][3] is not None else math.inf
                ):
                    if track_id in icon_only_ids:
                        continue
                    color = (40, 45, 245)
                    start, end = (tuple(round(float(value)) for value in point) for point in (anchor, boundary))
                    cv2.line(image, start, end, color, 2, cv2.LINE_AA)
                    cv2.circle(image, end, 4, color, -1, cv2.LINE_AA)
                    image = self.traffic_icons.annotate(
                        image, sv.Detections(xyxy=np.asarray([box], dtype=float)),
                        ["warning"], keep_visible=True, size=icon_size,
                    )
                    if distance_m is None:
                        continue
                    label = f"~{distance_m:.1f} m"
                    font = cv2.FONT_HERSHEY_SIMPLEX
                    scale = 0.60 * label_ratio
                    (width, height), baseline = cv2.getTextSize(label, font, scale, thickness)
                    frame_height, frame_width = image.shape[:2]
                    head_x = round((box[0] + box[2]) / 2)
                    icon_left = max(0, min(frame_width - icon_size, head_x - icon_size // 2))
                    icon_top = max(0, min(frame_height - icon_size, round(box[1]) - icon_size))
                    x = icon_left + icon_size + 2 * padding
                    if x + width + 4 > frame_width:
                        x = icon_left - width - 2 * padding
                    x = max(padding, min(frame_width - width - padding - 1, x))
                    origin_y = icon_top + (icon_size + height - baseline) // 2
                    spacing = height + baseline + 8
                    for offset in (0, -spacing, spacing):
                        y = max(height + padding, min(frame_height - baseline - padding - 1, origin_y + offset))
                        left, top, right, bottom = x - padding, y - height - padding, x + width + padding, y + baseline + padding
                        if any(left < r and right > l and top < b and bottom > t for l, t, r, b in approach_labels):
                            continue
                        approach_labels.append((left, top, right, bottom))
                        self.draw_badge_background(image, left, top, right, bottom, max(1, round(5 * label_ratio)), (59, 212, 255))
                        cv2.putText(image, label, (x, y), font, scale, (0, 0, 0), thickness, cv2.LINE_AA)
                        break
                for alert, icon_key in icon_alerts:
                    alert_box = np.asarray([alert["box"]], dtype=float)
                    image = self.traffic_icons.annotate(
                        image, sv.Detections(xyxy=alert_box), [icon_key], keep_visible=True
                    )
                    if icon_key in {"stop", "warning"}:
                        x1, y1, x2, y2 = map(int, alert["box"])
                        self.draw_stop_duration(image, (x1 + x2) // 2, y1, float(alert["seconds"]))
                for event in self.zone_wait_alerts.values():
                    x1, y1, x2, y2 = event["box"]
                    wait_box = np.asarray([[x1, y1, x2, y2]], dtype=float)
                    if event["track_id"] in icon_only_ids:
                        wait_box[:, [0, 2]] += self.traffic_icons.size + 4
                    image = self.traffic_icons.annotate(image, sv.Detections(xyxy=wait_box), ["wait"], keep_visible=True)
                    self.draw_stop_duration(image, int((wait_box[0, 0]+wait_box[0, 2])/2), int(y1), event["seconds"])
                current_events = self.active_object_alerts()
                for alert in current_events:
                    event_key = str(alert.get("event_key", ""))
                    if event_key and event_key not in self.event_snapshots:
                        snapshot = self.render_zones(image.copy())
                        self.event_snapshots[event_key] = snapshot
                        evidence_dir = Path(os.environ.get("TRICOLOR_EXPORT_DIR", "/data/outputs")) / "alertes"
                        safe_key = "".join(char if char.isalnum() or char in "-_" else "_" for char in event_key)[:90]
                        event_stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                        evidence_path = evidence_dir / f"{Path(str(self.source or 'camera')).stem[:48]}_{event_stamp}_{safe_key}.jpg"
                        try:
                            evidence_dir.mkdir(parents=True, exist_ok=True)
                            if cv2.imwrite(str(evidence_path), snapshot, [cv2.IMWRITE_JPEG_QUALITY, 90]):
                                self.event_snapshot_files[event_key] = evidence_path.name
                                alert["image_file"] = evidence_path.name
                                alert["image_url"] = f"/api/evidence/{quote(evidence_path.name)}"
                                clip_path = evidence_path.with_suffix(".mp4")
                                self.clip_pending[clip_path] = (clip_slot - 80, clip_slot + 80)
                                alert["video_url"] = f"/api/evidence/{quote(clip_path.name)}"
                        except OSError:
                            LOGGER.exception("Impossible de sauvegarder la preuve image de l’alerte")
                        if len(self.event_snapshots) > 120:
                            oldest = next(iter(self.event_snapshots))
                            self.event_snapshots.pop(oldest, None)
                            self.event_snapshot_files.pop(oldest, None)
                    if event_key and event_key not in self.report_event_keys:
                        self.report_event_keys.add(event_key)
                        self.report_event_history.append({
                            **alert, "video_seconds": (self.index - 1) / max(self.fps, 1)
                            if not self.is_live_source() else None,
                        })
                        self.journal_event("alert", dict(alert))
                    track_id = alert.get("track_id")
                    if getattr(self, "journal_session", None) and event_key and track_id is not None and event_key not in self.journal_plate_reads:
                        plate_label = self.plate_ocr.label(int(track_id))
                        if plate_label.startswith("Plaque : "):
                            self.journal_plate_reads.add(event_key)
                            self.journal_event("plate_read", {"event_key": event_key, "track_id": int(track_id),
                                                              "ocr_text": plate_label.removeprefix("Plaque : "),
                                                              "image_file": self.event_snapshot_files.get(event_key)})
                for class_id in tracked.class_id if tracked.class_id is not None else []:
                    class_name = str(predictions.names[int(class_id)]).lower().strip()
                    class_name = {"camion": "truck", "motorbike": "motorcycle", "moto": "motorcycle", "bike": "motorcycle", "men": "person"}.get(class_name, class_name)
                    self.report_class_frames[class_name] = self.report_class_frames.get(class_name, 0) + 1
                    minute = int(max(0, self.index - 1) / max(self.fps, 1) // 60) * 60
                    counts = self.report_class_minutes.setdefault(minute, {})
                    counts[class_name] = counts.get(class_name, 0) + 1
                self.report_object_peak = max(self.report_object_peak, int(len(tracked)))
                for zone_name, metric in self.custom_zone_metrics.items():
                    self.report_zone_max[zone_name] = max(self.report_zone_max.get(zone_name, 0), int(metric.vehicle_count))
                if self.stationary_alerts and telegram_source_frame is not None:
                    self.last_stop_source_frame = telegram_source_frame
                    self.last_stop_annotated_frame = image.copy()
                    self.last_stop_alerts = {
                        track_id: dict(alert) for track_id, alert in self.stationary_alerts.items()
                    }
                    self.last_stop_capture_monotonic = time.monotonic()
                if telegram_due and telegram_source_frame is not None:
                    self.enqueue_telegram_alerts(image, telegram_source_frame, telegram_due)
                image = self.add_object_crops(image, crop_source, tracked, class_names, current_events)
                if sample_clip:
                    height, width = image.shape[:2]
                    scale = min(1.0, 1280 / max(width, height))
                    size = (max(2, int(width * scale) // 2 * 2), max(2, int(height * scale) // 2 * 2))
                    frame = cv2.resize(self.render_zones(image.copy()), size, interpolation=cv2.INTER_AREA)
                    encoded, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
                    if encoded:
                        if self.clip_frames:
                            previous = self.clip_frames[-1][1]
                            for missing in range(max(self.clip_slot + 1, clip_slot - 160), clip_slot):
                                self.finish_alert_clips(missing)
                                self.clip_frames.append((missing, previous))
                        self.finish_alert_clips(clip_slot)
                        self.clip_frames.append((clip_slot, jpeg.tobytes()))
                        self.clip_slot = clip_slot
            for direction in DIRECTIONS:
                values = waits[direction]
                self.zone_metrics[direction].average_wait_seconds = sum(values) / len(values) if values else 0.0
            for name, values in custom_waits.items():
                self.custom_zone_metrics[name].average_wait_seconds = sum(values) / len(values) if values else 0.0
            if should_render:
                self.frame = image
            if self.writer is not None:
                self.writer.write(self.render_zones(image.copy()))
            if time.monotonic() - getattr(self, "journal_last_flush", time.monotonic()) >= 2:
                self.flush_journal()
                self.journal_last_flush = time.monotonic()
            elapsed = max(time.perf_counter() - tick_started, 1e-6)
            self.processing_fps = 1.0 / elapsed
            self.report_fps_sum += self.processing_fps
            self.report_fps_samples += 1
            self.report_fps_max = max(self.report_fps_max, self.processing_fps)
            self.perf_history.append(self.processing_fps)
            if self.index % 12 == 0:
                try:
                    self.gpu_util = int(torch.cuda.utilization())
                except Exception:
                    self.gpu_util = 0
            if should_render:
                average_fps = sum(self.perf_history) / len(self.perf_history)
                self.performance_status.set(f"{average_fps:.1f} FPS")
                self.gpu_status.set(f"GPU · {self.gpu_util}%")
                self.dashboard()
                self.draw()
                self.status.set(f"{Path(self.source).name} | {now:.1f} s | {len(tracked)} véhicules")
                publish_map_snapshot = getattr(self, "_publish_map_snapshot", None)
                if publish_map_snapshot is not None:
                    publish_map_snapshot()
        except Exception as exc:
            self.pause()
            self.report_error("Traitement", exc)
            return
        self.tick_job = self.after(1,self.tick)

    def dashboard(self):
        self.update_line_dashboard()
        if hasattr(self, "speed_metrics_var"):
            current_speeds = [value for value, unit in self.track_speeds.values() if unit == "km/h"]
            if current_speeds and self.show_speed_labels.get():
                self.speed_metrics_var.set(
                    f"Vitesses calculées : {len(current_speeds)} véhicule(s) · "
                    f"moyenne {sum(current_speeds) / len(current_speeds):.1f} km/h · "
                    f"max {max(current_speeds):.1f} km/h"
                )
            elif self.show_speed_labels.get() and self.speed_transform is not None:
                self.speed_metrics_var.set("Vitesses calculées : en attente du suivi des véhicules…")
            else:
                self.speed_metrics_var.set("Vitesses calculées : désactivées ou calibrage requis")
        config = self.safe_control_values()
        if not self.zones_enabled:
            for d in DIRECTIONS:
                self.cards[d].configure(text="Zones désactivées · aucune métrique", text_color="#94a3b8")
            for chart in (self.activity_chart, self.wait_chart, self.traversal_chart):
                chart.delete("all")
                chart.create_text(162, 55, text="Sans zones", fill="#64748b", font=("Segoe UI", 11, "bold"))
            self.crossed_label.configure(text="Véhicules ayant traversé : désactivé")
            self.traversal_label.configure(text="Temps moyen de traversée : désactivé")
            self.congestion_status.set("Zones désactivées : traitement vidéo uniquement")
            self.congestion_label.configure(text_color="#94a3b8")
            for entry in self.config_entries:
                entry.configure(state="disabled")
            return
        for entry in self.config_entries:
            entry.configure(state="normal")
        alerts = []
        self.average_traversal_seconds = (
            sum(self.traversal_history) / len(self.traversal_history)
            if self.traversal_history else 0.0
        )
        if self.custom_zone_metrics:
            for card_key, (name, metrics) in zip(DIRECTIONS, self.custom_zone_metrics.items()):
                self.card_titles[card_key].configure(text=name)
                zone_capacity = max(1, self.zone_vehicle_thresholds.get(name, config.max_vehicles))
                load = max(metrics.vehicle_count / zone_capacity, metrics.max_dwell_seconds / max(1.0, config.max_wait))
                classes = ", ".join(sorted(self.custom_zone_class_filters.get(name, set()))) or "toutes"
                self.cards[card_key].configure(
                    text=f"Présents : {metrics.vehicle_count} / {zone_capacity}\nTemps maximal : {metrics.max_dwell_seconds:.1f} s\nClasses : {classes}",
                    text_color="#fca5a5" if load > 1 else "#fcd34d" if load >= 0.8 else "#d1fae5",
                )
            for card_key in list(DIRECTIONS)[len(self.custom_zone_metrics):]:
                self.card_titles[card_key].configure(text="Zone libre")
                self.cards[card_key].configure(text="—", text_color="#64748b")
            alerts = [name for name, metrics in self.custom_zone_metrics.items() if metrics.vehicle_count > self.zone_vehicle_thresholds.get(name, config.max_vehicles) or metrics.max_dwell_seconds >= config.max_wait]
        for d in DIRECTIONS:
            if self.custom_zone_metrics:
                continue
            self.card_titles[d].configure(text=f"Voie {d}")
            metrics = self.zone_metrics[d]
            unique = set().union(*(self.routes[(d,other)] for other in DIRECTIONS))
            metrics.exited_vehicles = len(unique)
            self.cards[d].configure(
                text=f"Présents : {metrics.vehicle_count}\nAttente moyenne : {metrics.average_wait_seconds:.1f} s\nSortis : {metrics.exited_vehicles}"
            )
            load = max(metrics.vehicle_count / max(1, config.max_vehicles), metrics.average_wait_seconds / max(1.0, config.max_wait))
            self.cards[d].configure(text_color="#fca5a5" if load >= 1 else "#fcd34d" if load >= 0.8 else "#d1fae5")
            for dest in DIRECTIONS: self.cells[(d,dest)].configure(text=str(len(self.routes[(d,dest)])))
            if metrics.vehicle_count >= config.max_vehicles or metrics.average_wait_seconds >= config.max_wait:
                alerts.append(d)
        if alerts:
            self.congestion_status.set("Seuil dépassé : " + ", ".join(alerts))
            self.congestion_label.configure(text_color="#f87171")
        else:
            self.congestion_status.set("État des zones : normal")
            self.congestion_label.configure(text_color="#86efac")
        self.draw_activity_chart()
        self.draw_wait_chart()
        self.crossed_label.configure(text=f"Véhicules ayant traversé le carrefour : {self.total_crossed_vehicles}")

    def update_line_dashboard(self):
        for name, counter in self.line_counters.items():
            metrics = LineMetrics(
                name=name,
                incoming=self.class_counts(counter.in_count_per_class),
                outgoing=self.class_counts(counter.out_count_per_class),
            )
            card = self.line_cards.get(name)
            if card is None:
                card = ctk.CTkFrame(self.line_dashboard, fg_color=UI["surface"], corner_radius=8)
                card.pack(fill="x", padx=8, pady=3)
                title = ctk.CTkLabel(card, text=metrics.name, font=("Segoe UI", 12, "bold"), anchor="w")
                title.pack(fill="x", padx=9, pady=(6, 0))
                values = ctk.CTkLabel(card, text="", font=("Segoe UI", 11), justify="left", anchor="w")
                values.pack(fill="x", padx=9, pady=(0, 6))
                self.line_cards[name] = (card, values)
            _, values = self.line_cards[name]
            incoming = " · ".join(f"{key} {value}" for key, value in metrics.incoming.items()) or "aucun"
            outgoing = " · ".join(f"{key} {value}" for key, value in metrics.outgoing.items()) or "aucun"
            expected = self.count_line_directions.get(name, "in")
            normal, reverse = (incoming, outgoing) if expected == "in" else (outgoing, incoming)
            violations = sum(1 for alert in self.line_wrong_way_alerts.values() if alert.get("line") == name)
            alert_status = f"Sens inverse actif · {violations} alerte(s)" if name in self.wrong_way_lines else "Sens inverse désactivé"
            values.configure(
                text=f"Sens normal ({expected.upper()}) : {normal}\nSens opposé : {reverse}\n{alert_status}"
            )

    def class_counts(self, counts):
        names = getattr(self.model, "names", {}) if self.model is not None else {}
        output = {}
        for class_id, count in counts.items():
            class_name = names.get(class_id, str(class_id))
            aliases = {"motorbike": "motorcycle", "bike": "motorcycle", "men": "person"}
            class_name = aliases.get(str(class_name).lower(), str(class_name).lower())
            if count:
                output[class_name] = int(count)
        return output
        self.traversal_label.configure(text=f"Temps moyen de traversée : {self.average_traversal_seconds:.1f} s")
        self.draw_traversal_chart()
        self.draw_performance_chart()

    def draw_traversal_chart(self):
        chart = self.traversal_chart
        chart.delete("all")
        values = list(self.traversal_history)
        chart.create_text(8, 10, anchor="w", text=f"Dernières traversées · moyenne {self.average_traversal_seconds:.1f}s", fill="#bbf7d0", font=("Segoe UI", 9, "bold"))
        if not values:
            chart.create_text(162, 60, text="Aucune traversée enregistrée", fill="#64748b", font=("Segoe UI", 9))
            return
        maximum = max(1.0, max(values))
        points = []
        for index, value in enumerate(values):
            x = 8 + index * (309 / max(1, len(values) - 1))
            y = 88 - (value / maximum) * 65
            points.extend((x, y))
        if len(points) >= 4:
            chart.create_line(*points, fill=UI["green_light"], width=2, smooth=True)
        chart.create_text(313, 96, anchor="e", text=f"max {maximum:.1f}s", fill="#94a3b8", font=("Segoe UI", 8))

    def draw_activity_chart(self):
        chart = self.activity_chart
        chart.delete("all")
        width, height = 325, 110
        config = self.safe_control_values()
        items = list(self.custom_zone_metrics.items()) if self.custom_zone_metrics else [(d, self.zone_metrics[d]) for d in DIRECTIONS]
        thresholds = [
            max(1, self.zone_vehicle_thresholds.get(name, config.max_vehicles)) if self.custom_zone_metrics else config.max_vehicles
            for name, _ in items
        ]
        maximum = max(1, *thresholds, *(m.vehicle_count for _, m in items))
        bar_width = 48
        for index, (name, metrics) in enumerate(items[:4]):
            threshold = thresholds[index]
            x1 = 20 + index * 76
            bar_height = int(70 * metrics.vehicle_count / maximum)
            load = max(metrics.vehicle_count / max(1, threshold), metrics.average_wait_seconds / max(1.0, config.max_wait))
            color = "#ef4444" if load > 1 else "#f59e0b" if load >= 0.8 else UI["green"]
            threshold_y = 86 - int(70 * threshold / maximum)
            chart.create_line(x1, threshold_y, x1 + bar_width, threshold_y, fill="#fca5a5", dash=(3, 2))
            chart.create_rectangle(x1, 86 - bar_height, x1 + bar_width, 86, fill=color, outline="")
            chart.create_text(x1 + bar_width / 2, 96, text=name[:9], fill=UI["green_light"], font=("Segoe UI", 8, "bold"))
            chart.create_text(x1 + bar_width / 2, max(10, 80 - bar_height), text=f"{metrics.vehicle_count}/{threshold}", fill="#f8fafc", font=("Segoe UI", 9, "bold"))

    def draw_performance_chart(self):
        chart = self.performance_chart
        chart.delete("all")
        values = list(self.perf_history)
        chart.create_text(8, 10, anchor="w", text=f"FPS {self.processing_fps:.1f}    GPU {self.gpu_util}%", fill="#bbf7d0", font=("Segoe UI", 10, "bold"))
        if len(values) < 2:
            return
        maximum = max(1.0, max(values))
        points = []
        for index, value in enumerate(values):
            x = 8 + index * (309 / max(1, len(values) - 1))
            y = 76 - (value / maximum) * 48
            points.extend((x, y))
        chart.create_line(*points, fill=UI["green_light"], width=2, smooth=True)

    def draw_wait_chart(self):
        chart = self.wait_chart
        chart.delete("all")
        config = self.safe_control_values()
        threshold = config.max_wait
        items = list(self.custom_zone_metrics.items()) if self.custom_zone_metrics else [(d, self.zone_metrics[d]) for d in DIRECTIONS]
        maximum = max(1.0, threshold, *((m.max_dwell_seconds if self.custom_zone_metrics else m.average_wait_seconds) for _, m in items))
        threshold_y = 86 - int(70 * threshold / maximum)
        chart.create_line(8, threshold_y, 317, threshold_y, fill="#ef4444", dash=(4, 3))
        chart.create_text(313, max(7, threshold_y - 6), anchor="e", text=f"max {threshold:g}s", fill="#fca5a5", font=("Segoe UI", 8))
        bar_width = 48
        for index, (name, metrics) in enumerate(items[:4]):
            x1 = 20 + index * 76
            value = metrics.max_dwell_seconds if self.custom_zone_metrics else metrics.average_wait_seconds
            bar_height = int(70 * value / maximum)
            load = max(value / max(1.0, threshold), metrics.vehicle_count / max(1, config.max_vehicles))
            color = "#ef4444" if load >= 1 else "#f59e0b" if load >= 0.8 else UI["green"]
            chart.create_rectangle(x1, 86 - bar_height, x1 + bar_width, 86, fill=color, outline="")
            chart.create_text(x1 + bar_width / 2, 96, text=name[:9], fill=UI["green_light"], font=("Segoe UI", 8, "bold"))
            label_y = max(10, 80 - bar_height)
            chart.create_text(x1 + bar_width / 2, label_y, text=f"{value:.1f}s", fill="#f8fafc", font=("Segoe UI", 9, "bold"))
            if metrics.vehicle_count == 0:
                chart.create_text(x1 + bar_width / 2, 52, text="aucun", fill="#64748b", font=("Segoe UI", 8))

    def draw(self):
        self.canvas.delete("all")
        if self.frame is None:
            self.canvas.create_text(200,150,text="Ouvrir une vidéo pour commencer",fill="white")
            return
        image = self.render_zones(self.frame.copy())

        scale,ox,oy = self.transform()
        h,w = image.shape[:2]
        pil = Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB)).resize((max(1,int(w*scale)),max(1,int(h*scale))),Image.Resampling.BILINEAR)
        self.photo = ImageTk.PhotoImage(pil)
        self.canvas.create_image(ox,oy,anchor="nw",image=self.photo)
        if self.draft:
            pixels = [(x*scale+ox,y*scale+oy) for x,y in self.draft]
            draft_color = self._accent_hex() if hasattr(self, "_accent_hex") else COLORS[self.direction.get()]
            for x,y in pixels: self.canvas.create_oval(x-4,y-4,x+4,y+4,fill=draft_color,outline="white")
            if len(pixels) > 1: self.canvas.create_line(*[v for point in pixels for v in point],fill=draft_color,width=3)
            if self.custom_zone_mode.get() and pixels:
                # Affiche le nom automatique dès le premier sommet, comme
                # L1/L2 pour les lignes, afin d'identifier le polygone en cours.
                label = self.custom_zone_name.get().strip() or self.next_drawing_name("Zone", self.custom_zones)
                first_x, first_y = pixels[0]
                self.canvas.create_text(
                    first_x + 8, first_y - 12, anchor="sw", text=label,
                    fill=draft_color, font=("Segoe UI", 11, "bold"),
                )
        if self.speed_calibration_points:
            speed_pixels = [(x * scale + ox, y * scale + oy) for x, y in self.speed_calibration_points]
            for index, (x, y) in enumerate(speed_pixels, 1):
                self.canvas.create_oval(x - 6, y - 6, x + 6, y + 6, fill="#ff1f2d", outline="white", width=2)
                self.canvas.create_text(x + 9, y - 10, anchor="sw", text=str(index), fill="white", font=("Segoe UI", 10, "bold"))
            if len(speed_pixels) > 1:
                self.canvas.create_line(*[coordinate for point in speed_pixels for coordinate in point], fill="#ff1f2d", width=2)

    def zone_distance_meters(self, anchor, polygon: np.ndarray) -> float | None:
        if self.speed_transform is None:
            return None
        points = np.vstack([anchor, polygon]).astype(np.float32).reshape(-1, 1, 2)
        projected = cv2.perspectiveTransform(points, self.speed_transform).reshape(-1, 2)
        if not np.isfinite(projected).all():
            return None
        _, distance = self.distance_to_zone(tuple(projected[0]), projected[1:])
        return round(distance, 2)

    @staticmethod
    def distance_to_zone(anchor: tuple[float, float], polygon: np.ndarray) -> tuple[np.ndarray, float]:
        edges = np.roll(polygon, -1, axis=0) - polygon
        offsets = np.asarray(anchor, dtype=float) - polygon
        lengths_squared = np.einsum("ij,ij->i", edges, edges)
        position = np.divide(np.einsum("ij,ij->i", offsets, edges), lengths_squared,
                             out=np.zeros(len(edges)), where=lengths_squared > 0)
        projections = polygon + np.clip(position, 0, 1)[:, None] * edges
        distances = np.linalg.norm(projections - anchor, axis=1)
        nearest = int(np.argmin(distances))
        return projections[nearest], float(distances[nearest])

    @staticmethod
    def draw_stop_duration(image: np.ndarray, center_x: int, top: int, seconds: float, *, prefix: str = "") -> None:
        label = f"{prefix}{seconds:.1f} s"
        font = cv2.FONT_HERSHEY_SIMPLEX
        (width, height), baseline = cv2.getTextSize(label, font, .55, 2)
        x = max(2, min(image.shape[1] - width - 5, center_x + 19))
        y = max(height + 4, min(image.shape[0] - baseline - 5, top - 7))
        cv2.rectangle(image, (x - 2, y - height - 3), (x + width + 3, y + baseline + 2), (20, 20, 190), -1)
        cv2.putText(image, label, (x, y), font, .55, (255, 255, 255), 2, cv2.LINE_AA)

    def draw_marker_glow(self, image: np.ndarray, box: np.ndarray, color_hex: str, *, rounded: bool) -> None:
        height, width = image.shape[:2]
        x1, y1, x2, y2 = map(int, box)
        left, top, right, bottom = max(0, x1), max(0, y1), min(width, x2), min(height, y2)
        w, h = right - left, bottom - top
        if min(w, h) < 5:
            return
        mask = np.zeros((h + 2, w + 2), dtype=np.uint8)
        radius = min(12, min(w, h) // 5) if rounded else 0
        if radius:
            cv2.rectangle(mask, (1 + radius, 1), (w - radius, h), 255, -1)
            cv2.rectangle(mask, (1, 1 + radius), (w, h - radius), 255, -1)
            for x in (1 + radius, w - radius):
                for y in (1 + radius, h - radius):
                    cv2.circle(mask, (x, y), radius, 255, -1)
        else:
            mask[1:-1, 1:-1] = 255
        distance = cv2.distanceTransform(mask, cv2.DIST_L2, 3)[1:-1, 1:-1]
        depth = min(18.0, max(3.0, min(w, h) * 0.2))
        opacity = np.maximum(0.0, 1.0 - (distance - 0.9) / depth) ** 2
        opacity *= (mask[1:-1, 1:-1] != 0) * (0.68 * self.marker_glow_percent / 100)
        alpha = opacity[:, :, None]
        color = np.asarray([int(color_hex[i:i+2], 16) for i in (5, 3, 1)], dtype=np.float32)
        region = image[top:bottom, left:right]
        region[:] = region * (1.0 - alpha) + color * alpha

    def draw_person_corners(self, image: np.ndarray, box: np.ndarray) -> None:
        x1, y1, x2, y2 = map(float, box)
        w, h = x2 - x1, y2 - y1
        if w < 3 or h < 4:
            return
        ratio = self.marker_size_percent / 100
        horizontal = max(1, round(w * min(.33, .24 * ratio)))
        vertical = max(1, round(h * min(.28, .18 * ratio)))
        thickness = max(1, min(round(2 * ratio), round(w / 8)))
        color_hex = self.class_annotation_colors.get("person", "#3b82f6")
        color = tuple(int(color_hex[i:i + 2], 16) for i in (5, 3, 1))
        for x, y, dx, dy in ((x1,y1,1,1), (x2,y1,-1,1), (x1,y2,1,-1), (x2,y2,-1,-1)):
            corner = (round(x), round(y))
            cv2.line(image, corner, (round(x + dx * horizontal), round(y)), color, thickness, cv2.LINE_AA)
            cv2.line(image, corner, (round(x), round(y + dy * vertical)), color, thickness, cv2.LINE_AA)

    def draw_class_badge(self, image: np.ndarray, box: np.ndarray, label: str, class_name: str, *, speed: bool = False) -> None:
        font = cv2.FONT_HERSHEY_SIMPLEX
        ratio = self.label_size_percent / 100
        scale = min(0.72, max(0.44, image.shape[1] / 2300)) * ratio
        pad_x, pad_y = round(7 * ratio), round(4 * ratio)
        (text_w, text_h), baseline = cv2.getTextSize(label, font, scale, 1)
        width, height = text_w + 2 * pad_x, text_h + baseline + 2 * pad_y
        if width > image.shape[1] or height > image.shape[0]:
            return
        x = max(0, min(image.shape[1] - width, round((box[0] + box[2] - width) / 2)))
        y = max(0, min(image.shape[0] - height, round((box[1] + box[3] - height) / 2)))
        if speed:
            y = max(0, min(image.shape[0] - height, int(box[1]) - height - 3))
        right, bottom = x + width - 1, y + height - 1
        radius = min(round(6 * ratio), (height - 1) // 2)
        color_hex = self._accent_hex() if hasattr(self, "_accent_hex") else (
            TRAFFIC_RED if self.annotation_red.get() else TRAFFIC_GREEN
        )
        color_hex = TRAFFIC_GREEN if speed else self.class_annotation_colors.get(class_name, color_hex)
        badge_color = tuple(int(color_hex[index:index + 2], 16) for index in (5, 3, 1))
        self.draw_badge_background(image, x, y, right, bottom, radius, badge_color)
        cv2.putText(image, label, (x + pad_x, y + pad_y + text_h),
                    font, scale, (0, 0, 0), 1, cv2.LINE_AA)

    @staticmethod
    def draw_badge_background(image, left, top, right, bottom, radius, color):
        radius = min(radius, (right - left) // 2, (bottom - top) // 2)
        cv2.rectangle(image, (left + radius, top), (right - radius, bottom), color, -1)
        cv2.rectangle(image, (left, top + radius), (right, bottom - radius), color, -1)
        if radius > 0:
            for x in (left + radius, right - radius):
                for y in (top + radius, bottom - radius):
                    cv2.circle(image, (x, y), radius, color, -1, cv2.LINE_AA)

    def draw_count_line_endpoints(
        self, image: np.ndarray, start: tuple[int, int], end: tuple[int, int],
        color: tuple[int, int, int],
    ) -> None:
        radius = max(10, (self.count_line_stroke + 1) // 2 + 7)
        for center in (start, end):
            cv2.circle(image, center, radius, (255, 255, 255), -1, cv2.LINE_AA)
            cv2.circle(image, center, radius, color, 2, cv2.LINE_AA)

    def draw_line_counts(self, image, name, counter):
        start, end = np.asarray(self.count_lines[name], dtype=float)
        delta = end - start
        length = float(np.linalg.norm(delta))
        if length < 1:
            return
        # Supervision counts IN on the negative cross-product side.
        normal = np.array([delta[1], -delta[0]]) / length
        midpoint = (start + end) / 2
        color_hex = self._accent_hex() if hasattr(self, "_accent_hex") else TRAFFIC_GREEN
        color = tuple(int(color_hex[index:index + 2], 16) for index in (5, 3, 1))
        point = lambda xy: tuple(map(int, np.rint(xy)))
        cv2.line(image, point(start), point(end), color, self.count_line_stroke, cv2.LINE_AA)
        self.draw_count_line_endpoints(image, point(start), point(end), color)
        direction = 1 if self.count_line_directions.get(name, "in") == "in" else -1
        arrow_center = start + delta * 0.25
        cv2.arrowedLine(image, point(arrow_center - direction * normal * 12),
                        point(arrow_center + direction * normal * 12), color, 2, cv2.LINE_AA, tipLength=0.35)
        font = cv2.FONT_HERSHEY_SIMPLEX
        ratio = self.line_count_size_percent / 100
        styled = self.line_count_label_style
        scale = (min(0.72, max(0.44, image.shape[1] / 2300)) if styled
                 else min(0.78, max(0.45, image.shape[1] / 2200))) * ratio
        pad_x, pad_y = round((7 if styled else 4) * ratio), round(4 * ratio)
        thickness = self.line_count_thickness
        for sign, label in ((1, f"IN {counter.in_count}"), (-1, f"OUT {counter.out_count}")):
            (width, height), baseline = cv2.getTextSize(label, font, scale, thickness)
            half_w = width / 2 + pad_x
            half_h = (height + baseline) / 2 + pad_y
            gap = abs(normal[0]) * half_w + abs(normal[1]) * half_h + max(5, self.count_line_stroke / 2 + 2)
            x, y = midpoint + sign * gap * normal
            badge_width, badge_height = width + 2 * pad_x, height + baseline + 2 * pad_y
            left = max(0, min(image.shape[1] - badge_width, round(x - half_w)))
            top = max(0, min(image.shape[0] - badge_height, round(y - half_h)))
            self.draw_badge_background(image, left, top, left + badge_width - 1, top + badge_height - 1,
                                       round(6 * ratio) if styled else 0, color if styled else (250, 250, 250))
            cv2.putText(image, label, (left + pad_x, top + height + pad_y),
                        font, scale, (0, 0, 0) if styled else (15, 15, 15), thickness, cv2.LINE_AA)

    def render_zones(self, image):
        for name, points in self.custom_zones.items():
            if len(points) < 3:
                continue
            shape = np.asarray(points, np.int32)
            color = self.parking_outline_color(name) if name in self.parking_zones else (80, 230, 80)
            cv2.polylines(image, [shape], True, color, 3)
            x, y = map(int, np.mean(shape, axis=0))
            cv2.putText(image, name, (max(5, x - 30), max(22, y)), cv2.FONT_HERSHEY_SIMPLEX, 0.68, (80, 230, 80), 2, cv2.LINE_AA)
        for name, points in self.count_lines.items():
            start, end = np.asarray(points, dtype=int)
            color = tuple(int(TRAFFIC_GREEN[i:i + 2], 16) for i in (5, 3, 1))
            cv2.line(image, tuple(start), tuple(end), color, self.count_line_stroke, cv2.LINE_AA)
            self.draw_count_line_endpoints(image, tuple(start), tuple(end), color)
        for d in DIRECTIONS:
            for role in ("in","out"):
                points = self.zones[d][role]
                if len(points) < 3: continue
                shape = np.array(points,np.int32)
                overlay = image.copy()
                cv2.fillPoly(overlay,[shape],BGR[d])
                image = cv2.addWeighted(overlay,0.20 if role=="in" else 0.10,image,0.80 if role=="in" else 0.90,0)
                cv2.polylines(image,[shape],True,BGR[d],3)
                xy = np.mean(shape,axis=0).astype(int)
                cv2.putText(image,f"{d} {role.upper()}",(xy[0]-30,xy[1]),cv2.FONT_HERSHEY_SIMPLEX,0.7,BGR[d],2)
        return image

    def close(self):
        self.flush_journal("interrupted")
        self.plate_ocr.close()
        self.pause()
        self.telegram_worker_stop.set()
        self.stop_recording()
        if self.cap: self.cap.release()
        self.destroy()


if __name__ == "__main__":
    ctk.set_appearance_mode("dark")
    Demo().mainloop()

