"""Bounded, serial per-flight CPU measurements. No result cache or client-side labels."""

import base64
import io
import math
import bisect
import os
import json
import secrets
from functools import lru_cache
from threading import BoundedSemaphore, Lock
from time import monotonic

from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import Response, FileResponse
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from . import recordings, people, aerial_assets
from .core import model, read, BUILD, ROOT
from .observations import MODES
from . import generations, imports, measures
from .assessment import assess

router = APIRouter(prefix="/api/live")
# Fixed display order is independent of model outputs. Never pass a slug to an Observer.
ORDER = [
    "P02",
    "P03",
    "P04",
    "P01",
    "lake-charles",
    "austin",
    "orange-county",
    "key-bridge",
    "pine-island",
    "kilauea-rescue",
    "study-a",
    "study-b",
    "fire",
    "traffic_incident",
    "normal",
    "flooded_areas",
    "collapsed_building",
    "ill-river",
]
ALIASES = {f"F{i:02d}": k for i, k in enumerate(ORDER, 1)}
MAX_SESSIONS = 8
TTL = 240
sessions = {}
guard = Lock()
work = BoundedSemaphore(1)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Calibration(Strict):
    fov_deg: float = Field(default=72, ge=20, le=110)
    tilt_deg: float = Field(default=0, ge=0, le=55)
    altitude_m: float = Field(default=100, ge=10, le=250)
    speed_mps: float = Field(default=12, ge=0.5, le=50)
    resolution: int = Field(default=960, ge=224, le=1920)
    delay_s: float = Field(default=0.25, ge=0, le=30)
    sensor_range_m: float = Field(default=30, ge=0, le=300)
    uncertainty_m: float = Field(default=0, ge=0, le=10)
    offset_m: float = Field(default=0, ge=-10, le=10)
    accel_mps2: float = Field(default=3, ge=0.1, le=30)
    budget_s: float = Field(default=90, ge=5, le=180)


class Settings(Strict):
    mode: Literal["video", "map"] = "video"
    source: str = Field(default="F01", max_length=45)
    model_id: str = Field(default="aider", max_length=32)
    reveal: bool = True
    strategy: Literal["grid", "bayes", "mcts"] = "grid"
    seed: int = Field(default=42, ge=0, le=999999)
    method: Literal["center", "full", "tiles", "multi", "region", "smooth"] = "center"
    hz: Literal[0.5, 1, 2, 4] = 1
    threshold: float = Field(default=0.75, ge=0.5, le=1)
    confirmations: int = Field(default=2, ge=1, le=5)
    detector: Literal["e00", "land", "water"] | None = None
    calibration: Calibration = Field(default_factory=Calibration)


def imported():
    return [] if os.getenv("RENDER") else imports.catalog()


def recording_preview(key, t):
    if key.startswith("U"):
        return imports.preview(key, t)
    return recordings.preview(key, t)


def summary(record, rows):
    return measures.summarize(
        record,
        rows,
        imports.reference(record["id"]) if record.get("group") == "imported" else None,
    )


def media(alias):
    if alias.startswith("U"):
        for rec in imported():
            if rec["id"] == alias and rec["available"]:
                return rec
        raise HTTPException(404, "Recording unavailable")
    key = ALIASES.get(alias)
    entry = next(
        (r for r in recordings.catalog() if r["id"] == key and r["available"]), None
    )
    if not entry:
        raise HTTPException(404, "Recording unavailable")
    return entry


def encode(im, fmt="PNG"):
    stream = io.BytesIO()
    im.save(
        stream, fmt, **({"quality": 90} if fmt == "JPEG" else {"compress_level": 1})
    )
    return stream.getvalue()


def uri(im, fmt="PNG"):
    return (
        "data:image/"
        + fmt.lower()
        + ";base64,"
        + base64.b64encode(encode(im, fmt)).decode("ascii")
    )


