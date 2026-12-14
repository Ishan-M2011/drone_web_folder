"""Procedural residential scenery from c668701. Return unshaded triangles for geometric evaluation. All distances are in metres."""

import math
import random
from collections import defaultdict


class Meshes:
    """Collect small architectural details into a few meshes for efficient rendering."""

    def __init__(self):
        self.parts = defaultdict(lambda: ([], []))

    def shape(self, material, points, faces):
        vertices, indices = self.parts[material]
        base = len(vertices)
        vertices.extend(points)
        indices.extend([tuple(base + i for i in face) for face in faces])

    def box(self, material, x, y, z, w, d, h, yaw=0):
        c, s = math.cos(yaw), math.sin(yaw)
        pts = [
            (x + c * i - s * j, y + s * i + c * j, z + k)
            for k in (0, h)
            for i, j in (
                (-w / 2, -d / 2),
                (w / 2, -d / 2),
                (w / 2, d / 2),
                (-w / 2, d / 2),
            )
        ]
        self.shape(
            material,
            pts,
            [
                (0, 3, 2, 1),
                (4, 5, 6, 7),
                (0, 1, 5, 4),
                (1, 2, 6, 5),
                (2, 3, 7, 6),
                (3, 0, 4, 7),
            ],
        )

    def disc(self, material, x, y, z, rx, ry, rng):
        n = 54
        phi = rng.uniform(0, math.tau)
        pts = []
        for i in range(n):
            a = i * math.tau / n
            k = (
                1
                + 0.09 * math.sin(a * 3 + phi)
                + 0.06 * math.sin(a * 5 - 0.7)
                + 0.04 * math.cos(a * 7 + 1)
            )
            pts.append((x + rx * k * math.cos(a), y + ry * k * math.sin(a), z))
        self.shape(material, pts, [tuple(range(n))])

    def standing_water(self, x, y, yaw):
        # Follow the depressed street centre. Taper the edge into the adjacent
        # pavement at varying widths, leaving the crowns of raised driveways visible.
        c, s = math.cos(yaw), math.sin(yaw)
        columns, rows = 80, 16
        pts, faces = [], []
        for i in range(columns + 1):
            f = i / columns
            dx = (f - 0.5) * 35.8
            envelope = max(0.015, math.sin(math.pi * f)) ** 0.40
            centreline = 0.94 * math.sin(dx * 0.27) + 0.43 * math.sin(dx * 0.83)
            for j in range(rows + 1):
                u = 2 * j / rows - 1
                bank = (
                    5.0
                    + 0.88 * math.cos(dx * 0.38 + u)
                    + 0.36 * math.sin(dx * 1.22 + u)
                ) * envelope
                dy = u * bank + centreline
                shoreline = min(1, (1 - abs(u)) * 8, f * 18, (1 - f) * 18)
                z = 0.026 + shoreline * 0.30
                pts.append((x + c * dx - s * dy, y + s * dx + c * dy, z))
            if i:
                for j in range(rows):
                    a = (i - 1) * (rows + 1) + j
                    b = a + rows + 1
                    faces.extend(((a, b, b + 1), (a, b + 1, a + 1)))
        self.shape("Flood surface", pts, faces)

    def foliage(self, mat, x, y, z, rx, ry, rz, rng):
        segments, rings = 9, 5
        phase = rng.uniform(0, math.tau)
        pts = [(x, y, z - rz)]
        for j in range(1, rings):
            lat = (j / rings - 0.5) * math.pi
            for i in range(segments):
                a = math.tau * i / segments + phase + 0.09 * (j % 2)
                r = math.cos(lat) * rng.uniform(0.72, 1.17)
                pts.append(
                    (
                        x + rx * r * math.cos(a),
                        y + ry * r * math.sin(a),
                        z + rz * math.sin(lat),
                    )
                )
        pts.append((x, y, z + rz))
        faces = [(0, 1 + (i + 1) % segments, 1 + i) for i in range(segments)]
        for j in range(rings - 2):
            for i in range(segments):
                a, b = 1 + j * segments + i, 1 + j * segments + (i + 1) % segments
                faces.append((a, b, b + segments, a + segments))
        last = 1 + (rings - 2) * segments
        faces.extend(
            [
                (last + i, last + (i + 1) % segments, len(pts) - 1)
                for i in range(segments)
            ]
        )
        self.shape(mat, pts, faces)


