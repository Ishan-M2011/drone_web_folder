"""North-up pinhole views of a flat orthomosaic, with no added objects or labels."""

import math
import random

import numpy as np
from PIL import Image


# Estimated simulation settings, with server limits for a single interactive flight.
LIMITS = {
    "fov_deg": (72, 20, 110),
    "tilt_deg": (0, 0, 55),
    "altitude_m": (100, 10, 250),
    "resolution": (960, 224, 1920),
    "speed_mps": (12, 0.5, 50),
    "delay_s": (0.25, 0, 30),
    "uncertainty_m": (0, 0, 10),
    "sensor_range_m": (30, 0, 300),
    "offset_m": (0, -10, 10),
    "budget_s": (90, 1, 1800),
    "sample_s": (1, 0.1, 60),
    "overlap": (0.25, 0, 0.8),
    "accel_mps2": (3, 0.1, 30),
}
DEFAULTS = {k: v[0] for k, v in LIMITS.items()}
FULL = (0.0, 0.0, 1.0, 1.0)
# Heat and coverage overlays use 24 x 24 cells. The union is measured more finely.
GRID = 24


def settings(values):
    if not isinstance(values, dict) or values.keys() - LIMITS.keys():
        raise ValueError("Unknown aerial calibration field.")
    result = DEFAULTS | values
    for key, value in result.items():
        _, low, high = LIMITS[key]
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError(f"{key} must be between {low} and {high}.")
    if int(result["resolution"]) != result["resolution"]:
        raise ValueError("Resolution must be a whole pixel width.")
    result["resolution"] = int(result["resolution"])
    if result["delay_s"] > result["budget_s"]:
        raise ValueError("The first score would arrive after the flight budget.")
    return result


def box(value):
    if (
        not isinstance(value, (tuple, list))
        or len(value) != 4
        or not all(type(v) in (float, int) and 0 <= v <= 1 for v in value)
        or value[0] >= value[2]
        or value[1] >= value[3]
    ):
        raise ValueError(
            "Expected a normalized, nonempty [left, top, right, bottom] box."
        )
    return tuple(value)


class Camera:
    def __init__(self, scene, cfg, seed):
        self.span = scene["width_m"]
        self.gsd = scene["gsd_m"]
        self.width = cfg["resolution"]
        self.height = round(self.width * 9 / 16)
        self.k = 2 * math.tan(math.radians(cfg["fov_deg"]) / 2)
        self.v = self.k * self.height / self.width
        tilt = math.radians(cfg["tilt_deg"])
        self.c, self.s = math.cos(tilt), math.sin(tilt)
        self.offset = cfg["offset_m"]
        self.altitude = cfg["altitude_m"]
        # A single correlated range error for an altitude-hold controller. Identical
        # across paired strategies. Out-of-range sensing cannot correct altitude.
        self.in_range = self.altitude <= cfg["sensor_range_m"]
        if self.in_range:
            sigma = cfg["uncertainty_m"]
            error = random.Random(f"range:{seed}").gauss(0, sigma)
            bound = min(2 * sigma, 0.5 * self.altitude)
            self.altitude -= max(-bound, min(bound, error))

        if self.c <= self.s * self.v / 2:
            raise ValueError(
                "Top camera rays reach the horizon. Reduce tilt or field of view."
            )
        left, top = self.ground(0, 0)
        _, bottom = self.ground(1, 1)
        self.field_height = bottom - top
        # The aircraft and all four corners must stay within the real photo.
        low = (-left, max(0, -top))
        high = (self.span + left, min(self.span, self.span - bottom))
        space = [b - a for a, b in zip(low, high)]
        if min(space) < 0:
            raise ValueError(
                "View exceeds the photograph. Lower altitude, tilt or field of view."
            )
        # Two lattice edges normally separate successive sweep captures. Bound the
        # graph at 49 x 49 positions even for tiny or nearly coincident footprints.
        stride = self.field_height * (1 - cfg["overlap"])
        self.step = max(self.span / 48, min(stride / 2, max(space) / 2))
        self.shape = tuple(math.floor(d / self.step + 1e-9) + 1 for d in space)
        self.origin = tuple(
            start + (d - (n - 1) * self.step) / 2
            for start, d, n in zip(low, space, self.shape)
        )
        # Keep the airframe lattice independent of a mount displacement whenever
        # possible. Merely moving the airframe to cancel the offset hides its effect.
        y = self.origin[1] - self.offset
        end = high[1] - (self.shape[1] - 1) * self.step
        self.origin = (self.origin[0], max(low[1], min(y, end)))
        self.sub = max(8, min(32, math.ceil(4 * self.span / self.field_height / GRID)))
        self.samples = self.sub * GRID
        self.axis = (np.arange(self.samples) + 0.5) * self.span / self.samples

    def ground(self, u, v):
        """Ground offsets in metres, relative to aircraft. East right, south down."""
        f = (0.5 - v) * self.v
        d = self.c - f * self.s
        return (
            self.altitude * (u - 0.5) * self.k / d,
            -self.offset - self.altitude * (self.s + f * self.c) / d,
        )

    def pose(self, cell):
        return tuple(a + n * self.step for a, n in zip(self.origin, cell))

    def normalized(self, cell):
        return [q / self.span for q in self.pose(cell)]

    def polygon(self, cell, crop=FULL):
        left, top, right, bottom = crop
        x, y = self.pose(cell)
        poly = []
        for u, v in ((left, top), (right, top), (right, bottom), (left, bottom)):
            dx, dy = self.ground(u, v)
            poly.append([min(1.0, max(0.0, p / self.span)) for p in (x + dx, y + dy)])
        return poly

    def capture(self, image, cell):
        x, y = self.pose(cell)
        y -= self.offset
        # The same output-to-ground homography as ground(), in image pixels.
        h, k, c, s = self.altitude, self.k, self.c, self.s
        d0 = c - s * self.v / 2
        dx = k / self.width
        denom = d0 * self.gsd
        coeffs = (
            h * dx / denom,
            x * s * dx / denom,
            (x * d0 - h * k / 2) / denom,
            0.0,
            (y * s + h * c) * dx / denom,
            (y * d0 - h * (s + self.v * c / 2)) / denom,
            0.0,
            s * dx / d0,
        )
        return image.transform(
            (self.width, self.height),
            Image.Transform.PERSPECTIVE,
            coeffs,
            resample=Image.Resampling.BILINEAR,
        )

    def indices(self, cell, crop=FULL):
        """Subcell centers in the projected trapezoid. No map pixels are consulted."""
        p = self.polygon(cell, crop)
        x0, x1 = self.axis.searchsorted(
            [min(a[0] for a in p) * self.span, max(a[0] for a in p) * self.span]
        )
        y0, y1 = self.axis.searchsorted([p[0][1] * self.span, p[2][1] * self.span])
        if y0 == y1 or x0 == x1:
            return np.empty(0, dtype=np.intp)
        # Left and right edges are linear functions of projected northing.
        t = (self.axis[y0:y1] / self.span - p[0][1]) / (p[2][1] - p[0][1])
        left = p[0][0] + t * (p[3][0] - p[0][0])
        right = p[1][0] + t * (p[2][0] - p[1][0])
        x = self.axis[x0:x1] / self.span
        iy, ix = np.nonzero((left[:, None] <= x) & (x < right[:, None]))
        return (iy + y0) * self.samples + ix + x0

    def fractions(self, indices):
        y, x = np.divmod(indices, self.samples)
        cells = (y // self.sub) * GRID + x // self.sub
        return np.bincount(cells, minlength=GRID * GRID) / (self.sub**2)
