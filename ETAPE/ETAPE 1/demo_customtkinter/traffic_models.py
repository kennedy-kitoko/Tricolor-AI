"""Validated configuration, geometry and reporting contracts."""
from __future__ import annotations

from pathlib import Path

import math
import json
import sqlite3
from contextlib import contextmanager
from functools import lru_cache
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

DIRECTIONS = ("N", "S", "E", "O")
NO_ZONES = "Sans zones"

AFRICAN_COUNTRY_CODES = dict(pair.split(":") for pair in (
    "DZA:DZ AGO:AO BEN:BJ BWA:BW BFA:BF BDI:BI CMR:CM CPV:CV CAF:CF TCD:TD "
    "COM:KM COG:CG COD:CD DJI:DJ EGY:EG GNQ:GQ ERI:ER SWZ:SZ ETH:ET GAB:GA "
    "GMB:GM GHA:GH GIN:GN GNB:GW CIV:CI KEN:KE LSO:LS LBR:LR LBY:LY MDG:MG "
    "MWI:MW MLI:ML MRT:MR MUS:MU MAR:MA MOZ:MZ NAM:NA NER:NE NGA:NG RWA:RW "
    "STP:ST SEN:SN SYC:SC SLE:SL SOM:SO ZAF:ZA SSD:SS SDN:SD TZA:TZ TGO:TG "
    "TUN:TN UGA:UG ZMB:ZM ZWE:ZW"
).split())


@lru_cache(maxsize=1)
def country_boundaries(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))["features"]


def point_in_ring(longitude: float, latitude: float, ring) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > latitude) != (y2 > latitude):
            if longitude < (x2 - x1) * (latitude - y1) / (y2 - y1) + x1:
                inside = not inside
    return inside


def camera_country_at(path: Path, latitude: float, longitude: float) -> str | None:
    if not path.is_file():
        return None
    for feature in country_boundaries(path):
        code = AFRICAN_COUNTRY_CODES.get(feature["id"])
        if not code:
            continue
        geometry = feature["geometry"]
        polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
        for exterior, *holes in polygons:
            if point_in_ring(longitude, latitude, exterior) and not any(
                point_in_ring(longitude, latitude, hole) for hole in holes
            ):
                return code
    return None


class CameraRecord(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    name: str = Field(min_length=1, max_length=80)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")


class CameraRepository:
    """Catalogue SQLite, avec import transactionnel du catalogue JSON existant."""

    def __init__(self, database: Path, legacy: Path):
        self.database = database
        self.legacy = legacy

    @contextmanager
    def connection(self):
        self.database.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database, timeout=10)
        try:
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute("""CREATE TABLE IF NOT EXISTS cameras (
                    id TEXT PRIMARY KEY, country TEXT, record_json TEXT NOT NULL)""")
                connection.execute("CREATE INDEX IF NOT EXISTS camera_country ON cameras(country)")
                connection.execute("CREATE TABLE IF NOT EXISTS catalog_migrations (name TEXT PRIMARY KEY)")
                imported = connection.execute(
                    "SELECT 1 FROM catalog_migrations WHERE name='cameras-json-v1'"
                ).fetchone()
                if not imported:
                    if self.legacy.is_file():
                        for row in json.loads(self.legacy.read_text(encoding="utf-8")):
                            self.write(connection, CameraRecord.model_validate(row))
                    connection.execute("INSERT INTO catalog_migrations VALUES ('cameras-json-v1')")
                assigned = connection.execute(
                    "SELECT 1 FROM catalog_migrations WHERE name='kinshasa-libreville-v1'"
                ).fetchone()
                if not assigned:
                    rows = connection.execute("SELECT record_json FROM cameras WHERE country IS NULL").fetchall()
                    for (record,) in rows:
                        camera = CameraRecord.model_validate_json(record)
                        if -4.36 <= camera.latitude <= -4.32 and 15.25 <= camera.longitude <= 15.33:
                            camera.country = "CD"
                        elif camera.id == "cam-1796987577855":
                            camera.country = "GA"
                        if camera.country:
                            self.write(connection, camera)
                    connection.execute("INSERT INTO catalog_migrations VALUES ('kinshasa-libreville-v1')")
                yield connection
        finally:
            connection.close()

    @staticmethod
    def write(connection, camera: CameraRecord):
        connection.execute("""INSERT INTO cameras VALUES (?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET country=excluded.country, record_json=excluded.record_json""",
            (camera.id, camera.country, camera.model_dump_json(exclude_none=True)))

    def list(self, country: str = ""):
        with self.connection() as connection:
            return [json.loads(row[0]) for row in connection.execute(
                "SELECT record_json FROM cameras WHERE ?='' OR country=? ORDER BY rowid", (country, country))]

    def save(self, record: dict):
        with self.connection() as connection:
            self.write(connection, CameraRecord.model_validate(record))

    def delete(self, camera_id: str):
        with self.connection() as connection:
            return bool(connection.execute("DELETE FROM cameras WHERE id=?", (camera_id,)).rowcount)