def tree(m, x, y, rng, scale=1):
    h = rng.uniform(4.8, 7.9) * scale
    m.box("Bark", x, y, 0.04, 0.37 * scale, 0.38 * scale, h * 0.69)
    tone = rng.randrange(4)
    for j in range(29):
        a = rng.uniform(0, math.tau)
        el = rng.uniform(-0.65, 1.35)
        spread = h * 0.27 * math.cos(el) * rng.uniform(0.64, 1.12)
        r = h * rng.uniform(0.085, 0.145)
        z = h * (0.72 + 0.23 * math.sin(el))
        m.foliage(
            "Leaves" + str(tone if j % 6 else (tone + 1) % 4),
            x + spread * math.cos(a),
            y + spread * math.sin(a),
            z,
            r,
            r * rng.uniform(0.9, 1.35),
            r * rng.uniform(0.9, 1.6),
            rng,
        )


def house(m, cx, cy, angle, rng):
    # Local front elevation is y negative. The rotation faces the public street.
    c, s = math.cos(angle), math.sin(angle)

    def world(x, y, z):
        return cx + c * x - s * y, cy + s * x + c * y, z

    def box(mat, x, y, z, w, d, h):
        m.box(mat, *world(x, y, z), w, d, h, angle)

    w, d = rng.uniform(8.5, 12.2), rng.uniform(8.3, 10.4)
    wall = rng.choice(["Cream", "Blue", "Sage", "Board", "Brick"])
    roof = rng.choice(["Roof dark", "Roof warm", "Roof slate"])
    h = rng.choice([3.0, 3.35, 5.7])
    peak = h + rng.uniform(1.85, 2.9)
    front = -d / 2
    box("Concrete", 0, 0, 0.055, w + 0.17, d + 0.17, 0.31)
    box(wall, 0, 0, 0.32, w, d, h - 0.32)
    r = w / 2 + 0.48
    y0, y1 = front - 0.49, d / 2 + 0.49
    # Street-facing gable, overhanging eaves, bargeboards, ridge flashing.
    g = [
        world(-w / 2, front, h),
        world(w / 2, front, h),
        world(0, front, peak - 0.09),
        world(-w / 2, -front, h),
        world(w / 2, -front, h),
        world(0, -front, peak - 0.09),
    ]
    m.shape(wall, g, [(0, 1, 2), (5, 4, 3)])
    a = [
        world(-r, y0, h),
        world(0, y0, peak),
        world(r, y0, h),
        world(-r, y1, h),
        world(0, y1, peak),
        world(r, y1, h),
    ]
    m.shape(roof, a, [(3, 0, 1, 4), (4, 1, 2, 5)])
    for y in (y0, y1):
        for side in (-1, 1):
            p = [
                world(side * r, y, h),
                world(0, y, peak),
                world(0, y, peak - 0.16),
                world(side * r, y, h - 0.16),
            ]
            m.shape("Trim", p, [(0, 1, 2, 3)])
    for x in (-r, r):
        box("Trim", x, 0, h - 0.14, 0.12, d + 1, 0.15)
    box("Flash", 0, 0, peak - 0.018, 0.12, d + 1, 0.091)
    box("Brick", w * 0.27, d * 0.24, peak - 1.8, 0.9, 0.64, 2.08)
    box("Flash", w * 0.27, d * 0.24, peak + 0.28, 1.03, 0.77, 0.12)
    for z in [0.95, 3.83] if h > 5 else [0.95]:
        for x in (-w * 0.31, w * 0.30):
            box("Trim", x, front - 0.043, z, 1.9, 0.105, 1.44)
            box("Pane", x, front - 0.11, z + 0.1, 1.68, 0.06, 1.23)
            box("Trim", x, front - 0.154, z + 0.1, 0.073, 0.053, 1.23)
            box("Trim", x, front - 0.154, z + 0.69, 1.68, 0.053, 0.051)
            for sign in (-1, 1):
                box(
                    "Shutters",
                    x + 1.12 * sign,
                    front - 0.09,
                    z + 0.05,
                    0.32,
                    0.09,
                    1.34,
                )
        for side in (-1, 1):
            for y in (-d * 0.23, d * 0.24):
                box("Trim", side * (w / 2 + 0.03), y, z, 0.09, 1.62, 1.32)
                box("Pane", side * (w / 2 + 0.093), y, z + 0.09, 0.06, 1.41, 1.13)
    box("Shutters", 0, front - 0.074, 0.27, 1.04, 0.13, 2.2)
    box("Steps", 0, front - 0.76, 0.12, 2.49, 1.47, 0.19)
    box("Steps", 0, front - 1.62, 0.08, 2.7, 0.36, 0.14)
    box(roof, 0, front - 0.83, 2.58, 2.83, 1.85, 0.17)
    for x in (-1.18, 1.18):
        box("Trim", x, front - 1.56, 0.31, 0.12, 0.12, 2.29)
    for x in (-w * 0.30, w * 0.32):
        box("Hedge", x, front - 0.58, 0.16, w * 0.22, 0.88, 0.64)
    box("Concrete", 0, front - 3.36, 0.068, 1.23, 3.6, 0.045)
    box("Concrete", w / 2 + 2, 0, 0.07, 3.3, d + 12, 0.054)
    if rng.random() < 0.76:
        car(m, *world(w / 2 + 2, -1.3, 0.13), angle, rng)
    # Timber side and rear boundaries include visible rails and regularly spaced posts.
    for sign in (-1, 1):
        x = sign * (w / 2 + 4)
        for z in (0.45, 0.99):
            box("Fence", x, 2, z, 0.10, d + 0.7, 0.12)
        for j in range(6):
            box("Fence", x, 2 + (j / 5 - 0.5) * (d + 0.7), 0.11, 0.13, 0.13, 1.13)
    tree(m, *world(-w * 0.46, d / 2 + 2.7, 0)[:2], rng, 0.81)
    if rng.random() < 0.84:
        tree(m, *world(-w / 2 - 2, front - 2, 0)[:2], rng, 0.64)


