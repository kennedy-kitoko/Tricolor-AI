"""Bounded, per-analysis history for the video analysis overlays."""
from collections import defaultdict, deque
from statistics import mean
from typing import NamedTuple

import cv2
import numpy as np


TRACE_THICKNESS = 3


class Observation(NamedTuple):
    track: int
    kind: str
    foot: tuple[int, int]
    speed: float | None
    stopped: float
    lanes: tuple[str, ...]


class VideoLayers:
    def __init__(self):
        self.samples = deque(maxlen=1501)
        self.crossing_classes = {}
        self.crossings = defaultdict(lambda: deque(maxlen=32))
        self.stop_times = {}
        self.next_cleanup = 0
        self.options = {"mode": "off", "style": "grid", "opacity": 60, "kind": "", "lane": "", "route": "", "seconds": 60, "speed_max": 60, "stop_max": 30, "occupancy_max": 100, "stop_speed": 2, "acceleration_max": 2}

    def clear(self):
        self.samples.clear()
        self.stop_times = {}
        self.next_cleanup = 0
        self.crossings.clear()
        self.crossing_classes.clear()

    def record(self, now, observations):
        if self.samples and now < self.samples[-1][0]:
            self.clear()
        if not self.samples or now - self.samples[-1][0] >= 0.2:
            self.samples.append((now, observations))
            cutoff = now - 300
            while self.samples and self.samples[0][0] < cutoff:
                self.samples.popleft()
            if now >= self.next_cleanup:
                self.next_cleanup = now + 10
                self.stop_times = {track: timing for track, timing in self.stop_times.items() if now - timing[1] <= 1}
                self.crossings = defaultdict(lambda: deque(maxlen=32), {
                    track: events for track, events in self.crossings.items()
                    if events[-1][0] >= cutoff
                })
                self.crossing_classes = {track: self.crossing_classes[track] for track in self.crossings}

    def stopped(self, track, now, speed):
        if speed is None or speed > self.options["stop_speed"]:
            self.stop_times.pop(track, None)
            return 0.0
        start, last = self.stop_times.get(track, (now, now))
        if not 0 <= now - last <= 0.75:
            start = now
        self.stop_times[track] = start, now
        return now - start

    def cross(self, now, track, line, category=""):
        if track >= 0:
            self.crossings[track].append((now, line))
            self.crossing_classes[track] = category

    def movement_stats(self):
        route = self.options["route"]
        by_class = defaultdict(list)
        if route and self.samples:
            cutoff = self.samples[-1][0] - self.options["seconds"]
            for track, category in self.crossing_classes.items():
                if category not in {"car", "motorcycle", "truck", "bus", "bicycle"}:
                    continue
                bounds = self.route_bounds(track, route, cutoff)
                if bounds is not None:
                    by_class[category].append(bounds[1] - bounds[0])
        durations = [duration for items in by_class.values() for duration in items]
        return {
            "mean_seconds": mean(durations) if durations else None,
            "classes": {
                category: {"count": len(items), "mean_seconds": mean(items)}
                for category, items in by_class.items()
            },
        }

    def route_bounds(self, track, route, cutoff):
        origin, _, destination = route.partition(" → ")
        if not destination or origin == destination:
            return None
        start = None
        for timestamp, line in self.crossings.get(track, ()):
            if timestamp < cutoff:
                continue
            if start is not None and timestamp > start and line == destination:
                return start, timestamp
            if line == origin and start is None:
                start = timestamp
        return None

    def draw(self, image, now, contour):
        mode, opacity, kind, lane, route, seconds = (
            self.options[key] for key in ("mode", "opacity", "kind", "lane", "route", "seconds")
        )
        if mode == "off" or not opacity or (mode == "acceleration" and contour is None):
            return
        cutoff = now - seconds
        height, width = image.shape[:2]
        mask = np.zeros((height, width), np.uint8)
        layer = image.copy()
        paths = {}
        previous_speeds = {}
        cells = defaultdict(list)
        frames = 0
        routes = {}
        cell_size = max(12, width // 64)
        for timestamp, observations in self.samples:
            if timestamp < cutoff:
                continue
            frames += 1
            occupied = set()
            for track, category, foot, speed, stopped, lanes in observations:
                if (kind and category != kind) or (lane and lane not in lanes):
                    continue
                if mode == "paths":
                    if route:
                        if track not in routes:
                            routes[track] = self.route_bounds(track, route, cutoff)
                        if not routes[track]:
                            continue
                    previous = paths.get(track)
                    if previous and timestamp - previous[0] < 0.7:
                        cv2.line(layer, previous[1], foot, (0, 245, 105), TRACE_THICKNESS, cv2.LINE_AA)
                        cv2.line(mask, previous[1], foot, 255, TRACE_THICKNESS, cv2.LINE_AA)
                    paths[track] = timestamp, foot
                    continue
                cell = foot[0] // cell_size, foot[1] // cell_size
                if mode == "acceleration":
                    if route and track not in routes:
                        routes[track] = self.route_bounds(track, route, cutoff)
                    bounds = routes.get(track) if route else (cutoff, now)
                    if bounds is None or not bounds[0] <= timestamp <= bounds[1] or speed is None:
                        previous_speeds.pop(track, None)
                        continue
                    previous = previous_speeds.get(track)
                    previous_speeds[track] = timestamp, speed
                    if previous and 0.15 <= timestamp - previous[0] <= 0.75:
                        acceleration = (speed - previous[1]) / (3.6 * (timestamp - previous[0]))
                        if np.isfinite(acceleration):
                            cells[cell].append(acceleration)
                elif mode == "speed" and speed is not None:
                    cells[cell].append(speed)
                elif mode == "stop" and stopped > 0:
                    cells[cell].append(stopped)
                elif mode == "occupancy":
                    occupied.add(cell)
            for cell in occupied:
                cells[cell].append(1)
        maximum = self.options.get(f"{mode}_max", 1)
        heatmap = mode == "acceleration" or self.options["style"] == "heatmap"
        if cells and heatmap:
            values = np.zeros(((height + cell_size - 1) // cell_size, (width + cell_size - 1) // cell_size), np.float32)
            weights = np.zeros_like(values)
            for (x, y), observations in cells.items():
                if 0 <= x < values.shape[1] and 0 <= y < values.shape[0]:
                    value = self.cell_value(mode, observations, frames) / maximum
                    values[y, x] = (np.clip(value, -1, 1) + 1) / 2 if mode == "acceleration" else min(value, 1)
                    weights[y, x] = 1
            self.draw_heatmap(image, values, weights, opacity, contour if mode in ("speed", "acceleration") else None)
            return
        for (x, y), values in cells.items():
            value = self.cell_value(mode, values, frames)
            hue = round(120 * (1 - min(value / maximum, 1)))
            color = tuple(map(int, cv2.cvtColor(np.uint8([[[hue, 255, 255]]]), cv2.COLOR_HSV2BGR)[0, 0]))
            start, end = (x * cell_size, y * cell_size), ((x + 1) * cell_size - 1, (y + 1) * cell_size - 1)
            cv2.rectangle(layer, start, end, color, -1)
            cv2.rectangle(mask, start, end, 255, -1)
        if mode == "speed" and contour is not None:
            calibrated = np.zeros_like(mask)
            cv2.fillPoly(calibrated, [contour.astype(np.int32)], 255)
            mask &= calibrated
        selected = mask > 0
        alpha = opacity / 100
        image[selected] = image[selected] * (1 - alpha) + layer[selected] * alpha

    @staticmethod
    def cell_value(mode, values, frames):
        if mode == "occupancy":
            return 100 * len(values) / frames
        if mode == "stop":
            return max(values)
        return sum(values) / len(values)

    @staticmethod
    def draw_heatmap(image, values, weights, opacity, contour):
        # Interpolate measurements and their support independently so blank cells
        # fade out without biasing neighboring measured values toward zero.
        height, width = image.shape[:2]
        size = (width, height)
        support = cv2.resize(cv2.GaussianBlur(weights, (5, 5), 0.8), size, interpolation=cv2.INTER_LINEAR)
        smoothed = cv2.resize(cv2.GaussianBlur(values, (5, 5), 0.8), size, interpolation=cv2.INTER_LINEAR)
        ratio = np.clip(smoothed / np.maximum(support, 1e-6), 0, 1)
        alpha = np.clip((support - 0.045) / 0.42, 0, 1) * (opacity / 100)
        if contour is not None:
            calibrated = np.zeros((height, width), np.uint8)
            cv2.fillPoly(calibrated, [contour.astype(np.int32)], 1)
            alpha *= calibrated
        selected = alpha > 0
        if not selected.any():
            return
        hue = np.rint(120 * (1 - ratio[selected])).astype(np.uint8)
        hsv = np.full((len(hue), 1, 3), 255, np.uint8)
        hsv[:, 0, 0] = hue
        color = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)[:, 0]
        blend = alpha[selected, None]
        image[selected] = np.rint(image[selected] * (1 - blend) + color * blend).astype(np.uint8)
