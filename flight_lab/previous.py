"""Pinned AIDER + LADI comparator from the first MobileNetV3 study.

The reduced-resolution scene view is independent of the native LADI crop.
Only weights are shared. Every Adapter owns its own temporal state.
"""

from datetime import datetime, timezone
from functools import lru_cache
from importlib.util import find_spec
import json
import math
import os
from pathlib import Path
import struct
from threading import Lock
from time import perf_counter

import numpy as np
from PIL import Image

from .core import ASSETS, ONNX, model
from .model import sha256_file
from .observations import center_box, checksum


FLOOD = "flooded_areas"
TARGETS = (FLOOD, "fire", "collapsed_building", "traffic_incident")
PINS = {
    "model.safetensors": "5ff777c9d1580eb5bd2f03d0dc5318bdfa77876d49ee1cda14ed70d9c3f47e76",
    "config.json": "f112364e8990ec48e38ab46df3369ec42a707f60632a62ade30037be22f00fe9",
    "preprocessor_config.json": "aa78c2d2bc6b4806a300c33544bf3671ab938a9a12ce1ba879c509118f28637f",
}
LADI = PINS["model.safetensors"]
_LOCK = Lock()


def _directory():
    return Path(
        os.environ.get(
            "AIDER_LADI_DIR", Path.home() / "Downloads/AIDER-CPU-20261216/models"
        )
    ).expanduser()


def available():
    """Cheap discovery only. Both networks are verified before first use."""
    try:
        return (
            find_spec("torch") is not None
            and (ASSETS / "emergency_verified.onnx").is_file()
            and all((_directory() / k).is_file() for k in PINS)
        )
    except OSError:
        return False


def info():
    return dict(
        id="ladi",
        name="Improved AIDER + LADI",
        generation="Improved baseline",
        size_bytes=94116688 + 6163270,
        sha256=LADI,
        components={"AIDER": ONNX, "LADI": LADI},
        thresholds={k: 0.97 if k == FLOOD else 0.75 for k in TARGETS},
        supported=list(TARGETS),
        input_size="224 × 224 + 448 × 448",
        policy_text="Flood ≥97%. Other classes require the reduced AIDER winner at ≥75%, then ≥55%. Two observations, two negatives to rearm. Video cooldown 30 s.",
        benchmark=dict(
            events=6,
            hits=4,
            within_30s=4,
            precision=0.5,
            false_alerts=0,
            median_ms=109.08,
        ),
        source="Study 01 · six historical recordings (recording_metrics.csv) · latency on 1,102 observations (latency.csv)",
        available=available(),
    )


def _crop(im):
    """LocalLadi uses floor offsets, unlike the rounded 224 px AIDER crop."""
    w, h = im.size
    rw, rh = (int(w * 448 / h), 448) if w >= h else (448, int(h * 448 / w))
    x, y = (rw - 448) // 2, (rh - 448) // 2
    rgb = im.resize((rw, rh), Image.Resampling.BILINEAR).crop((x, y, x + 448, y + 448))
    return rgb, [x / rw, y / rh, (x + 448) / rw, (y + 448) / rh]


def _low(im):
    size = (160, max(1, round(im.height * 160 / im.width)))
    return im.resize(size, Image.Resampling.BILINEAR).resize(
        im.size, Image.Resampling.BILINEAR
    )