def car(m, x, y, z, yaw, rng):
    mat = rng.choice(["Maroon", "Pearl", "Indigo", "Silver"])
    c, s = math.cos(yaw), math.sin(yaw)

    def box(mat, dx, dy, dz, w, d, h):
        m.box(mat, x + c * dx - s * dy, y + s * dx + c * dy, z + dz, w, d, h, yaw)

    def hull(material, layers):
        # Chamfered body rings taper from the bumper to the raised glasshouse.
        pts = []
        for w, d, dz, shift in layers:
            for dx, dy in [
                (-w + 0.15, -d),
                (w - 0.15, -d),
                (w, -d + 0.23),
                (w, d - 0.23),
                (w - 0.15, d),
                (-w + 0.15, d),
                (-w, d - 0.23),
                (-w, -d + 0.23),
            ]:
                dy += shift
                pts.append((x + c * dx - s * dy, y + s * dx + c * dy, z + dz))
        faces = [
            tuple(range(7, -1, -1)),
            tuple(range(8 * (len(layers) - 1), 8 * len(layers))),
        ]
        for j in range(len(layers) - 1):
            for i in range(8):
                a = j * 8 + i
                b = j * 8 + (i + 1) % 8
                faces.append((a, b, b + 8, a + 8))
        m.shape(material, pts, faces)

    for dx in [-0.82, 0.82]:
        for dy in [-1.21, 1.18]:
            wheel = []
            for edge in [-0.087, 0.087]:
                for i in range(16):
                    a = math.tau * i / 16
                    wx = dx + edge
                    wy = dy + 0.33 * math.cos(a)
                    wheel.append(
                        (
                            x + c * wx - s * wy,
                            y + s * wx + c * wy,
                            z + 0.35 + 0.33 * math.sin(a),
                        )
                    )
            faces = [tuple(range(15, -1, -1)), tuple(range(16, 32))]
            faces.extend(
                (i, (i + 1) % 16, 16 + (i + 1) % 16, 16 + i) for i in range(16)
            )
            m.shape("Tire", wheel, faces)
    hull(mat, [(0.80, 1.93, 0.24, 0), (0.91, 2.10, 0.55, 0), (0.85, 1.99, 0.79, 0)])
    hull("Pane", [(0.83, 1.49, 0.791, -0.09), (0.65, 0.88, 1.34, -0.23)])
    hull(mat, [(0.66, 0.9, 1.33, -0.23), (0.59, 0.82, 1.39, -0.23)])
    for dx in (-0.61, 0.61):
        box("Trim", dx, 2.087, 0.53, 0.37, 0.047, 0.11)
        box("Maroon", dx, -2.086, 0.53, 0.36, 0.05, 0.12)