@router.get("/catalog")
def catalog():
    data = {row["id"]: row for row in recordings.catalog()}
    videos = [
        dict(
            code=code,
            notice=data[key].get("notice"),
            license_url=data[key].get("license_url"),
            **{
                k: data[key][k]
                for k in (
                    "location",
                    "duration_s",
                    "width",
                    "height",
                    "format",
                    "credit",
                    "license",
                    "date",
                )
            },
        )
        for code, key in ALIASES.items()
        if key in data and data[key]["available"]
    ]
    for n, item in enumerate(imported(), 1):
        if item["available"]:
            videos.append(
                dict(
                    code=item["id"],
                    location="Local flight " + str(n),
                    date="Private",
                    credit="Local recording",
                    license="Local use",
                    license_url=None,
                    imported=True,
                    **{
                        k: item[k]
                        for k in (
                            "duration_s",
                            "width",
                            "height",
                            "format",
                            "browser_playable",
                        )
                    },
                )
            )
    info = model().info
    models = generations.registry()
    return dict(
        flights=videos,
        models=models,
        default_model="g3"
        if any(x["id"] == "g3" and x["available"] for x in models)
        else "aider",
        uploads=not os.getenv("RENDER"),
        scenes=aerial_assets.scenes(),
        methods=MODES,
        detectors=people.available(),
        model={
            k: info[k]
            for k in (
                "sha256",
                "name",
                "labels",
                "runtime",
                "preprocessing",
                "source_sha256",
                "versions",
            )
        },
    )


@router.get("/inventory")
def inventory():
    data = {row["id"]: row for row in recordings.catalog()}
    return [dict(code=k, **data[v]) for k, v in ALIASES.items()] + imported()


@router.get("/stream/{alias}")
def stream(alias: str):
    rec = media(alias)
    path = (
        imports.path_for(rec["id"])
        if rec["group"] == "imported"
        else recordings.path_for(rec["id"])
    )
    return FileResponse(
        path,
        media_type=rec["mime_type"],
        headers={"Cache-Control": "private, no-store"},
    )


@lru_cache(maxsize=6)
def _poster(key):
    return encode(recording_preview(key, 0)[0], "JPEG")


@router.get("/poster/{alias}")
def poster(alias: str):
    return Response(_poster(media(alias)["id"]), media_type="image/jpeg")


@router.get("/map/{scene}")
def map_preview(scene: str):
    try:
        im = aerial_assets.map_image(scene).copy()
    except (OSError, ValueError, KeyError):
        raise HTTPException(404, "Install the verified map pack first") from None
    im.thumbnail((1200, 1200))
    return Response(encode(im, "JPEG"), media_type="image/jpeg")


@router.get("/preview/{scene}")
def preview(scene: str, calibration: Calibration = Depends()):
    from .aerial import Search

    try:
        with work:
            search = Search(scene, "grid", 42, calibration.model_dump())
            return Response(encode(search.observe(), "JPEG"), media_type="image/jpeg")
    except (OSError, ValueError, KeyError):
        raise HTTPException(422, "Scene or field of view unavailable") from None


@router.get("/evidence")
def reports():
    evidence = {
        name: read(BUILD / (name + ".json"))
        if (BUILD / (name + ".json")).exists()
        else None
        for name in ["live-pilot", "route-pilot", "new-pilot"]
    }
    # The written reports travel with source. Raw run receipts remain local.
    evidence["reports"] = {
        title: (ROOT / "research" / f"{title}.md").read_text(encoding="utf-8")
        for title in ("live-findings", "flood-followup", "route-findings")
    }
    return evidence


def imported_samples(record):
    """Mirror private_replay's time-grid tolerance on the first displayed PTS."""
    with imports._open(imports.path_for(record["id"]), "." + record["format"]) as file:
        stream = imports._video(file)
        n = 0
        previous = -1
        for i, frame in enumerate(file.decode(stream)):
            stamp = float((frame.pts - record["start_pts"]) * frame.time_base)
            if stamp <= previous or not math.isfinite(stamp):
                raise ValueError("Source clock changed")
            previous = stamp
            if stamp + 1e-6 < n:
                continue
            image = frame.to_image(threads=1)
            if record["rotation"]:
                image = image.rotate(-record["rotation"], expand=True)
            yield image, stamp, i
            n = max(n + 1, math.floor(stamp) + 1)


def compact(geo):
    return (
        {
            k: v
            for k, v in geo.items()
            if k not in ("heatmap", "coverage_grid", "ai_grid")
        }
        if geo
        else None
    )


