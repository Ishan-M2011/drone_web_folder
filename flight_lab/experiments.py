"""Serial, matched-camera model comparisons with local recovery and blind replay."""

from __future__ import annotations

from contextlib import ExitStack, closing
from datetime import datetime, timezone
import json
import secrets
import sqlite3
from threading import Event, RLock, Thread
from typing import Literal
import zlib

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import Field

from . import aerial_assets, generations, imports, live, measures
from .aerial_camera import Camera
from .core import ROOT
from .observations import checksum


def _local(request: Request):
    if not imports._loopback(request):
        raise HTTPException(403, "The experiment library is local to this Mac.")


router = APIRouter(prefix="/api/experiments", dependencies=[Depends(_local)])
DIRECTORY = ROOT / "exports/integration/experiments"
MAX_BYTES = 45 * 1024**2
_guard = RLock()
_active = {}
_IN_PROGRESS = {"running", "queued"}


class Plan(live.Strict):
    source: str = Field(min_length=1, max_length=45)
    mode: Literal["video", "map"] = "video"
    models: list[str] = Field(min_length=2, max_length=10)
    calibration: live.Calibration = Field(default_factory=live.Calibration)


def _json(obj):
    return json.dumps(obj, allow_nan=False, separators=(",", ":"))


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _db():
    path = DIRECTORY / "jobs.sqlite3"
    if not path.resolve().is_relative_to(ROOT) or path.is_symlink():
        raise HTTPException(409, "Invalid local experiment folder.")
    DIRECTORY.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS runs (
        id TEXT NOT NULL, attempt INTEGER NOT NULL, status TEXT NOT NULL,
        plan TEXT NOT NULL, identity TEXT NOT NULL, record TEXT,
        PRIMARY KEY(id,attempt))""")
    db.execute("""CREATE TABLE IF NOT EXISTS captures (
        id TEXT NOT NULL, attempt INTEGER NOT NULL, ordinal INTEGER NOT NULL,
        data BLOB NOT NULL, PRIMARY KEY(id,attempt,ordinal))""")
    return db


def _run(db, job, attempt=None):
    row = db.execute(
        "SELECT * FROM runs WHERE id=? AND (attempt=? OR ? IS NULL) ORDER BY attempt DESC LIMIT 1",
        (job, attempt, attempt),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Unknown experiment or attempt.")
    return row


def _state(run):
    data = json.loads(run["status"])
    with _guard:
        event = _active.get((run["id"], run["attempt"]))
    if data["state"] in _IN_PROGRESS:
        if event is None:
            data.update(
                state="interrupted",
                error="Worker interrupted. Resume to rebuild the temporal state.",
            )
        elif event.is_set():
            data["pause_requested"] = True
    return data


def _persist(db, current, **change):
    current.update(change, updated_utc=_now())
    db.execute(
        "UPDATE runs SET status=? WHERE id=? AND attempt=?",
        (_json(current), current["id"], current["attempt"]),
    )


def _fits(n=0):
    # Reserve space for final status and SQLite page growth. Do not evict prior trials.
    return (DIRECTORY / "jobs.sqlite3").stat().st_size + n + 65536 < MAX_BYTES


def _identity(plan):
    if len(set(plan.models)) != len(plan.models):
        raise HTTPException(422, "Choose distinct models.")
    available = {m["id"]: m for m in generations.registry() if m["available"]}
    if any(k not in available for k in plan.models):
        raise HTTPException(422, "Selected model is unavailable.")
    # Keep historical benchmark measurements out of both replay and exports.
    return {
        k: {f: v for f, v in available[k].items() if f not in ("benchmark", "source")}
        for k in plan.models
    }


def _capture(db, job, attempt, index):
    row = db.execute(
        "SELECT data FROM captures WHERE id=? AND attempt=? AND ordinal=?",
        (job, attempt, index),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Unknown sample index.")
    return json.loads(zlib.decompress(row["data"]))


class Mismatch(ValueError):
    """An unmatched observation cannot be included in a controlled comparison."""


def _signature(row):
    return (
        row["time_s"],
        row["frame"],
        row["source_sha256"],
        row.get("size"),
        row.get("shot"),
        (row.get("geo") or {}).get("position"),
    )


def _follow(leader):
    # Within each cycle the leader decodes once before its peers read the same RGB.
    # There is no lookahead, interpolation or queue of full-resolution images.
    while not leader.finished:
        last = leader.rows[-1]
        yield leader.frame, last["time_s"], last["frame"]


def _step(sessions):
    aligned = {}
    done = 0
    for key, session in sessions.items():
        # Share the existing CPU slot. Allow interactive requests between models.
        try:
            with live.work:
                response = session.step(visuals=False)
        except Exception:
            # Preserve a timestamped unanswered row if decoding succeeded but
            # inference failed. Do not label models still waiting as negative.
            if not session.rows or not session.rows[-1].get("error"):
                raise
            failed = dict(session.rows[-1])
            if session.search:
                search = session.search
                failed["geo"] = dict(
                    **search.observation(),
                    scene_id=search.scene["id"],
                    calibration=search.calibration,
                    seed=search.seed,
                    strategy=search.strategy,
                )
                failed["size"] = [search.camera.width, search.camera.height]
            else:
                failed["size"] = [session.record["width"], session.record["height"]]
            if aligned and _signature(next(iter(aligned.values()))) != _signature(
                failed
            ):
                raise Mismatch("Unanswered observation has a different camera pose.")
            aligned[key] = failed
            for model in sessions:
                if model not in aligned:
                    aligned[model] = dict(
                        failed,
                        model_id=model,
                        error="Peer inference failed before this model ran",
                    )
            return aligned
        if response["done"]:
            done += 1
            continue
        row = dict(response["measurement"], geo=live.compact(response.get("geo")))
        if aligned and _signature(next(iter(aligned.values()))) != _signature(row):
            raise Mismatch("Model inputs did not share a frame and presentation time.")
        aligned[key] = row
    if 0 < done < len(sessions):
        raise Mismatch("Different sample counts for the same flight.")
    return aligned


def _execute(db, job, attempt, stop, resources):
    run = _run(db, job, attempt)
    plan = Plan.model_validate_json(run["plan"])
    state = _state(run)
    with db:
        _persist(db, state, state="running")
    sessions = {}
    for key in plan.models:
        session = live.Session(
            live.Settings(
                source=plan.source,
                mode=plan.mode,
                model_id=key,
                strategy="grid",
                calibration=plan.calibration,
                reveal=False,
            )
        )
        resources.callback(session.close)
        if sessions and plan.mode == "video":
            session.reader.close()
            session.reader = _follow(next(iter(sessions.values())))
        sessions[key] = session
    first = sessions[plan.models[0]]
    record = first.experiment_record()
    if any(
        s.limit != first.limit or s.experiment_record() != record
        for s in sessions.values()
    ):
        raise Mismatch("Contradictory source metadata.")
    # Recover by recomputing from the start. Rolling windows and motion trackers cannot
    # safely be rebuilt by jumping directly to the last committed presentation time.
    prefix = 0
    if attempt > 1:
        previous = _run(db, job, attempt - 1)
        prefix = json.loads(previous["status"])["samples"]
        if previous["record"] and json.loads(previous["record"]) != json.loads(
            _json(record)
        ):
            raise Mismatch("Recording metadata changed.")
    with db:
        db.execute(
            "UPDATE runs SET record=? WHERE id=? AND attempt=?",
            (_json(record), job, attempt),
        )
    while not stop.is_set():
        rows = _step(sessions)
        i = state["samples"]
        if not rows:
            if i < prefix or not i:
                raise Mismatch("Source ended before the expected samples.")
            return "complete"
        lead = rows[plan.models[0]]
        if i < prefix:
            archived = _capture(db, job, attempt - 1, i)[plan.models[0]]
            if _signature(archived) != _signature(json.loads(_json(lead))):
                raise Mismatch(
                    "Recovered source no longer matches the saved observations."
                )
        block = zlib.compress(_json(rows).encode(), level=1)
        if not _fits(len(block)):
            return "full"
        with db:
            db.execute(
                "INSERT INTO captures VALUES (?,?,?,?)", (job, attempt, i, block)
            )
            _persist(
                db,
                state,
                samples=i + 1,
                progress=min(0.999, lead["time_s"] / first.limit),
            )
        if any(r.get("error") for r in rows.values()):
            raise Mismatch(
                "Inference failed. Unanswered observations and earlier samples are preserved."
            )
        # Sessions use the row count for sequencing. Compressed storage owns the
        # output history, so release accumulated per-view arrays and model diagnostics.
        for session in sessions.values():
            session.rows[-1] = {}
    return "paused"


def _worker(job, attempt, stop):
    key = (job, attempt)
    try:
        with closing(_db()) as db:
            try:
                with ExitStack() as resources:
                    state = _execute(db, job, attempt, stop, resources)
                change = {"state": state}
                if state == "complete":
                    change["progress"] = 1.0
                if state == "full":
                    change.update(
                        state="failed",
                        error="45 MiB experiment store full. Export private results before archiving the store.",
                    )
            except Mismatch as error:
                change = dict(state="failed", error=str(error))
            except Exception as error:
                # Preserve the committed prefix even on decode, model or storage errors.
                # File paths, model internals and untrusted metadata do not belong in HTTP.
                change = dict(
                    state="failed",
                    error=f"{type(error).__name__} after the last saved sample. Check the source and installed models, then resume.",
                )
            with _guard, db:
                _persist(db, json.loads(_run(db, job, attempt)["status"]), **change)
                _active.pop(key, None)
    finally:
        with _guard:
            _active.pop(key, None)


def _launch(plan, job=None):
    identity = _identity(plan)
    with _guard, closing(_db()) as db:
        if _active:
            raise HTTPException(
                409,
                "A comparison is already active. Pause it or wait until it finishes.",
            )
        if not _fits():
            raise HTTPException(507, "Local experiment storage is full.")
        attempt = 1
        if job is None:
            job = secrets.token_hex(12)
        else:
            old = _run(db, job)
            if _state(old)["state"] not in ("paused", "failed", "interrupted"):
                raise HTTPException(409, "Only unfinished comparisons can resume.")
            if json.loads(old["identity"]) != json.loads(_json(identity)):
                raise HTTPException(
                    409,
                    "Model versions or settings changed. Start a separate comparison.",
                )
            attempt = old["attempt"] + 1
        status = dict(
            id=job,
            attempt=attempt,
            state="queued",
            samples=0,
            progress=0.0,
            source=plan.source,
            mode=plan.mode,
            models=plan.models,
            started_utc=_now(),
        )
        with db:
            db.execute(
                "INSERT INTO runs VALUES (?,?,?,?,?,NULL)",
                (job, attempt, _json(status), plan.model_dump_json(), _json(identity)),
            )
        stop = Event()
        _active[job, attempt] = stop
        try:
            Thread(
                target=_worker,
                args=(job, attempt, stop),
                name="model-comparison",
                daemon=True,
            ).start()
        except Exception:
            _active.pop((job, attempt), None)
            raise
    return status


@router.post("")
def start(plan: Plan):
    if plan.mode == "video":
        live.media(plan.source)
    elif plan.source not in {s["id"] for s in aerial_assets.scenes() if s["available"]}:
        raise HTTPException(422, "Aerial scene unavailable.")
    return _launch(plan)


@router.get("")
def history():
    with _guard, closing(_db()) as db:
        rows = db.execute("""SELECT * FROM runs WHERE rowid IN
            (SELECT max(rowid) FROM runs GROUP BY id) ORDER BY rowid DESC LIMIT 50""").fetchall()
        return [_state(run) for run in rows]


@router.get("/{job}")
def status(job: str):
    with _guard, closing(_db()) as db:
        return _state(_run(db, job))


@router.post("/{job}/pause")
def pause(job: str):
    with _guard, closing(_db()) as db:
        run = _run(db, job)
        event = _active.get((job, run["attempt"]))
        if event:
            event.set()
        return _state(run)


@router.post("/{job}/resume")
def resume(job: str):
    with closing(_db()) as db:
        plan = Plan.model_validate_json(_run(db, job)["plan"])
    return _launch(plan, job)


@router.get("/{job}/result")
def result(
    job: str,
    reveal: bool = False,
    fmt: Literal["json", "csv"] = "json",
    attempt: int | None = None,
):
    with closing(_db()) as db:
        with _guard:
            run = _run(db, job, attempt)
            state = _state(run)
        exposed = bool(reveal and state["state"] == "complete")
        record = json.loads(run["record"] or "{}")
        if not exposed:
            record = {
                k: v
                for k, v in record.items()
                if k
                in (
                    "duration_s",
                    "frames",
                    "width",
                    "height",
                    "format",
                    "average_rate",
                    "sha256",
                    "time_base",
                    "rotation",
                    "browser_playable",
                )
            }
        record["code"] = state["source"]
        models = {
            k: dict(
                rows=[],
                summary=None,
                status=state["state"],
                error=state.get("error"),
                info=identity,
            )
            for k, identity in json.loads(run["identity"]).items()
        }
        blocks = db.execute(
            "SELECT data FROM captures WHERE id=? AND attempt=? AND ordinal<? ORDER BY ordinal",
            (job, run["attempt"], state["samples"]),
        )
        for packed in blocks:
            for key, row in json.loads(zlib.decompress(packed["data"])).items():
                models[key]["rows"].append(row)
    if exposed:
        for item in models.values():
            item["summary"] = live.summary(record, item["rows"])
    data = dict(
        record=record,
        models=models,
        status=state,
        settings=json.loads(run["plan"]),
        revealed=exposed,
        replay=True,
    )
    if fmt == "csv":
        return Response(
            measures.csv_export(data),
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="comparison-{state["id"]}.csv"'
            },
        )
    return data


def _map_frame(geo):
    scene = aerial_assets.metadata(aerial_assets.record(geo["scene_id"]))
    camera = Camera(scene, geo["calibration"], geo["seed"])
    cell = tuple(
        round((v * camera.span - x) / camera.step)
        for v, x in zip(geo["position"], camera.origin, strict=True)
    )
    if camera.normalized(cell) != geo["position"]:
        raise Mismatch("Invalid pose")
    return camera.capture(aerial_assets.map_image(geo["scene_id"]), cell).convert("RGB")


@router.get("/{job}/frame/{index}")
def frame(job: str, index: int, attempt: int | None = None, lossless: bool = False):
    with closing(_db()) as db:
        run = _run(db, job, attempt)
        sample = next(iter(_capture(db, job, run["attempt"], index).values()))
        record = json.loads(run["record"])
    try:
        if sample.get("geo"):
            image = _map_frame(sample["geo"])
        else:
            image, t, i = live.recording_preview(record["id"], sample["time_s"])
            if t != sample["time_s"] or i != sample["frame"]:
                raise Mismatch("Wrong presentation timestamp")
        if checksum(image) != sample["source_sha256"]:
            raise Mismatch("Frame changed")
    except (ValueError, KeyError, OSError):
        raise HTTPException(
            409, "Source changed or unavailable. Original measurements retained."
        ) from None
    return Response(
        live.encode(image, "PNG" if lossless else "JPEG"),
        media_type="image/png" if lossless else "image/jpeg",
        headers={
            "Cache-Control": "no-store",
            "X-Source-SHA256": sample["source_sha256"],
        },
    )