def make_world(grid, cell_m, seed, approach):
    rng = random.Random(seed)
    m = Meshes()
    mid = (grid - 1) * cell_m / 2
    span = max(112, grid * cell_m / 2 + 65)
    m.box("Grass", mid, mid, -0.24, 2 * span + 2, 2 * span + 2, 0.24)
    # Each additional block uses the same metric layout and a unique seeded set of homes.
    offsets = [
        92 * i
        for i in range(-math.ceil(span / 92), math.ceil(span / 92) + 1)
        if abs(92 * i) < span - 3
    ]
    for q in offsets:
        for angle in (0, math.pi / 2):
            cx, cy = (mid, mid + q) if angle == 0 else (mid + q, mid)
            elevation = 0.0025 if angle else 0
            m.box("Asphalt", cx, cy, 0.008 + elevation, 2 * span, 9.7, 0.048, angle)
            for sg in (-1, 1):
                for t in range(-int(span) + 3, int(span) - 3, 4):
                    if any(abs(t - d) < 7 for d in offsets):
                        continue

                    def cross(p, r):
                        return (
                            (mid + p, mid + q + r)
                            if angle == 0
                            else (mid + q + r, mid + p)
                        )

                    m.box(
                        "Concrete",
                        *cross(t, sg * 4.96),
                        0.038 + elevation,
                        3.99,
                        0.23,
                        0.16,
                        angle,
                    )
                    m.box(
                        "Concrete",
                        *cross(t, sg * 6.08),
                        0.05 + elevation,
                        3.95,
                        1.4,
                        0.10,
                        angle,
                    )
                for t in range(-int(span), int(span), 5):
                    if all(abs(t - d) > 8 for d in offsets):
                        m.box(
                            "Lane yellow",
                            *cross(t, sg * 0.11),
                            0.058,
                            2.9,
                            0.085,
                            0.011,
                            angle,
                        )
            for ix in offsets:
                if abs(ix) > span - 10:
                    continue
                for k in range(-3, 4):
                    x, y = (
                        (mid + ix + k * 0.93, mid + q - 6.2)
                        if angle == 0
                        else (mid + q - 6.2, mid + ix + k * 0.93)
                    )
                    m.box("Lane white", x, y, 0.058, 0.47, 1.86, 0.012, angle)
        for t in range(-int(span) + 7, int(span) - 7, 7):
            if min(abs(t - k) for k in offsets) < 8:
                continue
            sg = rng.choice([-1, 1])
            m.disc(
                "Puddle",
                mid + t,
                mid + q + sg * 3.85,
                0.072,
                rng.uniform(0.6, 2.1),
                rng.uniform(0.17, 0.45),
                rng,
            )
    # Four uniquely furnished quadrants per central intersection.
    for ix in offsets:
        for iy in offsets:
            for sx in (-1, 1):
                for sy in (-1, 1):
                    for a, b, facing in [(17, 16, 0), (37, 16, 0), (16, 37, 1)]:
                        angle = (
                            (0 if sy > 0 else math.pi)
                            if facing == 0
                            else (-math.pi / 2 if sx > 0 else math.pi / 2)
                        )
                        x, y = mid + ix + sx * a, mid + iy + sy * b
                        if max(abs(x - mid), abs(y - mid)) < span - 5:
                            house(m, x, y, angle, rng)
                    tree(m, mid + ix + sx * 8.2, mid + iy + sy * 12, rng, 0.74)
    for j in range(3):
        car(m, mid - 23 - j * 8.5, mid - 3.6, 0.066, math.pi / 2, rng)
    # Irregular contiguous shallow water overtops a kerb and covers the east approach.
    yaw = {"east": 0, "north": math.pi / 2, "west": math.pi, "south": -math.pi / 2}[
        approach
    ]
    c, s = math.cos(yaw), math.sin(yaw)
    fc = (mid + 17 * c - 1.15 * s, mid + 17 * s + 1.15 * c)
    m.standing_water(*fc, yaw)
    # A parked car on each approach supplies a visible scale cue for water depth.
    for orientation in (0, math.pi / 2, math.pi, 3 * math.pi / 2):
        c, s = math.cos(orientation), math.sin(orientation)
        car(
            m,
            mid + 16 * c - 3.4 * s,
            mid + 16 * s + 3.4 * c,
            0.062,
            orientation + math.pi / 2,
            rng,
        )
    return m.parts
