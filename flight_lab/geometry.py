"""Public sensor and navigation geometry. The policy never receives scenario objects."""

from __future__ import annotations
from math import tan, sin, cos, radians, sqrt
from typing import Literal
from functools import lru_cache
from dataclasses import dataclass
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .navigation import Navigation

STEP = 9.0
HEADINGS = (0, 90, 180, 270)
PROFILES = {
    "mass": ("Total mass", "g", None, 100, 10000),
    "force": ("Net horizontal force model", "N", None, 0.1, 30),
    "hfov": ("Horizontal field of view", "°", 66, 35, 95),
    "tilt": ("Down from horizontal", "°", 72, 45, 90),
    "width": ("Image width", "px", 480, 224, 1920),
    "height": ("Image height", "px", 270, 224, 1080),
    "forward": ("Camera forward", "m", 0, -1, 1),
    "right": ("Camera right", "m", 0, -1, 1),
    "up": ("Camera vertical", "m", 0, -1, 1),
    "delay": ("Pi processing", "s", 0.25, 0, 4),
    "acquire": ("Camera acquisition", "s", 0.08, 0, 2),
    "radio": ("Notification transit", "s", 0.1, 0, 5),
    "range_limit": ("Validated sensor range", "m", None, 0.1, 10),
    "bias": ("Range reading minus reference", "m", None, -1, 1),
    "sigma": ("Range standard deviation", "m", None, 0, 1),
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Measurement(Strict):
    value: float | None
    source: Literal[
        "measured", "calculated", "manufacturer-specified", "estimated", "unavailable"
    ]


class Calibration(Strict):
    readings: dict[str, Measurement] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_readings(self):
        for k, r in self.readings.items():
            if k not in PROFILES:
                raise ValueError("Unknown profile key")
            if r.value is None:
                if r.source != "unavailable" or PROFILES[k][2] is not None:
                    raise ValueError("Missing profile value")
            elif (
                r.source == "unavailable"
                or not PROFILES[k][3] <= r.value <= PROFILES[k][4]
                or k in ("width", "height")
                and not r.value.is_integer()
            ):
                raise ValueError("Invalid profile value for " + k)
        if not 1 <= self["width"] / self["height"] <= 2.4:
            raise ValueError("Use a landscape camera between 1:1 and 2.4:1")
        if self["tilt"] < 50 and self["hfov"] > 82:
            raise ValueError("Camera too close to the horizon")
        return self

    def __getitem__(self, k):
        return self.readings[k].value if k in self.readings else PROFILES[k][2]

    def acceleration(self):
        if self["mass"] and self["force"]:
            return min(5, self["force"] * 1000 / self["mass"])
        return 2.0

    def clearance(self, alt):
        # Conservative two-sigma lower range. An absent or out-of-range device supplies no correction.
        if (
            self["range_limit"] is None
            or alt > self["range_limit"]
            or self["bias"] is None
            or self["sigma"] is None
        ):
            return None
        return max(0.0, alt + self["bias"] - 2 * self["sigma"])


class Setup(Strict):
    n: Literal[10, 20, 30] = 20
    terrain: Literal[
        "urban",
        "downtown",
        "residential",
        "forest",
        "park",
        "beach",
        "river",
        "floodplain",
        "highway",
    ] = "residential"
    condition: Literal["clear", "haze", "dusk"] = "clear"
    layout: int = Field(132, ge=0, le=2147483647)
    seed: int = Field(17, ge=0, le=2147483647)
    count: int = Field(1, ge=0, le=5)
    target: Literal[
        "person",
        "fire",
        "flooded_areas",
        "traffic_incident",
        "collapsed_building",
        "mixed",
    ] = "person"
    scale: float = Field(1, ge=0.5, le=2)
    crowd: int = Field(1, ge=0, le=5)
    obstruction: float = Field(0.4, ge=0, le=1)
    light: float = Field(1, ge=0.5, le=1.3)
    altitude: float = Field(18, ge=6, le=55)
    speed: float = Field(5, ge=1, le=12)
    budget: float = Field(90, ge=15, le=240)
    camera: Calibration = Field(default_factory=Calibration)
    # Optional exploration-only start and scheduled event windows, seconds.
    start: tuple[int, int, int] | None = None
    onset: float = Field(0, ge=0, le=230)
    spacing: float = Field(0, ge=0, le=45)
    duration: float = Field(240, ge=1, le=240)
    locations: tuple[tuple[int, int], ...] | None = None

    @model_validator(mode="after")
    def limits(self):
        if self.start and (
            self.start[2] not in HEADINGS
            or not all(0 <= v < self.n for v in self.start[:2])
        ):
            raise ValueError("Invalid start")
        if self.locations is not None and (
            len(self.locations) != self.count
            or len(set(self.locations)) != self.count
            or any(not 0 <= k < self.n for p in self.locations for k in p)
        ):
            raise ValueError("Invalid target cells")
        if self.count and self.onset + self.spacing * (self.count - 1) >= self.budget:
            raise ValueError("All events must start inside the budget")
        return self

    def nav(self):
        c = self.camera
        return navigation(
            self.n,
            c["hfov"],
            c["width"] / c["height"],
            self.altitude,
            c["tilt"],
            (c["forward"], c["right"], c["up"]),
        )

    def delay(self):
        return self.camera["delay"] + self.camera["acquire"]

    def timing(self):
        from .navigation import Timing

        # If short-range sensing is active, use conservative clearance in the low-altitude speed cap.
        estimate = self.camera.clearance(self.altitude)
        speed = (
            self.speed if estimate is None else min(self.speed, max(1, estimate * 0.6))
        )
        accel = self.camera.acceleration()
        return Timing(speed, accel, speed**2 / (2 * accel), 90, 1, self.delay())


@lru_cache(maxsize=24)
def navigation(n, fov, aspect, altitude, tilt, offsets):
    return Navigation(
        frozenset((x, y) for x in range(n) for y in range(n)),
        STEP,
        fov,
        aspect,
        altitude,
        tilt,
        offsets,
        HEADINGS,
    )


@dataclass(frozen=True)
class Camera:
    nav: Navigation
    cell: tuple
    yaw: int
    width: int
    height: int

    def __post_init__(self):
        theta = radians(self.yaw)
        a = radians(self.nav.tilt)
        f, r, z = self.nav.offsets
        u, v = round(sin(theta), 10), round(cos(theta), 10)
        step = self.nav.step_m
        focal = self.width / 2 / tan(radians(self.nav.hfov) / 2)
        rw = int(224 * self.width / self.height)
        lo = round((rw - 224) / 2)
        for k, val in dict(
            u=u,
            v=v,
            ct=cos(a),
            st=sin(a),
            focal=focal,
            x=self.cell[0] * step + u * f + v * r,
            y=self.cell[1] * step + v * f - u * r,
            z=self.nav.altitude + z,
            left=lo * self.width / rw,
            right=(lo + 224) * self.width / rw,
        ).items():
            object.__setattr__(self, k, val)

    def project(self, x, y, z=0):
        a, b, h = x - self.x, y - self.y, self.z - z
        forward = self.u * a + self.v * b
        depth = self.ct * forward + self.st * h
        if depth <= 0.01:
            return -1e6, -1e6, depth
        k = self.focal / depth
        return (
            self.width / 2 + k * (self.v * a - self.u * b),
            self.height / 2 + k * (self.ct * h - self.st * forward),
            depth,
        )

    def polygon(self, crop=False):
        full = self.nav.polygon(self.cell, self.yaw)
        if not crop:
            return full

        def edge(a, b, f):
            return tuple(x + (y - x) * f / self.width for x, y in zip(full[a], full[b]))

        return [
            edge(0, 1, self.left),
            edge(0, 1, self.right),
            edge(3, 2, self.right),
            edge(3, 2, self.left),
        ]

    def limits(self, n, pad=0):
        poly = self.polygon()
        return [
            (
                max(0, int(min(p[i] for p in poly) - pad)),
                min(n, int(max(p[i] for p in poly) + pad) + 1),
            )
            for i in (0, 1)
        ]

    def range(self, x, y):
        return sqrt((x - self.x) ** 2 + (y - self.y) ** 2 + self.z**2)


def camera(cfg, cell, yaw):
    p = cfg.camera
    return Camera(cfg.nav(), cell, yaw, int(p["width"]), int(p["height"]))