class ZoneMetrics(BaseModel):
    """État validé et réutilisable d'une zone d'entrée."""

    model_config = ConfigDict(validate_assignment=True)
    direction: Literal["N", "S", "E", "O"]
    vehicle_count: int = Field(default=0, ge=0)
    average_wait_seconds: float = Field(default=0.0, ge=0.0)
    max_dwell_seconds: float = Field(default=0.0, ge=0.0)
    exited_vehicles: int = Field(default=0, ge=0)

    def reset(self) -> None:
        self.vehicle_count = 0
        self.average_wait_seconds = 0.0
        self.max_dwell_seconds = 0.0
        self.exited_vehicles = 0


class LineMetrics(BaseModel):
    """Passages entrants et sortants d'une ligne, séparés par classe."""

    model_config = ConfigDict(validate_assignment=True)
    name: str = Field(min_length=1)
    incoming: dict[str, int] = Field(default_factory=dict)
    outgoing: dict[str, int] = Field(default_factory=dict)


class SpeedCalibration(BaseModel):
    """Calibration de perspective d’une surface plane mesurée en mètres."""

    source_points: tuple[tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float]]
    approximate: bool = False
    width_m: float = Field(gt=0, allow_inf_nan=False)
    length_m: float = Field(gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_surface(self) -> SpeedCalibration:
        points = self.source_points
        if not all(math.isfinite(value) for point in points for value in point):
            raise ValueError("Les quatre points de calibrage doivent être valides.")
        turns = []
        for index in range(4):
            a, b, c = (points[(index + offset) % 4] for offset in range(3))
            turns.append((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]))
        if not (all(turn > 0 for turn in turns) or all(turn < 0 for turn in turns)):
            raise ValueError("Placez quatre coins distincts dans l’ordre, en suivant le contour du tronçon.")
        return self


def approach_polygons(zones: dict[str, dict[str, list[list[float]]]]) -> dict[str, list[list[float]]]:
    return {
        f"Voie {direction} · {role}": points
        for direction, roles in zones.items()
        for role, points in roles.items()
        if len(points) >= 3
    }


