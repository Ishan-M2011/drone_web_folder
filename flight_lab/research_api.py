"""Small, bounded CPU jobs for visitors. Recorded trials and footage are immutable."""

import io, base64
from functools import lru_cache
from threading import BoundedSemaphore
from typing import Literal
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import Field
from PIL import Image, ImageDraw
from .core import ROOT, ASSETS, read, digest, model
from .world import at, generate, THEMES, history
from .geometry import Setup, PROFILES, Strict
from .trial import execute
from .model import _rgb_input
from .render import render, ground

router = APIRouter(prefix="/api/v2")
DATA = ASSETS / "research"
CPU = BoundedSemaphore(1)
DOCUMENTS = {
    "evaluation",
    "PLAN",
    "LOG",
    "footage",
    "models",
    "seattle",
    "probes",
    "patrol-protocol",
    "REPORT",
    "REPRODUCE",
    "design",
}
EXPORTS = {
    "overview.json",
    "stats.json",
    "seattle.json",
    "loop.json",
    "compare-cpu.json",
    "transforms.json",
    "probes.json",
    "classifier-current.json",
    "detector-current.json",
    "archives.json",
    "manifest.json",
    "pilot.jsonl",
    "trials.jsonl.gz",
    "flights.csv",
    "patrol.json",
    "blind-lock.json",
    "patrol.csv",
    "agreement.json",
    "patrol-index.json",
    "experiments.json",
    "summary.json",
}
EXTRA = {"P01", "P02", "P03", "P04"}


def response_image(im, fmt="PNG"):
    b = io.BytesIO()
    im.save(b, format=fmt, quality=85, compress_level=2)
    return b.getvalue()


def preview(im):
    im.thumbnail((352, 222))
    return "data:image/jpeg;base64," + base64.b64encode(
        response_image(im, "JPEG")
    ).decode("ascii")


def map_image(c):
    im = ground(c.terrain, c.n, c.layout, c.crowd, c.obstruction).copy()
    d = ImageDraw.Draw(im)
    for i in range(c.n):
        for j in range(c.n):
            for b in at(c, i, j).blocks:
                x, y = (b.x + 4.5) * 6, (b.y + 4.5) * 6
                shape = (x - 3 * b.w, y - 3 * b.h, x + 3 * b.w, y + 3 * b.h)
                if b.kind == "tree":
                    d.ellipse(shape, b.color)
                else:
                    d.rectangle(shape, b.color, "#413e38", width=1)
    im = im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    im.thumbnail((680, 680))
    return "data:image/jpeg;base64," + base64.b64encode(
        response_image(im, "JPEG")
    ).decode("ascii")


def preset(mode, draw=0, weather="clear", cohort="main"):
    # Same seed lattice as the frozen batch. This constructor has no incident coordinates.
    i, j = divmod(draw, 20)
    p = read(ROOT / "protocols" / "evaluation.json")
    ai = mode == "ai"
    return Setup(
        layout=p["layout_base"] + i,
        seed=p["base_seed"] + i * 100 + j + (1000 if ai else 0),
        condition=weather,
        terrain=p["layouts"][i],
        count=int(cohort != "control"),
        target=["fire", "flooded_areas", "traffic_incident", "collapsed_building"][
            j % 4
        ]
        if ai
        else "person",
        crowd=j % 3,
    )


class TrialRequest(Strict):
    config: Setup | None = None
    research: bool = True
    mode: Literal["search", "ai"] = "search"
    algorithm: Literal["all", "grid", "greedy", "mcts"] = "all"
    historical: bool = False
    draw: int = Field(0, ge=0, le=99)
    weather: Literal["clear", "haze", "dusk"] = "clear"
    cohort: Literal["main", "transfer", "control"] = "main"


@router.get("/settings")
def settings():
    return dict(
        fields=PROFILES,
        protocol=read(ROOT / "protocols" / "evaluation.json"),
        terrains=THEMES,
        history=history()["validation"]["20"],
        presets={k: preset(k) for k in ("search", "ai")},
    )


