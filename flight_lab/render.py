"""CPU pinhole renderer, textured ground plane and projected static solids."""

import random
from math import sin
from functools import lru_cache
import numpy as np
from PIL import Image, ImageDraw, ImageColor, ImageEnhance
from .geometry import STEP, camera
from .world import site, at, obstacles

METERS = 6
T = int(STEP * METERS)
PALETTE = dict(
    grass="#8b9b64",
    water="#46818c",
    street="#696d6c",
    road="#696d6c",
    motorway="#56585d",
    sand="#dcc59a",
    trail="#b4aa83",
)


def tone(c, s):
    return tuple(min(255, int(v * s)) for v in ImageColor.getrgb(c))


@lru_cache(maxsize=3)
def ground(terrain, n, layout, crowd, obstruction):
    # The texture runs south to north. Camera transform performs the vertical inversion.
    image = Image.new("RGB", (T * n, T * n))
    d = ImageDraw.Draw(image)
    rng = random.Random(layout)
    stuff = []
    for j in range(n):
        for i in range(n):
            tile = site(terrain, n, layout, crowd, obstruction, i, j)
            g = tile.ground
            c = PALETTE[g] if g != "grass" or terrain != "forest" else "#55683e"
            x, y = i * T, j * T
            d.rectangle((x, y, x + T, y + T), tone(c, rng.uniform(0.95, 1.04)))
            if g in ("street", "road", "motorway", "trail"):
                vertical = g == "street"

                def line(a, b, c, color, width=1):
                    p = [
                        (x + s, y + c) if not vertical else (x + c, y + s)
                        for s in (a, b)
                    ]
                    d.line(p, color, width)

                for offset in (2, T - 3):
                    line(
                        0,
                        T,
                        offset,
                        "#b2b1a4" if g != "trail" else "#7f915a",
                        4 if g != "motorway" else 1,
                    )
                if g != "trail":
                    line(0, T // 3, T // 2, "#ece4bb")
                    line(T // 2, T * 5 // 6, T // 2, "#ece4bb")
            elif g in ("water", "sand"):
                for _ in range(30):
                    a, b = x + rng.randrange(T), y + rng.randrange(T)
                    d.line(
                        (a, b, a + rng.randrange(7), b), tone(c, rng.uniform(0.8, 1.23))
                    )
            elif g == "grass":
                for _ in range(22):
                    a, b = x + rng.randrange(T), y + rng.randrange(T)
                    d.ellipse((a, b, a + 3, b + 3), tone(c, rng.uniform(0.78, 1.14)))
            stuff.extend(tile.blocks)
    shadow = ImageDraw.Draw(image, "RGBA")
    for b in stuff:
        x, y = (b.x + STEP / 2) * METERS, (b.y + STEP / 2) * METERS
        w, h = b.w * METERS / 2, b.h * METERS / 2
        z = b.z * METERS * 0.65
        shadow.polygon(
            [
                (x - w, y - h),
                (x + w, y - h),
                (x + w, y + h),
                (x + w - z, y + h + z),
                (x - w - z, y + h + z),
                (x - w - z, y - h + z),
            ],
            (20, 28, 33, 84),
        )
    # Seeded multi-scale ground variation. Avoid large float64 intermediates.
    a = np.asarray(image).astype("int16")
    rng = np.random.default_rng(layout)
    for scale, amp in [(1, 12), (9, 16), (45, 19)]:
        texture = Image.fromarray(
            rng.integers(
                0, 2 * amp + 1, size=(T * n // scale, T * n // scale), dtype="uint8"
            )
        ).resize(image.size, Image.Resampling.BILINEAR)
        a += np.asarray(texture)[:, :, None]
        a -= amp
    return Image.fromarray(np.clip(a, 0, 255).astype("uint8"))


def floor_image(cfg, cam):
    # Project from image coordinates to the texture. At the top edge v is positive.
    w, h = cam.width, cam.height
    k = cam.focal
    z = cam.z

    def xyz(i, j):
        v = (h / 2 - j) / k
        u = (i - w / 2) / k
        down = cam.st - v * cam.ct
        f = z * (cam.ct + v * cam.st)
        r = z * u
        return (
            ((cam.x + STEP / 2) * down + f * cam.u + r * cam.v) * METERS,
            ((cam.y + STEP / 2) * down + f * cam.v - r * cam.u) * METERS,
            down,
        )

    o = xyz(0, 0)
    a, b = xyz(1, 0), xyz(0, 1)
    params = tuple(
        v / o[2] for i in range(3) for v in (a[i] - o[i], b[i] - o[i], o[i])
    )[:8]
    texture = ground(cfg.terrain, cfg.n, cfg.layout, cfg.crowd, cfg.obstruction)
    return texture.transform(
        (w, h),
        Image.Transform.PERSPECTIVE,
        params,
        resample=Image.Resampling.BILINEAR,
        fillcolor="#707e60",
    )


def render(cfg, events, cell, yaw, t):
    cam = camera(cfg, cell, yaw)
    image = floor_image(cfg, cam)
    draw = ImageDraw.Draw(image)

    def pt(x, y, z=0):
        return cam.project(x, y, z)[:2]

    def rect(x, y, w, h, z=0):
        return [
            pt(x + i * w / 2, y + j * h / 2, z)
            for i, j in [(-1, -1), (1, -1), (1, 1), (-1, 1)]
        ]

    def patch(x, y, w, h, color, z=0):
        draw.polygon(rect(x, y, w, h, z), color)

    (x0, x1), (y0, y1) = cam.limits(cfg.n, 1)
    for j in range(y0, y1):
        for i in range(x0, x1):
            for x, y in at(cfg, i, j).people:
                patch(x + 0.35 * sin(t * 0.65 + x), y, 0.48, 0.55, "#604636", 1.18)
                patch(x + 0.35 * sin(t * 0.65 + x), y, 0.27, 0.28, "#e5b68a", 1.59)
    for e in events:
        if not e.start <= t < e.end:
            continue
        x, y, w, h = e.x, e.y, e.w, e.h
        if cam.project(x, y)[2] <= 0:
            continue
        rng = random.Random(cfg.seed + e.id)
        if e.label == "person":
            patch(x, y, w * 0.94, h * 0.32, "#c56135")
            for dx in (-0.21, 0.21):
                patch(x + w * dx, y - h * 0.3, w * 0.42, h * 0.4, "#2b3948")
            patch(x, y + 0.31 * h, w * 0.54, 0.2 * h, "#cd9a7a")
        elif e.label == "flooded_areas":
            patch(x, y, w, h, "#857b5d")
            for _ in range(230):
                patch(
                    x + w * rng.uniform(-0.49, 0.49),
                    y + h * rng.uniform(-0.49, 0.49),
                    w * 0.063,
                    h * 0.009,
                    rng.choice(["#a69f7b", "#7c8069", "#a49b74"]),
                )
        elif e.label == "traffic_incident":
            patch(x - w * 0.22, y, w * 0.5, h * 0.46, "#a34b3b")
            patch(x + 0.16 * w, y, w * 0.26, h, "#ddd7c4")
            patch(x, y, w * 0.28, h * 0.26, "#343335")
            for _ in range(25):
                patch(
                    x + w * rng.uniform(-0.4, 0.45),
                    y + h * rng.uniform(-0.45, 0.45),
                    0.12,
                    0.14,
                    "#342e29",
                )
        elif e.label == "collapsed_building":
            for _ in range(80):
                patch(
                    x + w * rng.uniform(-0.4, 0.4),
                    y + h * rng.uniform(-0.44, 0.44),
                    rng.random() * w / 4,
                    rng.random() * h / 5,
                    rng.choice(["#989690", "#c4b7a7", "#827165", "#5c534b"]),
                )
        else:
            patch(x, y, w, h, "#3e3531")
            for _ in range(70):
                patch(
                    x + w * rng.uniform(-0.39, 0.39),
                    y + h * rng.uniform(-0.36, 0.36),
                    w * 0.13,
                    h * (0.13 + 0.05 * sin(t * 6 + _)),
                    rng.choice(["#f9771e", "#fbae36", "#ee471c", "#ffcd65"]),
                )
    for b in sorted(obstacles(cfg, cam), key=lambda b: -cam.range(b.x, b.y)):
        z = min(cam.z * 0.94, b.z)
        x, y, w, h = b.x, b.y, b.w, b.h
        if cam.project(x, y, z)[2] <= 0:
            continue
        roof = rect(x, y, w, h, z)
        base = rect(x, y, w, h)
        for i, (u, v) in enumerate([(0, -1), (1, 0), (0, 1), (-1, 0)]):
            if (cam.x - x) * u + (cam.y - y) * v < (abs(u * w) + abs(v * h)) / 2:
                continue
            j = (i + 1) % 4
            draw.polygon(
                [base[i], base[j], roof[j], roof[i]],
                tone(b.color, [0.69, 0.52, 0.6, 0.83][i]),
            )
            if b.kind == "building":
                for row in range(int(z // 2.6)):
                    for win in [-0.28, 0, 0.28]:
                        lx = x + u * w / 2 + v * w * win
                        ly = y + v * h / 2 - u * h * win
                        draw.polygon(
                            [
                                pt(lx + v * dx, ly - u * dx, row * 2.6 + dz)
                                for dx, dz in [
                                    (-0.35, 1),
                                    (0.35, 1),
                                    (0.35, 1.9),
                                    (-0.35, 1.9),
                                ]
                            ],
                            "#46565d",
                        )
        draw.polygon(roof, b.color)
        if b.kind == "building":
            patch(x, y, w * 0.92, h * 0.46, tone(b.color, 1.15), z)
            patch(x + 0.17 * w, y - 0.19 * h, 0.66, 0.84, "#d1cbc4", z)
            draw.line([roof[0], roof[1]], "#dad4cc")
        elif b.kind == "car":
            patch(x, y, w * 0.68, h * 0.68, "#3c464e", z)
            patch(x, y, w * 0.42, h * 0.46, b.color, z)
        else:
            rng = random.Random(int((x + 500) * 1010 + y))
            for _ in range(55):
                a, bb = rng.uniform(-0.46, 0.46), rng.uniform(-0.46, 0.46)
                p, q = pt(x + a * w, y + bb * h, z)
                r = cam.focal * w * 0.13 / max(1, cam.project(x, y, z)[2])
                draw.ellipse(
                    (p - r, q - r, p + r, q + r),
                    tone(b.color, rng.uniform(0.79, 1.28) - bb * 0.26),
                )
    if cfg.condition == "haze":
        image = Image.blend(image, Image.new("RGB", image.size, "#dbe0df"), 0.48)
    if cfg.light != 1 or cfg.condition == "dusk":
        image = ImageEnhance.Brightness(image).enhance(
            cfg.light * (0.65 if cfg.condition == "dusk" else 1)
        )
    return image
