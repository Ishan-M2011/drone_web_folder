"""Local registry and isolated CPU inference. Only pixels and clock information cross the pipe."""

import atexit
import csv
from contextlib import contextmanager
import os
import json
from functools import lru_cache
from importlib.machinery import PathFinder
from multiprocessing.connection import Connection
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import uuid

from .core import ROOT, ASSETS, ONNX, read
from .model import sha256_file
from .observations import Observer, checksum

LOCK = read(ROOT / "protocols/generation-lock.json")
G = ROOT / "exports/gen3"
TARGETS = ("flooded_areas", "fire", "collapsed_building", "traffic_incident")
SHORT = ("flood", "fire", "collapse", "traffic")
NAMES = dict(zip(SHORT, TARGETS))
# IDs select immutable study recipes. Each specialist is paired only with its trained readout.
SYSTEMS = {
    "g3": ("region", "Generation 3 · Shared spatial", ("hires", "shared")),
    "g2": ("primary", "Generation 2 · Weighted", ("primary",)),
    "g1": ("g1", "Generation 1 · MobileNetV3", ("g1",)),
    "specialists": (
        "specialists",
        "Specialists + vehicle tracking",
        ("hires", "flood", "fire", "damage", "road"),
    ),
    "compact": ("compact", "Compact temporal", ("hires", "shared")),
    "plain": ("plain", "Scene-only control", ("hires", "scene")),
    "hires": ("hires", "High-resolution control", ("hires",)),
    "video": (
        "video",
        "Temporal specialists + vehicles",
        ("hires", "flood", "fire", "damage", "road"),
    ),
}
EXTRAS = Path(
    os.environ.get(
        "AIDER_STUDY_PACKAGES", "/opt/anaconda3/lib/python3.13/site-packages"
    )
)


def verified(file, expected):
    if sha256_file(file) != expected:
        raise ValueError(f"Study integrity check failed for {file.name}")
    return file


def check_files(paths):
    for rel in paths:
        verified(ROOT / rel, LOCK["files"][rel])


@lru_cache(1)
def recipe():
    check_files(["exports/gen3/decision.json"])
    lock = read(G / "decision.json")
    if lock["recipe"]["selected"] != SYSTEMS["g3"][0]:
        raise ValueError("Selected system differs from study lock")
    return lock["recipe"]


def rows(name):
    with (G / "tests" / (name + ".csv")).open() as f:
        for r in csv.DictReader(f):
            if r["scope"] == "uav" and r.get("task", "all") == "all":
                yield r["system"], r


@lru_cache(1)
def benchmarks():
    check_files(["exports/gen3/tests/alerts.csv", "exports/gen3/tests/macro.csv"])
    macro = dict(rows("macro"))
    return {
        k: dict(
            events=int(v["events"]),
            hits=int(v["detected"]),
            within_30s=int(v["within30"]),
            precision=float(v["precision"]),
            false_per_normal_hour=float(v["rate_normal"]),
            macro_f1=float(macro[k]["macro_f1"]),
        )
        for k, v in rows("alerts")
    }


def has_module(name):
    return PathFinder.find_spec(name, [*sys.path, str(EXTRAS)]) is not None


@lru_cache
def system_info(key):
    name, title, graphs = SYSTEMS[key]
    rules = recipe()["policy"][name]
    items = {g: LOCK["graphs"][g] for g in graphs}
    cuts = dict(zip(TARGETS, recipe()["cutoffs"][name], strict=True))
    dimensions = {"primary": "448 × 448", "g1": "320 × 320", "road": "384 × 640"}
    return dict(
        id=key,
        name=title,
        generation={
            "g1": "Generation 1",
            "g2": "Generation 2",
            "hires": "Generation 2",
        }.get(key, "Generation 3"),
        supported=list(TARGETS),
        input_size=" + ".join(
            dict.fromkeys(dimensions.get(g, "384 × 384") for g in graphs)
        ),
        size_bytes=sum(a["size_bytes"] for a in items.values()),
        sha256=LOCK["files"]["exports/gen3/decision.json"],
        components={k: v["sha256"] for k, v in items.items()},
        image_cutoffs=cuts,
        thresholds={NAMES[k]: v["threshold"] for k, v in rules.items()},
        policy={NAMES[k]: v for k, v in rules.items()},
        benchmark=benchmarks()[name],
        source="Study 03 · locked drone panel · 19 incidents · Flight evidence / Flight comparison",
        recipe=name,
        spatial=any(k in graphs for k in ("shared", "flood")),
        vehicles="road" in graphs,
        available=all((ROOT / a["path"]).is_file() for a in items.values()),
    )


