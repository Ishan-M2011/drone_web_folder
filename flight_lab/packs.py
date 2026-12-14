"""Read clean pose-indexed frames and keep evaluator annotations on a separate interface."""

from __future__ import annotations

import hashlib
import json

from .navigation import Navigation
from .settings import PACKS

LABELS = {"collapsed_building", "fire", "flooded_areas", "normal", "traffic_incident"}


def load_json(p):
    return json.loads(p.read_text())


def child(root, relative):
    p = (root / relative).resolve()
    if not p.is_relative_to(root.resolve()):
        raise ValueError("File lies outside the scenario pack.")
    return p


class Pack:
    def __init__(self, path):
        self.path = path
        self.meta = load_json(path / "pack.json")
        m, c = self.meta["map"], self.meta["camera"]
        self.id = self.meta["id"]
        self.map = dict(
            width=m["width"], height=m["height"], step_m=m["cell_m"], blocked=m["blocked"]
        )
        self.camera = dict(
            width=c["width"],
            height=c["height"],
            hfov_deg=c["hfov_deg"],
            altitudes=c["altitudes_m"],
            headings=c["headings_deg"],
            tilts=c["tilts_deg"],
            offset_m=c["offset_m"],
        )
        self.catalog = {
            **self.meta,
            "name": self.meta["title"],
            "map": self.map,
            "camera": self.camera,
            "map_image": f"/api/map/{self.id}" if m.get("image") else None,
            "variants": [{**v, "name": v["title"]} for v in self.meta["variants"]],
        }
        rows = load_json(path / "views.json")
        self.index = {
            (v["variant"], v["x"], v["y"], v["heading"], v["altitude"], v["tilt"]): v for v in rows
        }
        self.files = {v["id"]: child(path, v["file"]) for v in rows}
        if len(self.index) != len(rows) or len(self.files) != len(rows):
            raise ValueError("Duplicate camera pose or frame identifier.")
        h = hashlib.sha256()
        for name in ("pack.json", "views.json", "evaluator.json"):
            h.update((path / name).read_bytes())
        self.digest = h.hexdigest()

    def navigation(self, cfg):
        m, c = self.map, self.camera
        bounds = cfg.bounds or (0, 0, m["width"] - 1, m["height"] - 1)
        x0, y0, x1, y1 = bounds
        if not (0 <= x0 <= x1 < m["width"] and 0 <= y0 <= y1 < m["height"]):
            raise ValueError("Search bounds must be inside the map.")
        blocked = set(map(tuple, m["blocked"]))
        cells = frozenset(
            (x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1) if (x, y) not in blocked
        )
        if cfg.start not in cells:
            raise ValueError("Choose a navigable starting cell inside the boundary.")
        if (
            cfg.heading not in c["headings"]
            or cfg.altitude not in c["altitudes"]
            or cfg.tilt not in c["tilts"]
        ):
            raise ValueError("Choose a supported heading, altitude and tilt.")
        if cfg.variant not in [v["id"] for v in self.meta["variants"]]:
            raise ValueError("Unknown scenario variant.")
        nav = Navigation(
            cells,
            m["step_m"],
            c["hfov_deg"],
            c["width"] / c["height"],
            cfg.altitude,
            cfg.tilt,
            tuple(c["offset_m"]),
            tuple(c["headings"]),
        )
        nav.polygon(cfg.start, cfg.heading)
        return nav

    def view(self, variant, cell, heading, altitude, tilt):
        row = self.index.get((variant, *cell, heading, altitude, tilt))
        if row is None or not self.files[row["id"]].is_file():
            raise ValueError(
                f"Missing camera view at {cell}, heading {heading}°, altitude {altitude} m, tilt {tilt}°."
            )
        return row["id"], self.files[row["id"]]


class Evaluator:
    def __init__(self, pack, variant):
        data = load_json(pack.path / "evaluator.json")
        self.incident = data["classes"][variant]
        if self.incident not in LABELS:
            raise ValueError("Unknown evaluator class.")
        self.visibility = data["visible"]

    def visible(self, frame_id):
        if not isinstance(self.visibility.get(frame_id), bool):
            raise ValueError("Missing evaluator visibility for source frame.")
        return self.visibility[frame_id]


def installed():
    return {
        p.id: p
        for path in sorted(PACKS.glob("*/pack.json"))
        if not path.parent.name.startswith(".")
        for p in [Pack(path.parent)]
    }
