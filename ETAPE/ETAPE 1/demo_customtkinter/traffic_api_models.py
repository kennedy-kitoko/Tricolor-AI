"""Pydantic contracts for the HTTP interface."""
from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

from traffic_models import ZoneProfile


class SchemaRegistryMeta(type(BaseModel)):
    """Register API contracts as Pydantic models are declared."""
    registry: ClassVar[dict[str, type[BaseModel]]] = {}

    def __new__(mcls, name, bases, namespace, **kwargs):
        model = super().__new__(mcls, name, bases, namespace, **kwargs)
        if name != "APIContract":
            mcls.registry[name] = model
        return model


class APIContract(BaseModel, metaclass=SchemaRegistryMeta):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    __api_contract__: ClassVar[bool] = True


class ControlPayload(APIContract):
    source: str | None = None
    profile: str | None = None
    model: str | None = None
    name: str | None = None
    filename: str | None = None
    named: bool | None = None
    forbidden: bool | None = None
    capacity: int | None = Field(default=None, ge=1, le=100_000)
    stationary_threshold: float | None = Field(default=None, ge=0, le=86_400)
    forbidden_threshold: float | None = Field(default=None, ge=0, le=86_400)
    named_classes: list[str] | None = None
    forbidden_classes: list[str] | None = None
    confidence: float | None = Field(default=None, ge=0.01, le=1)
    classes: list[str] | None = None
    annotation_style: str | None = None
    label_size_percent: int | None = Field(default=None, ge=50, le=200)
    marker_size_percent: int | None = Field(default=None, ge=50, le=200)
    marker_glow_enabled: bool | None = None
    marker_glow_percent: int | None = Field(default=None, ge=0, le=100)
    line_count_size_percent: int | None = Field(default=None, ge=50, le=200)
    line_count_label_style: bool | None = None
    line_count_thickness: int | None = Field(default=None, ge=1, le=6)
    count_line_stroke: int | None = Field(default=None, ge=1, le=12)
    annotation_red: bool | None = None
    annotation_palette: Literal["vert", "rouge", "violet", "jaune", "bleu"] | None = None
    labels: bool | None = None
    traces: bool | None = None
    speed_labels: bool | None = None
    crop_click: bool | None = None
    slowdown_heatmap_opacity: int | None = Field(default=None, ge=0, le=100)
    slowdown_source: str | None = None
    layer_mode: Literal["off", "speed", "paths", "stop", "occupancy", "acceleration"] | None = None
    layer_style: Literal["grid", "heatmap"] | None = None
    layer_opacity: int | None = Field(default=None, ge=0, le=100)
    layer_kind: Literal["", "car", "motorcycle", "truck", "bus"] | None = None
    layer_lane: str | None = Field(default=None, max_length=200)
    movement_for: str | None = Field(default=None, max_length=405)
    movement_points: list[tuple[int, int]] | None = Field(default=None, max_length=80)
    layer_route: str | None = Field(default=None, max_length=405)
    layer_speed_max: int | None = Field(default=None, ge=1, le=250)
    layer_stop_max: int | None = Field(default=None, ge=1, le=300)
    layer_occupancy_max: int | None = Field(default=None, ge=1, le=100)
    layer_acceleration_max: float | None = Field(default=None, ge=0.1, le=15)
    layer_stop_speed: float | None = Field(default=None, ge=0, le=20)
    layer_seconds: Literal[15, 30, 60, 120, 300] | None = None
    person_blur: bool | None = None
    person_blur_source: str | None = None
    x: float | None = None
    y: float | None = None
    camera_vehicle_threshold: int | None = None
    max_vehicles: int | None = None
    max_wait: float | None = None
    min_green: float | None = None
    max_green: float | None = None
    yellow_time: float | None = None
    all_red_time: float | None = None
    phase_green_times: dict[str, float] | None = None
    stationary_alert_delay: float | None = None
    camera_stop_alerts_enabled: bool | None = None
    telegram_reminder_interval: float | None = None
    telegram_alerts_enabled: bool | None = None
    camera_location: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    place: str | None = None


class ControlRequest(APIContract):
    action: Literal["load_source", "load_profile", "zone_settings", "select_model", "start", "pause", "finish_analysis", "reset", "record", "manual_alert", "select_track", "save_config", "options", "camera_location"]
    payload: ControlPayload = Field(default_factory=ControlPayload)


class LineCountSnapshot(APIContract):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    incoming: dict[str, int] = Field(default_factory=dict, alias="in")
    incoming_total: int = Field(default=0, ge=0, alias="in_total")
    outgoing: dict[str, int] = Field(default_factory=dict, alias="out")
    outgoing_total: int = Field(default=0, ge=0, alias="out_total")
    normal_direction: Literal["in", "out"] = "in"
    wrong_way_enabled: bool = False


class ZoneProfileRequest(APIContract):
    filename: str = Field(default="zones_web.json", max_length=120)
    profile: ZoneProfile


class AssetRenameRequest(APIContract):
    name: str = Field(min_length=1, max_length=180)


