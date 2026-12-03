"""Read plates only for vehicle crops explicitly submitted by Traffic AI."""

from collections import Counter, OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
import logging
from pathlib import Path
import re
from time import monotonic

import numpy as np


@dataclass
class PlateAttempt:
    samples: Counter[str] = field(default_factory=Counter)
    attempts: int = 0
    last_sample: float = 0.0
    text: str = ""


class PlateOCR:
    MAX_ATTEMPTS = 3
    MAX_TRACKS = 256

    def __init__(self, model: Path):
        self.model = model
        self.tracks: OrderedDict[int, PlateAttempt] = OrderedDict()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="traffic-plate")
        self.pending: tuple[int, int, Future[str]] | None = None
        self.generation = 0
        self.recognizer = None
        self.failed = False

    def _read(self, crop: np.ndarray) -> str:
        if self.recognizer is None:
            from ultralytics import solutions
            options = {"model": str(self.model), "device": "cpu", "imgsz": 640, "show": False, "verbose": False}
            if self.model.suffix.lower() == ".engine":
                from ultralytics.solutions.ocr import TextRecognizer

                recognize = TextRecognizer(device="cpu")

                def read_crop(plate: np.ndarray) -> tuple[str, float]:
                    return recognize([plate])[0]

                options.update(device=0, recognizer=read_crop)
            self.recognizer = solutions.OCR(**options)
        readings = set()
        for item in self.recognizer(crop).texts:
            if float(item.get("confidence") or 0) < .85:
                continue
            text = re.sub(r"[^A-Z0-9]", "", str(item.get("text", "")).upper())
            if 4 <= len(text) <= 14 and any(char.isdigit() for char in text):
                readings.add(text)
        return next(iter(readings)) if len(readings) == 1 else ""

    def collect(self) -> None:
        if self.pending is None or not self.pending[2].done():
            return
        generation, track, future = self.pending
        self.pending = None
        try:
            text = future.result()
        except Exception as error:
            self.failed = True
            logging.getLogger(__name__).warning("Plate OCR unavailable: %s", type(error).__name__)
            return
        attempt = self.tracks.get(track)
        if generation != self.generation or attempt is None or not text:
            return
        attempt.samples[text] += 1
        if attempt.samples[text] >= 2:
            attempt.text = text

    def submit(self, track: int, image: np.ndarray, box) -> None:
        self.collect()
        if self.failed or self.pending is not None or not self.model.is_file():
            return
        attempt = self.tracks.get(track)
        now = monotonic()
        if attempt and (attempt.text or attempt.attempts >= self.MAX_ATTEMPTS or now - attempt.last_sample < .18):
            return
        h, w = image.shape[:2]
        x1, y1, x2, y2 = map(int, box)
        crop = image[max(0, y1):max(0, min(h, y2)), max(0, x1):max(0, min(w, x2))]
        if crop.shape[0] < 14 or crop.shape[1] < 24:
            return
        if attempt is None:
            attempt = PlateAttempt()
            self.tracks[track] = attempt
        self.tracks.move_to_end(track)
        if len(self.tracks) > self.MAX_TRACKS:
            self.tracks.popitem(last=False)
        attempt.attempts += 1
        attempt.last_sample = now
        self.pending = self.generation, track, self.executor.submit(self._read, crop.copy())

    def label(self, track: int) -> str:
        self.collect()
        attempt = self.tracks.get(track)
        if attempt and attempt.text:
            return "Plaque : " + attempt.text
        if self.failed or not self.model.is_file():
            return ""
        if attempt and attempt.attempts >= self.MAX_ATTEMPTS and not (
            self.pending and self.pending[:2] == (self.generation, track)
        ):
            return "Plaque illisible"
        return ""

    def clear(self) -> None:
        self.generation += 1
        self.tracks.clear()

    def close(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)