class Session:
    def __init__(self, cfg):
        self.cfg = cfg
        self.lock = Lock()
        self.touched = monotonic()
        self.rows = []
        self.finished = self.cancelled = False
        self.frame = self.reader = self.search = self.record = None
        self.failure = None
        self.model_info = next(
            (
                m
                for m in generations.registry()
                if m["id"] == cfg.model_id and m["available"]
            ),
            None,
        )
        if not self.model_info:
            raise ValueError("Choose an installed, verified system")
        if cfg.model_id != "aider" and (
            cfg.hz != 1
            or cfg.detector
            or cfg.method != "center"
            or cfg.confirmations != 2
            or cfg.threshold != 0.75
        ):
            raise ValueError(
                "The selected study system requires its frozen policy and cadence"
            )
        if cfg.detector and not any(
            i["id"] == cfg.detector for i in people.available()
        ):
            raise ValueError("Detector unavailable")
        private = False
        if cfg.mode == "video":
            self.record = media(cfg.source)
            private = self.record["group"] == "imported"
            if private and cfg.hz != 1:
                raise ValueError("Imported recordings use the study cadence of 1 Hz")
            self.reader = (
                imported_samples(self.record)
                if private
                else recordings.Flight(self.record["id"], cfg.hz)
            )
            self.limit = self.record["duration_s"]
            self.delay = 0.25
        else:
            from .aerial import Search

            opts = cfg.calibration.model_dump()
            opts["sample_s"] = 1 / cfg.hz
            self.search = Search(cfg.source, cfg.strategy, cfg.seed, opts)
            self.limit = opts["budget_s"]
            self.delay = opts["delay_s"]
        self.watch = generations.Pipeline(
            cfg.model_id,
            route=bool(self.search),
            private=private,
            method=cfg.method,
            threshold=cfg.threshold,
            confirmations=cfg.confirmations,
            detector=cfg.detector,
        )

    def experiment_record(self):
        if self.record:
            return self.record
        import hashlib

        src = aerial_assets.record(self.cfg.source)
        fingerprint = hashlib.sha256(
            json.dumps(src, sort_keys=True).encode()
        ).hexdigest()
        return dict(
            id=self.cfg.source,
            group="map",
            sha256=fingerprint,
            duration_s=self.limit,
            strategy=self.cfg.strategy,
            seed=self.cfg.seed,
            calibration=self.cfg.calibration.model_dump(),
        )

    def close(self):
        if self.reader:
            self.reader.close()
            self.reader = None
        self.watch.close()
        self.frame = None

    def report(self, reveal):
        record = self.experiment_record()
        allowed = reveal and self.finished and not self.failure
        shown = (
            record
            if allowed
            else dict(
                code=self.cfg.source, duration_s=self.limit, sha256=record["sha256"]
            )
        )
        return dict(
            record=shown,
            settings=self.cfg.model_dump(),
            models={
                self.cfg.model_id: dict(
                    status="failed"
                    if self.failure
                    else "complete"
                    if self.finished
                    else "partial",
                    error=self.failure,
                    info=self.model_info,
                    rows=self.rows,
                    summary=summary(record, self.rows) if allowed else None,
                )
            },
        )

    def finish(self):
        self.finished = True
        # Release the decoder and temporal state, retaining one inspector still
        # until explicit close or idle expiry. Never decode additional frames.
        last_frame = self.frame
        self.close()
        self.frame = last_frame
        result = dict(
            done=True,
            observations=len(self.rows),
            review=None,
            source=None,
            summary=None,
        )
        if self.cfg.reveal and self.rows and not self.failure:
            result["summary"] = summary(self.experiment_record(), self.rows)
            result["source"] = self.record
            if (
                self.record
                and self.cfg.model_id == "aider"
                and self.record["group"] != "imported"
            ):
                result["review"] = assess(self.record, self.rows)
        return result

    def step(self, visuals=True):
        if self.finished or (self.search and self.search.done):
            return self.finish()
        if self.search:
            t = self.search.elapsed_s
            im = self.search.observe()
            frame = len(self.rows)
            shot = 0
        else:
            try:
                im, t, frame = next(self.reader)
            except StopIteration:
                return self.finish()
            shot = bisect.bisect_right(self.record.get("cuts", []), t)
        try:
            data = self.watch.inspect(
                im, t, delay=self.delay, limit=self.limit, shot=shot, visuals=visuals
            )
        except Exception:
            self.failure = "Inference interrupted"
            self.rows.append(
                dict(
                    model_id=self.cfg.model_id,
                    frame=frame,
                    time_s=t,
                    shot=shot,
                    index=len(self.rows),
                    source_sha256=generations.checksum(im),
                    error=self.failure,
                    scores=None,
                    alerts=[],
                )
            )
            raise
        row = data["measurement"]
        row.update(frame=frame, index=len(self.rows))
        geo = None
        if self.search:
            # The existing planner consumes 1 - normal. Multi-label evidence uses
            # the largest independent emergency probability, without normalizing.
            if self.cfg.model_id == "aider":
                strength = 1 - row["scores"]["normal"]
            else:
                strength = max(row["scores"][k] for k in generations.TARGETS)
            geo = self.search.advance(
                {"normal": 1 - strength},
                row["raw"][row["selected"]]["box"],
                input_boxes=[v["box"] for v in row["raw"]],
            )
            geo["evidence_strength"] = strength
            row["alerts"] = [dict(a, position=geo["position"]) for a in row["alerts"]]
        self.rows.append(dict(**row, geo=compact(geo)))
        self.frame = im
        if len(self.rows) >= max(8, math.ceil(self.limit * self.cfg.hz) + 2):
            raise ValueError("Flight exceeded expected source timing")
        if not visuals:
            return dict(done=False, measurement=row, geo=geo)
        aux = data["aux"]
        return dict(
            done=False,
            measurement=row,
            geo=geo,
            camera=uri(im, "JPEG"),
            overlays=data["overlays"],
            inputs=[v if isinstance(v, str) else uri(v) for v in data["inputs"]],
            detector_input=uri(aux) if aux else None,
        )


