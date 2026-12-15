"""Offline, hash-pinned orthophotos. No imagery or annotations enter the planner."""

from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import json
import math
import os
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = Path(os.getenv("AIDER_ASSETS", ROOT / "assets")) / "aerial"
CATALOG = {
    scene["id"]: scene
    for scene in json.loads((ROOT / "protocols/aerial.json").read_bytes())["scenes"]
}


def record(scene_id):
    if not isinstance(scene_id, str) or scene_id not in CATALOG:
        raise ValueError("Unknown aerial scene.")
    return CATALOG[scene_id]


def metadata(scene):
    gsd = scene["approx_ground_m_per_pixel"]
    return {
        **{
            k: scene[k]
            for k in (
                "id",
                "title",
                "date",
                "credit",
                "width_px",
                "height_px",
                "rights",
                "rights_source",
                "crs",
            )
        },
        "bbox": list(scene["bbox"]),
        "center_lon_lat": list(scene["approx_center_lon_lat"]),
        "width_m": scene["width_px"] * gsd,
        "height_m": scene["height_px"] * gsd,
        "gsd_m": gsd,
        "available": all((DIRECTORY / a["path"]).is_file() for a in scene["images"]),
    }


def scenes():
    return [metadata(scene) for scene in CATALOG.values()]


def decode(data, source):
    if len(data) != source["bytes"] or sha256(data).hexdigest() != source["sha256"]:
        raise ValueError(f"Aerial source checksum failed for {source['path']}.")
    im = Image.open(BytesIO(data))
    if (
        im.size != (source["width_px"], source["height_px"])
        or im.format != "JPEG"
        or im.mode != "RGB"
    ):
        raise ValueError(f"Wrong source format for {source['path']}.")
    im.load()
    return im


@lru_cache(maxsize=2)
def _assemble(scene_id, directory):
    scene = record(scene_id)
    canvas = Image.new("RGB", (scene["width_px"], scene["height_px"]))
    for source in scene["images"]:
        try:
            data = (directory / source["path"]).read_bytes()
        except FileNotFoundError as exc:
            raise FileNotFoundError(
                "Aerial images are missing. Run python -m tools.install_aerial."
            ) from exc
        im = decode(data, source)
        canvas.paste(im, (source["x_offset_px"], source["y_offset_px"]))
    return canvas


def map_image(scene_id):
    record(scene_id)
    return _assemble(scene_id, DIRECTORY).copy()


def coordinates(scene, position):
    """Approximate WGS84 lon, lat at an image point. Local NAD83 uses a tangent plane."""
    x, y = position
    if scene["crs"] == "EPSG:3857":
        left, bottom, right, top = scene["bbox"]
        lon = math.degrees((left + x * (right - left)) / 6378137)
        lat = math.degrees(math.atan(math.sinh((top - y * (top - bottom)) / 6378137)))
        return lon, lat
    lon, lat = scene["center_lon_lat"]
    # Allow for UTM 14N grid convergence relative to geographic north.
    phi = math.radians(lat)
    gamma = math.atan(math.tan(math.radians(lon + 99)) * math.sin(phi))
    dx = (x - 0.5) * scene["width_m"]
    dy = (0.5 - y) * scene["height_m"]
    east = dx * math.cos(gamma) + dy * math.sin(gamma)
    north = dy * math.cos(gamma) - dx * math.sin(gamma)
    den = 1 - 0.00669438 * math.sin(phi) ** 2
    return (
        lon + math.degrees(east * math.sqrt(den) / (6378137 * math.cos(phi))),
        lat + math.degrees(north * den**1.5 / 6335439.33),
    )