@router.post("/run")
def run(request: TrialRequest):
    if request.research and request.mode == "ai" and request.historical:
        raise HTTPException(422, "Historical AI trials require Exploration Mode.")
    if request.research and request.config is not None:
        raise HTTPException(422, "Research Mode fixes the selected benchmark.")
    if request.cohort == "transfer" and (
        not request.research or request.mode != "search"
    ):
        raise HTTPException(422, "Transfer is a search-only evaluation block.")
    transfer = request.research and request.cohort == "transfer"
    c = (
        preset(request.mode, request.draw, request.weather, request.cohort)
        if request.research
        else request.config
    )
    if c is None:
        raise HTTPException(422, "Choose a scenario")
    if (
        c.budget > 120
        or c.camera["width"] * c.camera["height"] > 1280 * 720
        or c.altitude > 40
    ):
        raise HTTPException(
            422,
            "For larger camera, altitude or duration settings use the offline runner. Browser limits are 1280 × 720 pixels, 40 m and 120 seconds.",
        )
    if not CPU.acquire(timeout=5):
        raise HTTPException(503, "Another run is processing. Try again shortly.")
    try:
        _, events = generate(c, transfer)
        routes = []
        cache = {}
        for a in (
            ["grid", "greedy", "mcts"]
            if request.algorithm == "all"
            else [request.algorithm]
        ):
            algorithm = a + ("_history" if a != "grid" and request.historical else "")
            row = execute(c, algorithm, request.mode, transfer=transfer, cache=cache)
            for s in row["samples"]:
                img = render(c, events, s["position"], s["yaw"], s["t"])
                if (
                    request.mode == "ai"
                    and digest(_rgb_input(img)[0].tobytes()) != s["input_hash"]
                ):
                    raise RuntimeError("Camera replay mismatch")
                s["frame"] = preview(img)
            routes.append(row)
        return dict(
            config=c,
            transfer=transfer,
            routes=routes,
            map=map_image(c),
            model=model().info if request.mode == "ai" else None,
            protocol=digest((ROOT / "protocols" / "evaluation.json").read_bytes())
            if request.research
            else None,
            timing=vars(c.timing()),
            mode=request.mode,
            research=request.research,
        )
    finally:
        CPU.release()


class Pose(Strict):
    config: Setup
    position: tuple[int, int]
    yaw: Literal[0, 90, 180, 270]
    t: float = Field(ge=0, le=240)
    crop: bool = True
    transfer: bool = False


@router.post("/image")
def replay(p: Pose):
    if not all(0 <= v < p.config.n for v in p.position):
        raise HTTPException(422, "Outside grid")
    if not CPU.acquire(timeout=5):
        raise HTTPException(503)
    try:
        _, events = generate(p.config, p.transfer)
        image = render(p.config, events, p.position, p.yaw, p.t)
        return Response(
            response_image(_rgb_input(image)[0] if p.crop else image),
            media_type="image/png",
        )
    finally:
        CPU.release()


@router.get("/document/{name}")
def doc(name: str):
    loc = ROOT / "research" / (name + ".md")
    if name not in DOCUMENTS or not loc.is_file():
        raise HTTPException(404)
    return FileResponse(loc, media_type="text/plain; charset=utf-8")


@router.get("/data/{name}")
def export(name: str):
    loc = DATA / name
    if name == "evaluation.json":
        loc = ROOT / "protocols" / name
    elif name not in EXPORTS and name not in {k + ".pts.csv" for k in EXTRA}:
        raise HTTPException(404)
    if not loc.is_file():
        raise HTTPException(404)
    return FileResponse(
        loc,
        media_type="application/json"
        if name.endswith(".json")
        else "application/octet-stream",
        headers={"Cache-Control": "public, max-age=120, must-revalidate"},
    )


@router.get("/film/{key}.mp4")
def film(key: str):
    if key not in EXTRA:
        raise HTTPException(404)
    return FileResponse(DATA / (key + ".mp4"), media_type="video/mp4")


@router.get("/sample/{key}/{frame}.png")
def sample(key: str, frame: int):
    if (
        key not in EXTRA
        or not 0 <= frame < read(DATA / (key + ".json"))["frames"]
        or frame % 24
    ):
        raise HTTPException(404)
    return FileResponse(
        DATA / "crops" / key / (str(frame) + ".png"),
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@router.get("/poster/{key}.jpg")
def poster(key: str):
    if key not in EXTRA:
        raise HTTPException(404)
    return FileResponse(DATA / "crops" / key / "poster.jpg", media_type="image/jpeg")


@router.get("/probe/{index}.png")
def probe(index: int):
    if not 0 <= index < 270:
        raise HTTPException(404)
    row = read(DATA / "probes.json")["rows"][index]
    c = Setup.model_validate(row["config"])
    _, ev = generate(c)
    im = render(c, ev, (5, 5), 0, 0)
    if digest(_rgb_input(im)[0].tobytes()) != row["input_hash"]:
        raise HTTPException(409, "Different rendering build")
    return Response(response_image(im), media_type="image/png")


@router.get("/notification")
def notification():
    """Selected error analysis. No live classifier or unseen deployment."""
    return saved_notification()


@lru_cache(maxsize=1)
def saved_notification():
    import gzip, json

    with gzip.open(DATA / "trials.jsonl.gz") as f:
        for line in f:
            if b'"key":"ordinary-4-19-dusk-greedy"' in line:
                row = json.loads(line)
                alert = row["alerts"][0]
                at = next(
                    j
                    for j, v in enumerate(row["samples"])
                    if v["t"] == alert["capture"]
                )
                return dict(
                    key=row["key"], first=row["samples"][at - 1]["ready"], **alert
                )
    raise HTTPException(404)