class ZoneProfile(BaseModel):
    """Format validé d'un fichier zones_*.json."""

    model_config = ConfigDict(extra="forbid")
    size: tuple[int, int]
    zones: dict[str, dict[str, list[tuple[float, float]]]] = Field(default_factory=dict)
    custom_zones: dict[str, list[tuple[float, float]]] = Field(default_factory=dict)
    custom_zone_classes: dict[str, list[str]] = Field(default_factory=dict)
    forbidden_zone_classes: dict[str, list[str]] = Field(default_factory=dict)
    parking_zones: set[str] = Field(default_factory=set)
    forbidden_zones: set[str] = Field(default_factory=set)
    named_zones: set[str] = Field(default_factory=set)
    stationary_thresholds: dict[str, float] = Field(default_factory=dict)
    zone_vehicle_thresholds: dict[str, int] = Field(default_factory=dict)
    forbidden_distance_px: dict[str, float] = Field(default_factory=dict)
    forbidden_thresholds: dict[str, float] = Field(default_factory=dict)
    count_lines: dict[str, tuple[tuple[float, float], tuple[float, float]]] = Field(default_factory=dict)
    count_line_directions: dict[str, Literal["in", "out"]] = Field(default_factory=dict)
    count_line_classes: dict[str, set[Literal["car", "truck", "motorcycle", "person", "bus"]]] = Field(default_factory=dict)
    wrong_way_lines: set[str] = Field(default_factory=set)
    illegal_movements: list[tuple[str, str]] = Field(default_factory=list)
    speed_calibration: SpeedCalibration | None = None
    source_name: str | None = Field(default=None, max_length=240)

    @model_validator(mode="after")
    def validate_profile(self):
        if self.size[0] <= 0 or self.size[1] <= 0:
            raise ValueError("La résolution du profil de zones doit être positive.")
        # A profile can describe a full 4-way intersection, a few approach
        # polygons, only custom zones, or only counting lines. Normalize all
        # these formats to the same internal shape without requiring empty
        # native intersection polygons in a line/zone-only JSON.
        self.zones = {
            direction: {
                role: list(self.zones.get(direction, {}).get(role, []))
                for role in ("in", "out")
            }
            for direction in DIRECTIONS
        }
        for direction in DIRECTIONS:
            for role in ("in", "out"):
                points = self.zones[direction].get(role)
                if points is None:
                    raise ValueError(f"Zone {direction}/{role} absente du profil.")
                if points and len(points) < 3:
                    raise ValueError(f"Zone {direction}/{role} : au moins 3 sommets requis.")
        rule_names = set(self.custom_zones) | set(approach_polygons(self.zones))
        if self.parking_zones - set(self.custom_zones):
            raise ValueError("Une zone de parking doit avoir un polygone personnalisé.")
        if self.parking_zones & (self.named_zones | self.forbidden_zones):
            raise ValueError("Une zone de parking ne peut pas déclencher d’alertes de zone.")
        unknown_forbidden_zones = (self.forbidden_zones | self.named_zones) - rule_names
        if unknown_forbidden_zones:
            raise ValueError(f"Zones interdites sans polygone : {', '.join(sorted(unknown_forbidden_zones))}.")
        if any(not name.strip() or len(points) != 2 for name, points in self.count_lines.items()):
            raise ValueError("Chaque ligne nommée doit avoir un nom et deux points.")
        if set(self.count_line_directions) - set(self.count_lines):
            raise ValueError("Le sens attendu référence une ligne absente du profil.")
        if set(self.count_line_classes) - set(self.count_lines):
            raise ValueError("Le filtre de classes référence une ligne absente.")
        if any(start == end or start not in self.count_lines or end not in self.count_lines
               for start, end in self.illegal_movements):
            raise ValueError("Un mouvement interdit doit relier deux lignes existantes et distinctes.")
        if self.wrong_way_lines - set(self.count_lines):
            raise ValueError("L’alerte de sens inverse référence une ligne absente du profil.")
        if any(not name.strip() or not math.isfinite(seconds) or seconds <= 0
               for name, seconds in self.stationary_thresholds.items()):
            raise ValueError("Le seuil d’immobilité doit être positif pour chaque zone.")
        if any(not name.strip() or threshold < 1 for name, threshold in self.zone_vehicle_thresholds.items()):
            raise ValueError("Le seuil de véhicules doit être au moins égal à 1 pour chaque zone nommée.")
        if any(not name.strip() or not math.isfinite(seconds) or seconds <= 0
               for name, seconds in self.forbidden_thresholds.items()):
            raise ValueError("Le délai de présence interdite doit être positif pour chaque zone.")
        if set(self.forbidden_distance_px) - self.forbidden_zones or any(
            not math.isfinite(value) or value < 0 for value in self.forbidden_distance_px.values()
        ):
            raise ValueError("La distance d’approche doit être positive ou nulle et liée à une zone interdite.")
        if (set(self.stationary_thresholds) | set(self.zone_vehicle_thresholds) | set(self.forbidden_thresholds)) - rule_names:
            raise ValueError("Un seuil référence une zone absente du profil.")
        return self