def registry():
    from . import previous

    models = []
    local = not os.getenv("RENDER") and (G / "decision.json").exists()
    if local and all(has_module(k) for k in ("cv2", "sklearn", "pandas", "scipy")):
        for key in SYSTEMS:
            try:
                models.append(system_info(key))
            except (OSError, ValueError, KeyError):
                continue
    if local:
        ladi = previous.info()
        if not ladi["available"] and has_module("torch"):
            ladi["available"] = all(
                (previous._directory() / k).is_file() for k in previous.PINS
            )
        models.append(ladi)
    models.append(
        dict(
            id="aider",
            name="Original AIDER · YOLO11n",
            generation="Original",
            supported=list(TARGETS),
            size_bytes=(ASSETS / "emergency_verified.onnx").stat().st_size,
            sha256=ONNX,
            input_size="224 × 224",
            available=True,
            thresholds=dict.fromkeys(TARGETS, 0.75),
            policy_text="Two qualifying observations at 75% by default. Adjustable in settings.",
            benchmark=dict(
                events=6, hits=2, within_30s=2, precision=0.4, false_alerts=0
            ),
            source="Original center crop · six historical recordings · paired video pilot",
        )
    )
    return models


class Worker:
    """Serialize requests and retain lazy model sessions, without sharing a video decoder."""

    def __init__(self):
        self.lock = threading.Lock()
        self.proc = self.pipe = None

    def close(self):
        if self.pipe:
            self.pipe.close()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.pipe = self.proc = None

    def start(self):
        self.close()
        with _pair() as (a, b):
            env = dict(
                os.environ,
                PYTHONDONTWRITEBYTECODE="1",
                OMP_NUM_THREADS="1",
                OPENBLAS_NUM_THREADS="1",
                MKL_NUM_THREADS="1",
            )
            self.proc = subprocess.Popen(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "flight_lab.generation_worker",
                    str(b.fileno()),
                ],
                pass_fds=(b.fileno(),),
                cwd=ROOT,
                env=env,
                stdin=subprocess.DEVNULL,
            )
            self.pipe = Connection(a.detach())

    def call(self, request, im=None):
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                if im is None:
                    return
                if request["index"]:
                    raise ValueError("CPU process stopped. Resume the experiment.")
                self.start()
            try:
                self.pipe.send_bytes(json.dumps(request, allow_nan=False).encode())
                if im is not None:
                    self.pipe.send_bytes(im.tobytes())
                if not self.pipe.poll(75):
                    raise TimeoutError
                data = json.loads(self.pipe.recv_bytes())
            except (OSError, EOFError):
                self.close()
                raise ValueError(
                    "CPU worker interrupted. Resume the experiment."
                ) from None
            if data.get("error"):
                raise ValueError(data["error"])
            return data


@contextmanager
def _pair():
    a, b = socket.socketpair()
    with a, b:
        yield a, b


_worker = Worker()
atexit.register(_worker.close)


class Pipeline:
    def __init__(
        self,
        key,
        *,
        route=False,
        private=False,
        method="center",
        threshold=0.75,
        confirmations=2,
        detector=None,
    ):
        self.key = key
        self.token = uuid.uuid4().hex
        self.index = 0
        self.route = route
        self.private = private
        self.original = (
            Observer(method, threshold, confirmations, detector)
            if key == "aider"
            else None
        )
        self.shot = None

    def close(self):
        if self.index and not self.original:
            try:
                _worker.call(dict(close=self.token))
            except ValueError:
                pass
        self.index = 0

    def inspect(self, im, t, *, limit, delay=0.25, shot=0, visuals=True):
        start = time.perf_counter()
        if self.original:
            if self.shot is not None and shot != self.shot:
                c = self.original.confirm
                self.original = Observer(
                    self.original.mode, c.threshold, c.repeats, self.original.detector
                )
            self.shot = shot
            row, inputs, aux = self.original.inspect(im, t, limit=limit, delay=delay)
            row.update(
                positive=[] if row["winner"] == "normal" else [row["winner"]],
                review_flags=[],
                model_id=self.key,
            )
            data = dict(measurement=row, inputs=inputs, aux=aux, overlays={})
        else:
            im = im.convert("RGB")
            data = _worker.call(
                dict(
                    key=self.key,
                    token=self.token,
                    t=t,
                    shot=shot,
                    index=self.index,
                    limit=limit,
                    delay=delay,
                    route=self.route,
                    private=self.private,
                    visuals=visuals,
                    size=list(im.size),
                ),
                im,
            )
            if data["measurement"]["source_sha256"] != checksum(im):
                raise ValueError("Camera pixels changed on the way to the CPU worker")
        self.index += 1
        data["measurement"].update(
            shot=shot, wall_ms=(time.perf_counter() - start) * 1000
        )
        return data