@router.get("/result/{key}")
def results(key: str, reveal: bool = False, fmt: Literal["json", "csv"] = "json"):
    f = acquire(key)
    try:
        result = f.report(reveal)
        if fmt == "csv":
            return Response(
                measures.csv_export(result),
                media_type="text/csv",
                headers={
                    "Content-Disposition": 'attachment; filename="observations.csv"'
                },
            )
        return result
    finally:
        f.touched = monotonic()
        release(f, key)


def expire():
    for key, flight in list(sessions.items()):
        if monotonic() - flight.touched > TTL and flight.lock.acquire(False):
            try:
                flight.close()
                del sessions[key]
            finally:
                flight.lock.release()


@router.post("/start")
def start(cfg: Settings):
    with guard:
        expire()
        if len(sessions) >= MAX_SESSIONS:
            raise HTTPException(
                429,
                "All CPU sessions are busy. End an earlier flight or retry shortly.",
            )
        try:
            flight = Session(cfg)
        except (ValueError, KeyError, FileNotFoundError) as e:
            raise HTTPException(
                422, str(e) if isinstance(e, ValueError) else "Unavailable source"
            ) from None
        key = secrets.token_urlsafe(24)
        sessions[key] = flight
        return dict(
            session=key,
            settings=cfg.model_dump(),
            limit_s=flight.limit,
            delay_s=flight.delay,
            initial=flight.search.state() if flight.search else None,
        )


def acquire(key):
    with guard:
        expire()
        f = sessions.get(key)
        if not f:
            raise HTTPException(410, "Flight expired. Start another flight.")
        if not f.lock.acquire(False):
            raise HTTPException(409, "A frame is already in flight.")
        f.touched = monotonic()
        return f


@router.post("/next/{key}/{index}")
def step(key: str, index: int):
    f = acquire(key)
    try:
        if index != len(f.rows):
            raise HTTPException(409, "Stale observation index")
        with work:
            return f.step()
    except (OSError, ValueError, RuntimeError) as err:
        f.failure = "Incomplete flight"
        f.close()
        f.finished = True
        raise HTTPException(
            422,
            str(err)
            if isinstance(err, ValueError) and "/" not in str(err)
            else "Source could not be processed. Check the installed assets and calibration.",
        ) from None
    finally:
        f.touched = monotonic()
        release(f, key)


@router.get("/frame/{key}/{index}")
def image(key: str, index: int):
    f = acquire(key)
    try:
        if f.frame is None or index != len(f.rows) - 1:
            raise HTTPException(410, "Pause at the current frame to export")
        return Response(
            encode(f.frame),
            media_type="image/png",
            headers={"Cache-Control": "no-store"},
        )
    finally:
        release(f, key)


def release(f, key):
    with guard:
        if f.cancelled:
            f.close()
            sessions.pop(key, None)
        f.lock.release()


@router.post("/close/{key}")
def close(key: str):
    with guard:
        f = sessions.get(key)
        if not f:
            return {"closed": True}
        if not f.lock.acquire(False):
            # A client leaving during inference must never race the PyAV decoder.
            f.cancelled = True
            return {"closed": False}
        try:
            f.close()
            sessions.pop(key, None)
        finally:
            f.lock.release()
    return {"closed": True}