class AdaptiveConfig(BaseModel):
    """Paramètres validés du protocole adaptatif."""

    max_vehicles: int = Field(default=10, ge=1)
    camera_vehicle_threshold: int = Field(default=20, ge=1, le=10000)
    max_wait: float = Field(default=60.0, ge=0.0)
    min_green: float = Field(default=15.0, ge=0.0)
    max_green: float = Field(default=60.0, ge=0.0)
    yellow_time: float = Field(default=5.0, ge=0.0)
    all_red_time: float = Field(default=2.0, ge=0.0)
    phase_green_times: dict[str, float] = Field(default_factory=lambda: {"ETWT": 20.0, "NTST": 20.0, "ELWL": 10.0, "NLSL": 10.0})
    telegram_alerts_enabled: bool = True
    telegram_reminder_interval: int = Field(default=20, ge=5, le=3600)
    stationary_alert_delay: float = Field(default=6.0, ge=1.0, le=3600.0)
    camera_stop_alerts_enabled: bool = False
    camera_location: str = Field(default="", max_length=160)
    confidence_threshold: float = Field(default=0.31, ge=0.01, le=1.0)
    selected_classes: list[str] = Field(default_factory=lambda: ["car", "truck", "motorcycle", "person", "bus"])
    annotation_style: str = "Actuelle"
    label_size_percent: int = Field(default=70, ge=50, le=200)
    marker_size_percent: int = Field(default=50, ge=50, le=200)
    marker_glow_enabled: bool = True
    marker_glow_percent: int = Field(default=100, ge=0, le=100)
    line_count_size_percent: int = Field(default=90, ge=50, le=200)
    line_count_label_style: bool = True
    line_count_thickness: int = Field(default=2, ge=1, le=6)
    count_line_stroke: int = Field(default=2, ge=1, le=12)
    annotation_red: bool = False
    annotation_palette: Literal["vert", "rouge", "violet", "jaune", "bleu"] | None = None
    show_detection_labels: bool = True
    show_traces: bool = True
    show_speed_labels: bool = False
    crop_click_enabled: bool = True
    slowdown_heatmap_opacity_by_source: dict[str, Annotated[int, Field(ge=0, le=100)]] = Field(default_factory=dict)
    person_blur_by_source: dict[str, bool] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_green_window(self) -> AdaptiveConfig:
        if self.min_green > self.max_green:
            raise ValueError("Le vert minimum ne peut pas dépasser le vert maximum.")
        expected = {"ETWT", "NTST", "ELWL", "NLSL"}
        if set(self.phase_green_times) != expected or any(not 1 <= float(value) <= 300 for value in self.phase_green_times.values()):
            raise ValueError("Définissez une durée de vert de 1 à 300 secondes pour chacune des quatre phases.")
        return self


class LinePassage(BaseModel):
    line: str
    vehicle_class: str
    track_id: int | None = None
    direction: Literal["in", "out"]
    elapsed_seconds: float = Field(ge=0)
    wrong_way: bool


class ZoneWaitAlert(BaseModel):
    """Presence beyond a named zone's configured duration."""

    type: Literal["ATTENTE MAXIMALE ATTEINTE"] = "ATTENTE MAXIMALE ATTEINTE"
    event_key: str
    track_id: int
    zone: str
    vehicle_class: str = Field(serialization_alias="class")
    seconds: float = Field(ge=0)
    threshold_s: float = Field(gt=0)
    box: tuple[float, float, float, float]
    timestamp: str
    location: str

    @staticmethod
    def is_due(seconds: float, threshold_s: float) -> bool:
        return seconds >= threshold_s


class ReportRepository:
    """Stocke le rapport complet dans le journal SQLite partagé."""

    def __init__(self, database: Path):
        self.database = database

    @contextmanager
    def connection(self):
        self.database.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database, timeout=5)
        try:
            with connection:
                connection.execute("""CREATE TABLE IF NOT EXISTS processing_reports (
                    report_path TEXT PRIMARY KEY, session_id TEXT,
                    payload_json TEXT NOT NULL CHECK(json_valid(payload_json)))""")
                yield connection
        finally:
            connection.close()

    def save(self, path: Path, payload: str, session_id: str | None = None):
        with self.connection() as connection:
            connection.execute("INSERT OR IGNORE INTO processing_reports VALUES (?, ?, ?)",
                               (path.resolve().as_posix(), session_id, payload))

    def read(self, path: Path) -> dict:
        key = path.resolve().as_posix()
        with self.connection() as connection:
            row = connection.execute(
                "SELECT payload_json FROM processing_reports WHERE report_path=?", (key,)
            ).fetchone()
        if row is None:
            payload = path.read_text(encoding="utf-8")
            if not isinstance(json.loads(payload), dict):
                raise ValueError("Le rapport doit contenir un objet JSON.")
            self.save(path, payload)
            return self.read(path)
        return json.loads(row[0])

    def delete(self, path: Path):
        with self.connection() as connection:
            connection.execute("DELETE FROM processing_reports WHERE report_path=?",
                               (path.resolve().as_posix(),))


