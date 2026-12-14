"""Public navigation geometry. Coordinates are in grid cells unless suffixed with units."""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass
from functools import lru_cache

DIRECTIONS = ((0, 1, 0), (1, 0, 90), (0, -1, 180), (-1, 0, 270))


@dataclass(frozen=True)
class Navigation:
    cells: frozenset[tuple[int, int]]
    step_m: float
    hfov: float
    aspect: float
    altitude: float
    tilt: float
    offsets: tuple[float, float, float]
    headings: tuple[int, ...]

    @lru_cache(maxsize=4096)
    def path(self, start, goal):
        queue = [(0, 0, start)]
        costs = {start: 0}
        parents = {}
        while queue:
            _, cost, cell = heapq.heappop(queue)
            if cost != costs[cell]:
                continue
            if cell == goal:
                steps = []
                while cell != start:
                    cell, step, yaw = parents[cell]
                    steps.append((step, yaw))
                return tuple(reversed(steps))
            for dx, dy, yaw in DIRECTIONS:
                p = (cell[0] + dx, cell[1] + dy)
                if p not in self.cells or cost + 1 >= costs.get(p, math.inf):
                    continue
                costs[p] = cost + 1
                parents[p] = (cell, p, yaw)
                distance = abs(p[0] - goal[0]) + abs(p[1] - goal[1])
                heapq.heappush(queue, (cost + 1 + distance, cost + 1, p))
        return None

    def polygon(self, cell, heading):
        # Intersect pinhole corner rays with z=0, then rotate to map axes.
        yaw, tilt = map(math.radians, (heading, self.tilt))
        fx, fy = math.sin(yaw), math.cos(yaw)
        rx, ry = fy, -fx
        off_f, off_r, off_z = self.offsets
        kx = math.tan(math.radians(self.hfov) / 2)
        ky = kx / self.aspect
        points = []
        for u, v in ((-kx, -ky), (kx, -ky), (kx, ky), (-kx, ky)):
            down = math.sin(tilt) - v * math.cos(tilt)
            if down <= 0:
                raise ValueError("Camera rays must intersect the ground within this pack.")
            scale = (self.altitude + off_z) / down
            f = off_f + scale * (math.cos(tilt) + v * math.sin(tilt))
            r = off_r + scale * u
            points.append(
                (
                    cell[0] + (fx * f + rx * r) / self.step_m,
                    cell[1] + (fy * f + ry * r) / self.step_m,
                )
            )
        return points

    @lru_cache(maxsize=4096)
    def footprint(self, cell, heading):
        polygon = self.polygon(cell, heading)

        def inside(p):
            signs = [
                (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
                for a, b in zip(polygon, polygon[1:] + polygon[:1])
            ]
            return min(signs) >= -1e-9 or max(signs) <= 1e-9

        return frozenset(p for p in self.cells if inside(p))


def turn_time(first, last, rate):
    return abs((last - first + 180) % 360 - 180) / rate


@dataclass(frozen=True)
class Timing:
    speed: float
    acceleration: float
    braking: float
    yaw_rate: float
    sample: float
    delay: float

    def segments(self, distance):
        decel = self.speed**2 / (2 * self.braking)
        peak = min(self.speed, math.sqrt(2 * distance / (1 / self.acceleration + 1 / decel)))
        ta, tb = peak / self.acceleration, peak / decel
        coast = max(0, (distance - 0.5 * peak * (ta + tb)) / peak)
        return peak, ta, coast, tb

    def distance_at(self, distance, t):
        peak, ta, tc, tb = self.segments(distance)
        if t <= ta:
            return 0.5 * self.acceleration * t * t
        if t <= ta + tc:
            return peak * (t - 0.5 * ta)
        return distance - 0.5 * peak / tb * max(0, ta + tc + tb - t) ** 2

    def passage(self, n, old_heading, heading):
        return turn_time(old_heading, heading, self.yaw_rate) + sum(self.segments(n)[1:])

    def sample_cost(self, travel):
        # From one score delivery to the next. Waiting for the sensor may overlap travel.
        return max(travel + self.delay, self.sample)

    def path_cost(self, nav, path, heading):
        elapsed = 0.0
        for _, new_heading in path:
            elapsed += self.sample_cost(self.passage(nav.step_m, heading, new_heading))
            heading = new_heading
        return elapsed