class _BiT:
    """The locked 12-label MITLL BiT graph. No model code is read from the asset folder."""

    def __init__(self, directory):
        for name, sha in PINS.items():
            if sha256_file(directory / name) != sha:
                raise ValueError(f"LADI integrity check failed for {name}")
        import torch

        torch.set_num_threads(1)
        self.torch = torch
        config = json.loads((directory / "config.json").read_bytes())
        self.labels = [config["id2label"][str(j)] for j in range(12)]
        self.depths = config["depths"]
        # Read only the known float32 layout. Never invoke a pickle loader.
        with (directory / "model.safetensors").open("rb") as source:
            (size,) = struct.unpack("<Q", source.read(8))
            meta = json.loads(source.read(size))
            body = bytearray(23524940 * 4)
            if source.readinto(body) != len(body) or source.read(1):
                raise ValueError("Invalid LADI weight size")
        self.weights = {}
        for key, item in meta.items():
            if key == "__metadata__":
                continue
            a, b = item["data_offsets"]
            if item["dtype"] != "F32" or b - a != 4 * math.prod(item["shape"]):
                raise ValueError("Invalid LADI tensor layout")
            w = torch.frombuffer(
                body, dtype=torch.float32, offset=a, count=(b - a) // 4
            ).reshape(item["shape"])
            # Convolution standardization depends only on the archived weights.
            # Reuse the same FP32 values on every call without a second model copy.
            if w.ndim == 4:
                normalized = torch.nn.functional.batch_norm(
                    w.reshape(1, w.shape[0], -1), None, None, training=True, eps=1e-8
                )
                w.copy_(normalized.reshape_as(w))
            self.weights[key] = w
        if sum(w.numel() for w in self.weights.values()) != 23524940:
            raise ValueError("Incomplete LADI weights")

    def _forward(self, x):
        weights = self.weights
        f = self.torch.nn.functional

        def conv(v, key, stride=1):
            w = weights[key + ".weight"]
            return f.conv2d(v, w, stride=stride, padding=w.shape[-1] // 2)

        def activate(v, key):
            return f.relu(
                f.group_norm(
                    v, 32, weights[key + ".weight"], weights[key + ".bias"], eps=1e-5
                )
            )

        x = conv(x, "bit.embedder.convolution", 2)
        x = f.max_pool2d(f.pad(x, (1, 1, 1, 1)), 3, 2)
        for stage, count in enumerate(self.depths):
            for block in range(count):
                key = f"bit.encoder.stages.{stage}.layers.{block}."
                stride = 2 if block == 0 and stage else 1
                y = activate(x, key + "norm1")
                skip = x if block else conv(y, key + "downsample.conv", stride)
                y = conv(y, key + "conv1")
                y = conv(activate(y, key + "norm2"), key + "conv2", stride)
                y = conv(activate(y, key + "norm3"), key + "conv3")
                x = skip + y
        pooled = activate(x, "bit.norm").mean(dim=(2, 3))
        return f.linear(
            pooled, weights["classifier.1.weight"], weights["classifier.1.bias"]
        ).sigmoid()[0]

    def predict(self, crop):
        with self.torch.inference_mode():
            pixels = np.asarray(crop, dtype=np.float32).transpose(2, 0, 1)[None].copy()
            x = self.torch.from_numpy(pixels) / 255 * 2 - 1
            start = perf_counter()
            p = self._forward(x)
            ms = (perf_counter() - start) * 1000
            if not self.torch.isfinite(p).all():
                raise ValueError("Non-finite LADI output")
            return (
                dict(zip(self.labels, p.tolist(), strict=True)),
                ms,
                checksum(x.numpy()),
            )


@lru_cache(maxsize=1)
def _network(directory):
    return _BiT(directory)


def _load():
    # Prevent a cold-start race from allocating two network copies.
    with _LOCK:
        try:
            return _network(_directory())
        except (OSError, ImportError) as e:
            raise ValueError(
                "LADI needs its pinned local weights and CPU PyTorch."
            ) from e


class Adapter:
    def __init__(self, route=False):
        self.cooldown = 0 if route else 30
        self.max_gap = 10.0 if route else 1.55
        self.count = {}
        self.first = {}
        self.armed_after = {}
        self.last = {}
        self.serial = 0
        self.shot = None
        self.prev = None

    def _step(self, low_top, probs, t, delay, limit, shot):
        # The first study assumes unedited inputs. Apply the later study's
        # boundary rule for explicit shot changes and missing observations.
        if self.shot != shot or self.prev is None or t - self.prev > self.max_gap:
            self.count.clear()
            self.first.clear()
        self.shot, self.prev = shot, t
        winner = (
            FLOOD
            if probs[FLOOD] >= 0.97
            else ("normal" if low_top == FLOOD else low_top)
        )
        status = {}
        alerts = []
        for label in TARGETS:
            n = self.count.get(label, 0)
            cut = 0.97 if label == FLOOD else (0.55 if n else 0.75)
            active = probs[label] >= cut and (label == FLOOD or low_top == label)
            if not active:
                self.count[label] = 0
                if label in self.armed_after:
                    self.armed_after[label] -= 1
                    if self.armed_after[label] <= 0:
                        del self.armed_after[label]
                continue
            if not n:
                self.first[label] = t
            self.count[label] = n + 1
            suppressed = label in self.armed_after
            if suppressed:
                self.armed_after[label] = 2
            elif n + 1 >= 2:
                self.armed_after[label] = 2
                suppressed = t - self.last.get(label, -math.inf) < self.cooldown
                if not suppressed:
                    self.last[label] = t
                    self.serial += 1
                    alerts.append(
                        dict(
                            id=self.serial,
                            label=label,
                            first_s=self.first[label],
                            confirmed_s=t,
                            delivered_s=t + delay
                            if limit is None or t + delay <= limit + 1e-8
                            else None,
                            confidence=probs[label],
                        )
                    )
            status[label] = dict(
                count=n + 1,
                confidence=probs[label],
                threshold=cut,
                needed=2,
                window=2,
                active=label in self.armed_after,
                confirmed=n + 1 >= 2 and not suppressed,
                cooldown_s=max(
                    0.0, self.cooldown - (t - self.last.get(label, -math.inf))
                ),
                suppressed=suppressed,
            )
        return winner, status, alerts

    def inspect(self, im, t, *, delay=0.25, limit=None, shot=0):
        before = perf_counter()
        source = im.convert("RGB")
        aider = model()
        flood = _load()
        when = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        scene = aider.predict(_low(source))
        stamp = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        crop, box = _crop(source)
        water, ms, water_sha = flood.predict(crop)
        low = scene["scores"]
        low_top = max(low, key=low.get)
        scores = dict(low, flooded_areas=water["flooding_any"])
        winner, status, alerts = self._step(low_top, scores, t, delay, limit, shot)
        inputs = [scene["input"], crop]
        raw = [
            dict(
                name="AIDER · 160 px downsample and restore",
                box=center_box(*source.size),
                scores=low,
                input_sha256=checksum(inputs[0]),
                tensor_sha256=checksum(
                    np.asarray(inputs[0], dtype=np.float32).transpose(2, 0, 1)[None]
                    / np.float32(255)
                ),
                shape=[1, 3, 224, 224],
                sha256=ONNX,
                utc=when,
                inference_ms=scene["inference_ms"],
            ),
            dict(
                name="LADI · native frame",
                box=box,
                scores=water,
                input_sha256=checksum(crop),
                tensor_sha256=water_sha,
                shape=[1, 3, 448, 448],
                sha256=LADI,
                utc=stamp,
                inference_ms=ms,
            ),
        ]
        for alert in alerts:
            alert["region"] = raw[int(alert["label"] == FLOOD)]["box"]
        row = dict(
            time_s=t,
            utc=when,
            sha256=LADI,
            source_sha256=checksum(source),
            size=list(source.size),
            mode="center",
            preprocessing="160 px downsample and restore for AIDER · native frame for LADI",
            raw=raw,
            selected=int(winner == FLOOD),
            scores=scores,
            winner=winner,
            status=status,
            alerts=alerts,
            inference_ms=scene["inference_ms"] + ms,
            detector=None,
            positive=[] if winner == "normal" else [winner],
            review_flags=[],
            processing_ms=(perf_counter() - before) * 1000,
        )
        return row, inputs, None