class ProcessingReport(BaseModel):
    """Versioned, validated report for one completed video analysis."""

    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1] = 1
    source: str
    zone_profile: str
    camera_location: str
    started_at: str | None
    completed_at: str
    duration_seconds: float = Field(ge=0)
    processed_frames: int = Field(ge=0)
    camera_metrics: dict[str, Any]
    class_detection_frames: dict[str, int]
    class_detection_minutes: dict[int, dict[str, int]] = Field(default_factory=dict)
    line_passages: list[LinePassage] | None = None
    lines: dict[str, dict[str, Any]]
    zones: list[dict[str, Any]]
    parking: dict[str, dict[str, Any]] = Field(default_factory=dict)
    slowdowns: dict[str, dict[str, Any]] = Field(default_factory=dict)
    events: list[dict[str, Any]]
    summary: dict[str, Any]


class SourceSpec(BaseModel):
    """Source d'acquisition validée : fichier, URL ou caméra USB."""

    kind: Literal["file", "url", "camera"]
    value: str

    @model_validator(mode="after")
    def validate_source(self) -> SourceSpec:
        if not self.value.strip():
            raise ValueError("La source ne peut pas être vide.")
        return self




_TELEGRAM_LANGUAGES = {
    "fr": (
        "Caméra", "Lieu", "Zone", "Classe", "Heure", "Occupation", "véhicules", "Rapport",
        "Sens inverse détecté sur la ligne {line}.", "Présence", "seuil",
        "Présence interdite", "Proximité interdite", "Immobilité", "Vitesse médiane",
        "Durée", "Distance estimée",
        "Rappel automatique toutes les {seconds} s tant que l’événement reste visible.",
        "Alerte déclenchée manuellement.",
    ),
    "en": (
        "Camera", "Location", "Zone", "Class", "Time", "Occupancy", "vehicles", "Report",
        "Wrong-way crossing detected on line {line}.", "Presence", "threshold",
        "Restricted presence", "Restricted approach", "Stopped duration", "Median speed",
        "Duration", "Estimated distance",
        "Automatic reminder every {seconds} s while the event remains active.",
        "Alert triggered manually.",
    ),
    "pt": (
        "Câmara", "Localização", "Zona", "Classe", "Hora", "Ocupação", "veículos", "Relatório",
        "Detetada uma passagem em sentido contrário na linha {line}.", "Permanência", "limite",
        "Presença em zona restrita", "Aproximação a zona restrita", "Tempo de imobilização", "Velocidade mediana",
        "Duração", "Distância estimada",
        "Lembrete automático a cada {seconds} s enquanto o evento estiver ativo.",
        "Alerta acionado manualmente.",
    ),
}

