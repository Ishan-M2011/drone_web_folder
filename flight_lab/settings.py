"""Profile versions, input limits and experiment configuration."""

from __future__ import annotations

import json
import math
import os
import uuid
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parent
LOCAL = Path(os.environ.get("FLIGHT_LAB_HOME", ROOT / "local"))
PACKS = Path(os.environ.get("FLIGHT_LAB_PACKS", ROOT / "packs"))
HARDWARE = [
    "F450 quadcopter",
    "Pixhawk PX4 2.4.8",
    "4 × RS2205 2300KV",
    "4 × 40A ESC",
    "LiPo battery",
    "Raspberry Pi 4",
    "OV5647 camera",
    "HC-SR04 distance sensor",
    "FlySky FS-i6 + FS-iA6B",
]
SOURCES = {"measured", "manufacturer-specified", "estimated", "unknown"}
# key, label, unit, default, minimum, maximum, role
DEFINITIONS = [
    ("mass_g", "Takeoff mass", "g", None, 1, 100000, "Recorded for physical calibration"),
    ("speed_mps", "Cruise speed", "m/s", 5, 0.1, 50, "Flight time and planner cost"),
    ("accel_mps2", "Acceleration", "m/s²", 2, 0.1, 30, "Flight time and planner cost"),
    ("braking_m", "Stopping distance at cruise", "m", 3, 0.05, 200, "Flight time and planner cost"),
    ("turn_dps", "Yaw rate", "°/s", 90, 1, 720, "Turn time and planner cost"),
    ("sample_s", "Camera sampling interval", "s", 1, 0.05, 60, "Minimum interval between samples"),
    (
        "delay_s",
        "Pi 4 inference delay",
        "s",
        0.25,
        0,
        60,
        "Simulated time from capture to score delivery",
    ),
    ("budget_s", "Default flight budget", "s", 90, 0.1, 7200, "Scenario Builder starting budget"),
    ("tilt_deg", "Camera down tilt", "°", 55, 1, 90, "Preferred pack tilt"),
    (
        "hfov_deg",
        "Horizontal lens field of view",
        "°",
        66,
        1,
        170,
        "Requires matching rendered calibration",
    ),
    ("capture_width", "Capture width", "px", 384, 1, 16384, "Requires matching pack resolution"),
    ("capture_height", "Capture height", "px", 256, 1, 16384, "Requires matching pack resolution"),
    (
        "offset_forward_m",
        "Camera forward offset",
        "m",
        0,
        -5,
        5,
        "Requires matching pack extrinsics",
    ),
    ("offset_right_m", "Camera right offset", "m", 0, -5, 5, "Requires matching pack extrinsics"),
    ("offset_up_m", "Camera vertical offset", "m", 0, -5, 5, "Requires matching pack extrinsics"),
    (
        "capacity_mah",
        "Battery capacity",
        "mAh",
        None,
        1,
        100000,
        "Measured energy and reserve check",
    ),
    ("reserve_pct", "Battery reserve", "%", None, 0, 99, "Measured energy and reserve check"),
    ("voltage_v", "Mean loaded voltage", "V", None, 1, 100, "Measured energy and reserve check"),
    ("current_a", "Mean flight current", "A", None, 0.01, 500, "Measured energy and reserve check"),
    (
        "propellers",
        "Propeller specification",
        "",
        None,
        None,
        None,
        "Recorded for physical calibration",
    ),
]
SCHEMA = {
    k: dict(
        label=label,
        unit=unit,
        min=lo,
        max=hi,
        effect=effect,
        type="text" if lo is None else "number",
        default=value,
    )
    for k, label, unit, value, lo, hi, effect in DEFINITIONS
}
BASE = {
    "id": "f450-v1",
    "name": "F450 · starting profile",
    "version": "f450-v1",
    "fields": {
        k: dict(value=s["default"], source="estimated" if s["default"] is not None else "unknown")
        for k, s in SCHEMA.items()
    },
}
DEFAULTS = dict(
    seed=42,
    confidence=0.75,
    confirmations=2,
    overlap=0.35,
    iterations=48,
    depth=3,
    budget_s=90,
    strategy="grid",
    profile="f450-v1",
    start=[0, 0],
    heading=0,
)


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    try:
        temp.write_text(json.dumps(value, allow_nan=False, separators=(",", ":")))
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def profiles():
    return [BASE] + [json.loads(p.read_text()) for p in sorted((LOCAL / "profiles").glob("*.json"))]


def save_profile(name, fields):
    if not name.strip() or len(name) > 90:
        raise ValueError("Enter a profile name of 1–90 characters.")
    result = {}
    for k, s in SCHEMA.items():
        f = fields.get(k, {})
        value, source = f.get("value"), f.get("source", "unknown")
        if source not in SOURCES:
            raise ValueError(f"{s['label']} needs a valid source.")
        if value in (None, "") or source == "unknown":
            result[k] = dict(value=None, source="unknown")
            continue
        if s["type"] == "number":
            value = float(value)
            if not math.isfinite(value) or not s["min"] <= value <= s["max"]:
                raise ValueError(f"{s['label']} must be between {s['min']} and {s['max']}.")
            if k.startswith("capture_") and not value.is_integer():
                raise ValueError("Resolution requires whole pixels.")
        else:
            value = str(value)[:160]
        result[k] = dict(value=value, source=source)
    key = uuid.uuid4().hex[:12]
    profile = dict(id=key, version=key, name=name.strip(), fields=result)
    save_json(LOCAL / "profiles" / f"{key}.json", profile)
    return profile


class RunSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    pack: str
    variant: str
    profile: str = "f450-v1"
    start: tuple[int, int] = (0, 0)
    heading: float = 0
    altitude: float = 18
    tilt: float = 55
    bounds: tuple[int, int, int, int] | None = None
    seed: int = Field(default=42, ge=0, le=2147483647)
    budget_s: float = Field(default=90, ge=0.1, le=7200)
    strategy: Literal["grid", "greedy", "mcts", "all"] = "grid"
    confidence: float = Field(default=0.75, gt=0, le=1)
    confirmations: int = Field(default=2, ge=1, le=20)
    overlap: float = Field(default=0.35, ge=0, lt=1)
    iterations: int = Field(default=48, ge=1, le=1000)
    depth: int = Field(default=3, ge=1, le=8)
    protocol: str | None = None
