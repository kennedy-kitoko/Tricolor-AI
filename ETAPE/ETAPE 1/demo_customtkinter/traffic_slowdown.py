from __future__ import annotations

import math
from dataclasses import dataclass, field
from statistics import median

import cv2
import numpy as np


@dataclass
class LaneSlowdown:
    duration: float = 0.0
    streak: float = 0.0
    last_slow: bool = False
    episode: int = 0
    measured: dict[int, float] = field(default_factory=dict)
    current: dict = field(default_factory=dict)

    def update(self, samples: dict[int, float], total: int, capacity: int, dt: float) -> None:
        self.measured.update(samples)
        speed = median(samples.values()) if samples else None
        occupancy = total / capacity
        slow = len(samples) >= max(2, math.ceil(total / 2)) and speed <= 10 and occupancy >= 0.8
        if slow and self.last_slow and dt > 0:
            self.streak += dt
            self.duration += dt
        else:
            self.streak = 0.0
        if slow and (not self.last_slow or dt == 0):
            self.episode += 1
        self.last_slow = slow
        self.current = {
            "measured_vehicles": len(samples),
            "median_kmh": round(speed, 1) if speed is not None else None,
            "occupancy_percent": round(occupancy * 100),
            "slowdown_seconds": round(self.streak, 1),
            "congested": self.streak >= 10,
        }

    def report(self) -> dict:
        return {
            "measured_vehicles": len(self.measured),
            "median_kmh": round(median(self.measured.values()), 1) if self.measured else None,
            "slowdown_seconds": round(self.duration, 1),
        }


class SlowdownMonitor:
    def __init__(self) -> None:
        self.lanes: dict[str, LaneSlowdown] = {}
        self.clock: float | None = None
        self.heat = np.zeros((90, 160), dtype=np.float32)
        self.alerts: dict[str, dict] = {}
        self.generation = 0

    def clear(self) -> None:
        self.lanes.clear()
        self.heat.fill(0)
        self.alerts.clear()
        self.clock = None
        self.generation += 1

    def elapsed(self, now: float) -> float:
        dt = now - self.clock if self.clock is not None else 0.0
        self.clock = now
        return dt if 0 < dt <= 2 else 0.0

    def accumulate(self, points: list[tuple[float, float, float]], width: int, height: int, dt: float) -> None:
        if not dt:
            return
        self.heat *= math.exp(-dt / 8)
        rows, cols = self.heat.shape
        for x, y, speed in points:
            col = min(cols - 1, max(0, int(x * cols / width)))
            row = min(rows - 1, max(0, int(y * rows / height)))
            self.heat[row, col] += (1 - min(speed / 30, 1)) * dt
        np.minimum(self.heat, 12, out=self.heat)

    def overlay(self, frame: np.ndarray, opacity: int) -> np.ndarray:
        if not opacity or not np.any(self.heat):
            return frame
        height, width = frame.shape[:2]
        heat = cv2.GaussianBlur(self.heat, (0, 0), 2)
        heat = np.clip(heat * 16, 0, 1)
        colors = cv2.applyColorMap(np.uint8(heat * 255), cv2.COLORMAP_TURBO)
        heat = cv2.resize(heat, (width, height))
        colors = cv2.resize(colors, (width, height))
        alpha = heat[..., None] * (opacity / 100)
        frame[:] = frame * (1 - alpha) + colors * alpha
        return frame