_TELEGRAM_EVENTS = {
    "VEHICULE IMMOBILE": ("🛑", "VÉHICULE IMMOBILE", "STOPPED VEHICLE", "VEÍCULO IMOBILIZADO"),
    "ZONE INTERDITE": ("☠️", "ZONE INTERDITE", "RESTRICTED ZONE", "ZONA RESTRITA"),
    "APPROCHE ZONE INTERDITE": ("⚠️", "APPROCHE ZONE INTERDITE", "RESTRICTED ZONE APPROACH", "APROXIMAÇÃO A ZONA RESTRITA"),
    "SENS INVERSE": ("⛔", "SENS INVERSE", "WRONG-WAY CROSSING", "PASSAGEM EM SENTIDO CONTRÁRIO"),
    "ATTENTE MAXIMALE ATTEINTE": ("⏳", "ATTENTE MAXIMALE ATTEINTE", "MAXIMUM DWELL TIME REACHED", "TEMPO MÁXIMO DE PERMANÊNCIA ATINGIDO"),
    "RALENTISSEMENT PERSISTANT": ("⚠️", "RALENTISSEMENT PERSISTANT", "PERSISTENT SLOWDOWN", "ABRANDAMENTO PERSISTENTE"),
    "capacity-frame": ("🔴", "SEUIL DE CONGESTION ATTEINT", "CONGESTION THRESHOLD REACHED", "LIMITE DE CONGESTIONAMENTO ATINGIDO"),
    "capacity-zone": ("🔶", "ZONE NOMMÉE SATURÉE", "NAMED ZONE AT CAPACITY", "ZONA NOMEADA LOTADA"),
    "capacity-parking": ("🅿️", "PARKING COMPLET", "PARKING FULL", "ESTACIONAMENTO LOTADO"),
}

_TELEGRAM_CLASSES = {
    "car": ("voiture", "car", "carro"),
    "truck": ("camion", "truck", "camião"),
    "motorcycle": ("moto", "motorcycle", "motociclo"),
    "person": ("personne", "person", "pessoa"),
    "bus": ("bus", "bus", "autocarro"),
    "véhicules": ("véhicules", "vehicles", "veículos"),
}


def read_interface_language(path: Path) -> str:
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError:
        return "fr"
    return value if value in _TELEGRAM_LANGUAGES else "fr"


def telegram_report_caption(filename: str, language: str) -> str:
    return f"{_TELEGRAM_LANGUAGES.get(language, _TELEGRAM_LANGUAGES['fr'])[7]} Traffic AI · {filename}"


def telegram_alert_caption(payload: dict, language: str) -> str:
    camera, location, zone, vehicle_class, clock, occupancy, vehicles, _, wrong, presence, threshold, restricted, approach, stopped, median, duration, distance, reminder, manual = _TELEGRAM_LANGUAGES.get(language, _TELEGRAM_LANGUAGES["fr"])
    index = {"fr": 0, "en": 1, "pt": 2}.get(language, 0)
    alert = payload["alert"]
    event_type = alert.get("type") or "VEHICULE IMMOBILE"
    key = alert.get("kind") or event_type
    icon, *titles = _TELEGRAM_EVENTS.get(key, ("⚠️", event_type, event_type, event_type))
    lines = [
        f"{icon} {titles[index]}",
        f"{camera}: {payload['camera']}",
        f"{location}: {payload['location']}",
        f"{zone}: {alert['zone']}",
    ]
    if key.startswith("capacity-"):
        lines.append(f"{occupancy}: {alert['present']} / {alert['capacity']} {vehicles}")
    else:
        class_name = alert.get("class", "")
        lines.append(f"{vehicle_class}: {_TELEGRAM_CLASSES.get(class_name, (class_name,) * 3)[index]}")
        seconds = float(alert.get("seconds", 0))
        if key == "SENS INVERSE":
            lines.append(wrong.format(line=alert.get("line", alert["zone"])))
        elif key == "ATTENTE MAXIMALE ATTEINTE":
            lines.append(f"{presence}: {seconds:.1f} s · {threshold}: {alert['threshold_s']:g} s")
        elif key == "RALENTISSEMENT PERSISTANT":
            lines.append(f"{median}: {alert['median_kmh']:.1f} km/h · {occupancy}: {alert['occupancy_percent']}% · {duration}: {seconds:.1f} s")
        else:
            detail = {"ZONE INTERDITE": restricted, "APPROCHE ZONE INTERDITE": approach}.get(key, stopped)
            lines.append(f"{detail}: {seconds:.1f} s")
            if key == "APPROCHE ZONE INTERDITE" and alert.get("distance_m") is not None:
                lines.append(f"{distance}: {alert['distance_m']:g} m")
    lines.append(f"{clock}: {payload['timestamp']}")
    if not key.startswith("capacity-"):
        lines.append(reminder.format(seconds=payload["reminder_interval"]) if payload["automatic"] else manual)
    return "\n".join(lines)
