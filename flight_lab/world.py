"""Seeded, evaluator-side environment. Positions use meters east and north, origin at cell (0,0)."""

import random
from dataclasses import dataclass
from functools import lru_cache
from math import sin
from .geometry import STEP
from .core import ASSETS, read

THEMES = (
    "urban",
    "downtown",
    "residential",
    "forest",
    "park",
    "beach",
    "river",
    "floodplain",
    "highway",
)
TYPES = ("person", "fire", "traffic_incident", "flooded_areas", "collapsed_building")
# Ground mark dimensions in meters, including a prone search mannequin.
DIMENSIONS = {
    "person": (0.65, 1.75),
    "fire": (3.0, 3.0),
    "traffic_incident": (5.5, 3.0),
    "flooded_areas": (7.0, 7.0),
    "collapsed_building": (6.0, 5.0),
}
TRANSMIT = {"clear": 1.0, "haze": 0.52, "dusk": 0.65}


@lru_cache
def history():
    return read(ASSETS / "research" / "seattle.json")


def weights(n, key):
    v = history()[key][str(n)]
    return {(x, n - y - 1): v[y * n + x] for y in range(n) for x in range(n)}


def prior(n, historical):
    if historical:
        return weights(n, "grids")
    return {(x, y): 1 / n**2 for x in range(n) for y in range(n)}


@dataclass(frozen=True)
class Event:
    id: int
    label: str
    cell: tuple
    x: float
    y: float
    w: float
    h: float
    start: float
    end: float


@dataclass(frozen=True)
class Block:
    x: float
    y: float
    w: float
    h: float
    z: float
    kind: str
    color: str


@dataclass(frozen=True)
class Site:
    ground: str
    blocks: tuple
    people: tuple


def generate(cfg, transfer=False):
    # Non-overlapping PRNG streams. Never draw again on a miss.
    r = random.Random(cfg.seed + 13)
    start = cfg.start or (r.randrange(cfg.n), r.randrange(cfg.n), 90 * r.randrange(4))
    r = random.Random(cfg.seed + 811)
    if cfg.locations is not None:
        cells = cfg.locations
    else:
        p = weights(cfg.n, "test_grids") if transfer else prior(cfg.n, False)
        cells = []
        for i in range(cfg.count):
            label = TYPES[i % len(TYPES)] if cfg.target == "mixed" else cfg.target
            allowed = {
                k: v
                for k, v in p.items()
                if at(cfg, *k).ground != "water" or label == "person"
            }
            if label == "traffic_incident":
                roads = {
                    k: v
                    for k, v in allowed.items()
                    if at(cfg, *k).ground in {"street", "road", "motorway", "trail"}
                }
                allowed = roads or allowed
            elif label == "collapsed_building":
                building = {
                    k: v
                    for k, v in allowed.items()
                    if any(b.kind == "building" for b in at(cfg, *k).blocks)
                }
                allowed = building or allowed
            choice = r.choices(list(allowed), weights=list(allowed.values()))[0]
            cells.append(choice)
            del p[choice]
    events = []
    for i, (x, y) in enumerate(cells):
        label = TYPES[i % len(TYPES)] if cfg.target == "mixed" else cfg.target
        w, h = DIMENSIONS[label]
        onset = cfg.onset + cfg.spacing * i
        events.append(
            Event(
                i,
                label,
                (x, y),
                x * STEP + r.uniform(-1, 1),
                y * STEP + r.uniform(-1, 1),
                w * cfg.scale,
                h * cfg.scale,
                onset,
                min(cfg.budget, onset + cfg.duration),
            )
        )
    return (start[:2], start[2]), tuple(events)


