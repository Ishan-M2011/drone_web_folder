"""Run the pinned policies and augment both new and archived traces, after planning."""

from datetime import datetime, timezone
from uuid import uuid4
from functools import lru_cache
from threading import BoundedSemaphore
from PIL import Image
from .core import ASSETS, BUILD, NORTH, PIN, ARCHIVES, model, pack, read, digest
from .engine import Flight, advance_streak, flight_parameters
from .settings import BASE, RunSpec
from .model import _rgb_input, sha256_file

STRATEGIES = ("grid", "greedy", "mcts")
GATE = BoundedSemaphore(1)


@lru_cache
def geometry():
    return read(BUILD / "coverage.json")


def decorate(trace):
    c = trace["config"]
    c.update(
        original_rule="At least 31 of 6,144 first-hit rays at 96 x 64.",
        crop_rule="Any first-hit flood ray at the pixel centers of the 224 x 224 crop after resizing to 336 x 224. Geometric estimate, before interpolation.",
        correct_rule="Confirmed prediction matches scenario and source visibility at the confirming capture.",
        transport="Four-neighbor A*",
        camera=pack().camera,
        map=pack().map,
    )
    for f in trace["flights"]:
        label, streak = None, 0
        first = None
        for e in f["events"]:
            if e["kind"] == "invalid":
                label, streak = None, 0
            if e["kind"] not in ("capture", "observation"):
                continue
            frame = e["frame"].split("?")[0].rsplit("/", 1)[1]
            path = pack().files[frame]
            e.update(
                frame_id=frame, frame_sha256=sha256_file(path), **geometry()[frame]
            )
            if e["kind"] == "capture":
                if e["crop_visible"] and first is None:
                    first = e["t"]
                continue
            label, streak, confirmed = advance_streak(label, streak, e["scores"])
            if confirmed != bool(e["alert"]):
                raise ValueError("Stored alert disagreement")
            e.update(
                streak=streak,
                winner=max(e["scores"], key=e["scores"].get),
                available_s=e["t"],
                alert_delivery_s=e["t"] if confirmed else None,
            )
        f["metrics"]["first_crop_s"] = first
    return trace


def archive(heading, variant):
    i = ARCHIVES[heading, variant]
    path = ASSETS / "baseline" / f"{i}.json"
    trace = read(path)
    trace.update(
        source="archive",
        source_commit=NORTH if heading == 0 else PIN,
        original_sha256=sha256_file(path),
    )
    return decorate(trace)


def compare(heading, variant, x=0, y=0):
    cfg = RunSpec(
        pack=pack().id,
        variant=variant,
        start=(x, y),
        heading=heading,
        strategy="all",
        bounds=(0, 0, 2, 2),
    )
    p = pack()
    timing, _ = flight_parameters(BASE, p.camera)
    config = dict(
        **cfg.model_dump(mode="json"),
        model_info=model().info,
        drone_profile=BASE,
        pack_version=p.meta["version"],
        pack_digest=p.digest,
        split=p.meta["split"],
        renderer=p.meta["renderer"],
        scenario=next(v for v in p.meta["variants"] if v["id"] == variant),
        timing_settings=vars(timing),
        strategies=list(STRATEGIES),
        planner_seed=cfg.seed,
        environment_seed=p.meta["renderer"]["seed"],
    )
    t = dict(
        id=uuid4().hex[:16],
        created=datetime.now(timezone.utc).isoformat(),
        source="recomputed",
        engine_base=PIN,
        status="complete",
        config=config,
        flights=[],
    )
    with GATE:
        for strategy in STRATEGIES:
            f = Flight(strategy, cfg, BASE, p, model())
            for _ in f.events:
                pass
            t["flights"].append(f.data)
    return decorate(t)


def prepare():
    from .scenery.coverage import evidence
    from .core import save

    p = pack()
    coverage = evidence(p)
    dest = BUILD / "maple"
    dest.mkdir(exist_ok=True, parents=True)
    for i, path in p.files.items():
        with Image.open(path) as image:
            crop, _ = _rgb_input(image)
            crop.save(dest / f"{i}.png")
            coverage[i]["crop_rgb_sha256"] = digest(crop.tobytes())
    save(BUILD / "coverage.json", coverage)
    geometry.cache_clear()
