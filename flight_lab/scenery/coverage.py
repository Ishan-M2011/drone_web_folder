"""Independent pinhole re-projection of Maple Crossing, scene revision 3."""

import math
import numpy as np
from .environment import make_world


# Evaluate camera rays against the geometry in memory. Intersect only triangles in the viewing cone.
def triangles(parts):
    T = []
    F = []
    for name, (vs, fs) in parts.items():
        tri = np.asarray(vs, dtype=np.float32)[
            np.array([(f[0], f[j], f[j + 1]) for f in fs for j in range(1, len(f) - 1)])
        ].astype(float)
        tri = tri[
            (tri[:, :, 0].max(1) >= -1)
            & (tri[:, :, 0].min(1) <= 51)
            & (tri[:, :, 1].max(1) >= -1)
            & (tri[:, :, 1].min(1) <= 30)
        ]
        T.append(tri)
        F.append(np.full(len(tri), name == "Flood surface"))
    return np.concatenate(T), np.concatenate(F)


def fraction(tri, flood, x, y, heading, W):
    # W is the uncropped width after resize. Rays run through pixel centers.
    H = W * 2 // 3
    fx = W / 2 / math.tan(math.radians(33))
    theta, tilt = map(math.radians, (heading, 55))
    a, b = math.cos(theta), math.sin(theta)
    c, d = math.cos(tilt), math.sin(tilt)
    orientation = np.array([[a, -b, 0], [-b * d, -a * d, -c], [b * c, a * c, -d]])
    xyz = (tri - [x * 14, y * 14, 18]) @ orientation.T
    Z = xyz[:, :, 2]
    A = xyz[:, :, 0] * fx + Z * (W / 2 - 0.5)
    B = xyz[:, :, 1] * fx + Z * (H / 2 - 0.5)
    ok = (
        (Z.max(1) > 0)
        & (A.max(1) >= 0)
        & (B.max(1) >= 0)
        & ((A - Z * (W - 1)).min(1) <= 0)
        & ((B - Z * (H - 1)).min(1) <= 0)
    )
    if not (ok & flood).any():
        return (0, 0)
    Z, A, B, fl = Z[ok], A[ok], B[ok], flood[ok]

    # Crossings of the projection plane use the entire canvas as candidate bounds.
    def bounds(Q, dim):
        x = Q / Z
        return (
            np.clip(np.where(Z.min(1) <= 0, 0, np.ceil(x.min(1))), 0, dim - 1).astype(
                int
            ),
            np.clip(
                np.where(Z.min(1) <= 0, dim - 1, np.floor(x.max(1))), 0, dim - 1
            ).astype(int),
        )

    L, R = bounds(A, W)
    T, D = bounds(B, H)
    n = (R - L + 1) * (D - T + 1)
    inds = np.repeat(np.arange(len(n)), n)
    q = np.arange(n.sum()) - np.repeat(n.cumsum() - n, n)
    u = L[inds] + q % (R - L + 1)[inds]
    w = T[inds] + q // (R - L + 1)[inds]
    # Solve projected barycentrics, nearest positive depth wins.
    U = A[inds] - u[:, None] * Z[inds]
    V = B[inds] - w[:, None] * Z[inds]
    weights = np.cross(U, V)
    same = (weights.min(1) >= -1e-11) | (weights.max(1) <= 1e-11)
    idx = inds[same]
    pix = w[same] * W + u[same]
    weights = weights[same]
    with np.errstate(invalid="ignore", divide="ignore"):
        z = (weights * Z[idx]).sum(1) / weights.sum(1)
    surface = np.full(H * W, np.inf)
    background = surface.copy()
    for xf, buffer in [(True, surface), (False, background)]:
        valid = (fl[idx] == xf) & (z > 0)
        np.minimum.at(buffer, pix[valid], z[valid])
    hit = (surface < background).reshape(H, W)
    return int(hit.sum()), int(hit[:, (W - H) // 2 : (W + H) // 2].sum())


def evidence(pack):
    from ..packs import load_json

    tree = triangles(make_world(3, 14, 4102, "east"))
    truth = load_json(pack.path / "evaluator.json")
    result = {}
    for (variant, x, y, h, a, tilt), view in pack.index.items():
        name = view["id"]
        count = truth["flood_ray_count"][name]
        crop_count = 0
        if variant == "v1":
            matched, _ = fraction(*tree, x, y, h, 96)
            if matched != count or truth["visible"][name] != (count >= 31):
                raise ValueError(f"Scene geometry differs from the evaluator at {name}")
            _, crop_count = fraction(*tree, x, y, h, 336)
        result[name] = dict(
            original_rays=count,
            original_pct=100 * count / 6144,
            crop_hits=crop_count,
            crop_pct=100 * crop_count / 50176,
            crop_visible=crop_count > 0,
        )
    return result