@lru_cache(maxsize=48000)
def site(terrain, n, layout, crowd, obstruction, x, y):
    r = random.Random(layout * 10**6 + (y + 100) * 1000 + x + 100)
    a, b = layout % 4, (layout // 4) % 4
    urban = terrain in {"urban", "downtown", "residential", "floodplain"}
    highway = terrain == "highway"
    cx = round(n * 0.46 + sin(y * 0.54 + a) * n * 0.09)
    lake = ((x - n * 0.25) / (n * 0.19)) ** 2 + ((y - n * 0.22) / (n * 0.14)) ** 2 < 1
    water = (
        terrain == "beach"
        and x < cx - 1
        or terrain in {"river", "floodplain"}
        and (abs(cx - x) <= 1 or lake)
    )
    if water:
        ground = "water"
    elif urban and ((x + a) % 4 == 0 or (y + b) % 4 == 0):
        ground = "street" if (x + a) % 4 == 0 else "road"
    elif highway and abs(y - n // 2) <= 1:
        ground = "motorway"
    elif terrain == "beach" and x < cx + 2:
        ground = "sand"
    elif terrain in {"park", "forest", "river"} and (x == cx + 2 or y == n // 2):
        ground = "trail"
    else:
        ground = "grass"
    blocks = []
    people = []
    px, py = x * STEP, y * STEP
    if ground == "grass":
        p = {
            "urban": 0.83,
            "downtown": 0.97,
            "residential": 0.6,
            "floodplain": 0.51,
        }.get(terrain, 0.02)
        if r.random() < p:
            z = (4 + 5 * r.random()) if terrain == "downtown" else 2.5 + 2 * r.random()
            blocks.append(
                Block(
                    px + r.choice([-2.3, 2.3]),
                    py + r.uniform(-1, 1),
                    3.7,
                    5.9,
                    z,
                    "building",
                    r.choice(["#a36a51", "#818991", "#bfaa8f", "#c4bcae", "#6a6765"]),
                )
            )
        trees = 3 if terrain == "forest" else 2 if terrain in {"park", "river"} else 1
        for _ in range(trees):
            if r.random() < obstruction * (1.8 if terrain == "forest" else 1):
                rad = r.uniform(1.7, 3.5)
                blocks.append(
                    Block(
                        px + r.uniform(-3.4, 3.4),
                        py + r.uniform(-3.4, 3.4),
                        rad,
                        rad,
                        r.uniform(2, 5),
                        "tree",
                        r.choice(["#4b6c42", "#3b5d37", "#547445", "#43643a"]),
                    )
                )
    if ground in {"street", "road", "motorway"} and r.random() < (
        0.78 if highway else 0.38
    ):
        v = ground == "street"
        blocks.append(
            Block(
                px + (2 if v else 0),
                py + (0 if v else 2),
                1.65 if v else 3.45,
                3.45 if v else 1.65,
                1.25,
                "car",
                r.choice(["#c9cfd0", "#356193", "#d7d1bc", "#7c4440"]),
            )
        )
    if ground != "water" and r.random() < crowd * 0.12:
        people = [
            (px + r.uniform(-3, 3), py + r.uniform(-3, 3))
            for _ in range(r.randint(1, crowd + 1))
        ]
    return Site(ground, tuple(blocks), tuple(people))


def at(cfg, x, y):
    return site(cfg.terrain, cfg.n, cfg.layout, cfg.crowd, cfg.obstruction, x, y)


def obstacles(cfg, cam):
    (x0, x1), (y0, y1) = cam.limits(cfg.n, 2)
    return [
        b for y in range(y0, y1) for x in range(x0, x1) for b in at(cfg, x, y).blocks
    ]


def clear(cam, x, y, blocks):
    # Slab intersection between ground and the camera, including occupied surfaces.
    for b in blocks:
        dz = min(0.94, b.z / cam.z)
        dx, dy = (cam.x - x) * dz, (cam.y - y) * dz
        a, c = x - b.x, y - b.y
        if (
            abs(a + dx / 2) > (b.w + abs(dx)) / 2
            or abs(c + dy / 2) > (b.h + abs(dy)) / 2
        ):
            continue
        lo, hi = 0.0, 1.0
        for offset, d, w in [(a, dx, b.w), (c, dy, b.h)]:
            if abs(d) < 1e-10:
                continue
            t1, t2 = (-w / 2 - offset) / d, (w / 2 - offset) / d
            lo = max(lo, min(t1, t2))
            hi = min(hi, max(t1, t2))
        if lo <= hi:
            return False
    return True


def checks(cfg, cam, events, t, blocks):
    evidence = []
    for e in events:
        if not e.start <= t < e.end:
            continue
        raw = crop = 0
        dist = cam.range(e.x, e.y)
        _, _, z = cam.project(e.x, e.y)
        if z > 0:
            for i in range(-2, 3):
                for j in range(-2, 3):
                    x, y = e.x + i * e.w / 5, e.y + j * e.h / 5
                    a, b, _ = cam.project(x, y)
                    if (
                        0 <= a < cam.width
                        and 0 <= b < cam.height
                        and clear(cam, x, y, blocks)
                    ):
                        raw += 1
                        crop += cam.left <= a < cam.right
        # Ground surface foreshortening from the pinhole projection Jacobian.
        px = (
            cam.focal**2
            * cam.z
            * e.w
            * e.h
            / max(0.01, z) ** 3
            * (224 / cam.height) ** 2
        )
        effective = px * crop / 25 * TRANSMIT[cfg.condition] * cfg.light
        evidence.append(
            dict(
                id=e.id,
                range_m=round(dist, 3),
                physical=raw > 0,
                crop=crop > 0,
                sufficient=crop >= 10 and effective >= 60,
                source_points=raw,
                crop_points=crop,
                contrast_pixels=round(effective, 2),
            )
        )
    return evidence


def exposure(cfg, cam, blocks):
    # Four-by-four quadrature per cell, clipped to actual map bounds.
    (x0, x1), (y0, y1) = cam.limits(cfg.n, 1)
    full = set()
    crop = set()
    for i in range(x0 * 4, x1 * 4):
        for j in range(y0 * 4, y1 * 4):
            x, y = ((v + 0.5) / 4 - 0.5 for v in (i, j))
            a, b, _ = cam.project(x * STEP, y * STEP)
            if (
                0 <= a < cam.width
                and 0 <= b < cam.height
                and clear(cam, x * STEP, y * STEP, blocks)
            ):
                idx = j * 4 * cfg.n + i
                full.add(idx)
                if cam.left <= a < cam.right:
                    crop.add(idx)
    return full, crop
