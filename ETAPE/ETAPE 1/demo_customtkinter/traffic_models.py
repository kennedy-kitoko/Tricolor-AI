"""Validated configuration, geometry and reporting contracts."""
from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

DIRECTIONS = ("N", "S", "E", "O")
NO_ZONES = "Sans zones"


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
    width_m: float = Field(gt=0, allow_inf_nan=False)
    length_m: float = Field(gt=0, allow_inf_nan=False)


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
    line_passages: list[LinePassage] | None = None
    lines: dict[str, dict[str, Any]]
    zones: list[dict[str, Any]]
    parking: dict[str, dict[str, Any]] = Field(default_factory=dict)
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


