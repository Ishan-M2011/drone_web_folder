"""Private local recording registry. Frames and labels are read through separate APIs."""

from __future__ import annotations

from array import array
from bisect import bisect_right
from contextlib import closing
from fractions import Fraction
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import tempfile
from threading import Lock
from typing import Annotated, Literal
from urllib.parse import urlsplit
import zlib

import av
from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .core import ROOT
from .model import sha256_file

LIBRARY = ROOT / "exports/integration/library"
MAX_FILE = 128 * 2**20
MAX_LIBRARY = 192 * 2**20
FORMATS = {
    ".mp4": ("mov", "video/mp4"),
    ".m4v": ("mov", "video/mp4"),
    ".mov": ("mov", "video/quicktime"),
    ".webm": ("matroska", "video/webm"),
    ".mkv": ("matroska", "video/x-matroska"),
}
router = APIRouter(prefix="/api/live")
_pending = Lock()

Category = Literal["flooded_areas", "fire", "collapsed_building", "traffic_incident"]
Split = Literal["development", "locked-test", "unassigned"]
Ident = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$")]
Checksum = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Text = Annotated[str, Field(min_length=1, max_length=1024)]
Spans = list[Annotated[list[float], Field(min_length=2, max_length=2)]]


class Schema(BaseModel):
    model_config = ConfigDict(
        strict=True, extra="forbid", allow_inf_nan=False, str_strip_whitespace=True
    )


class Incident(Schema):
    id: Ident
    label: Category
    clear: Spans
    uncertain: Spans = []
    crop: Spans | None = None
    crop_uncertain: Spans = []
    confidence: float | None = Field(None, ge=0, le=1)


def _check(spans, duration):
    previous = 0.0
    for start, end in spans:
        if not previous <= start < end <= duration:
            raise ValueError(
                "Intervals must be ordered, non-overlapping and inside the recording"
            )
        previous = end


class Review(Schema):
    annotation_source: Text
    source_lock: Checksum | None = None
    scope: list[Category] = Field(min_length=1, max_length=4)
    normal: Spans = []
    reviewed_intervals: Spans | None = None
    events: list[Incident] = []

    def validate_duration(self, duration):
        if len(self.scope) != len(set(self.scope)) or len(
            {e.id for e in self.events}
        ) != len(self.events):
            raise ValueError("Repeated incident ID or scope category")
        if not (self.normal or self.events or self.reviewed_intervals):
            raise ValueError("Omit review entirely for an unreviewed recording")
        _check(self.normal, duration)
        all_spans = list(self.normal)
        for event in self.events:
            if event.label not in self.scope or not (event.clear or event.uncertain):
                raise ValueError(
                    "Incident must identify visible or uncertain times in a reviewed category"
                )
            if event.crop is None and event.crop_uncertain:
                raise ValueError("A crop review is required to mark crop uncertainty")
            for clear, uncertain in [
                (event.clear, event.uncertain),
                (event.crop or [], event.crop_uncertain),
            ]:
                _check(clear, duration)
                _check(uncertain, duration)
                _check(sorted(clear + uncertain + self.normal), duration)
                all_spans.extend(clear + uncertain)
        if self.reviewed_intervals is not None:
            _check(self.reviewed_intervals, duration)
            if any(
                not any(x <= a < b <= y for x, y in self.reviewed_intervals)
                for a, b in all_spans
            ):
                raise ValueError("Marks must fall within a reviewed interval")


class Entry(Schema):
    recording_id: Ident
    file: Text | None = None
    url: Text | None = None
    sha256: Checksum
    split: Split
    source: Text
    license: Text
    license_url: Text | None = None
    credit: Text
    location: Text = "Private flight"
    date: Text = "Unknown date"
    title: Text = "Imported recording"
    description: Text = "Operator-selected recording"
    changes: Text = "No processing at import"
    limitations: Text = "Verify provenance and rights before reuse."
    rotation: Literal[0, 90, 180, 270] | None = None
    cuts: list[float] = []
    review: Review | None = None

    @model_validator(mode="after")
    def validate_source(self):
        if bool(self.file) == bool(self.url):
            raise ValueError("Choose exactly one local file or authorized URL")
        for address in (
            self.license_url,
            self.source if "://" in self.source else None,
        ):
            if not address:
                continue
            u = urlsplit(address)
            if (
                u.scheme != "https"
                or not u.hostname
                or u.username is not None
                or u.password is not None
            ):
                raise ValueError(
                    "Public attribution links must be HTTPS without credentials"
                )
        return self


class Manifest(Schema):
    version: Literal[1]
    recordings: list[Entry] = Field(min_length=1)


def _inside(path):
    """Local inputs are registered in place, never followed outside this checkout."""
    value = Path(path).resolve()
    if not value.is_relative_to(ROOT) or value.is_relative_to(ROOT / ".git"):
        raise ValueError("Choose a local file inside drone_web_folder")
    return value


def _database():
    if os.environ.get("RENDER"):
        raise ValueError("Local recording library disabled on hosted service")
    return _inside(LIBRARY / "index.sqlite3")


def _prepare():
    folder = _database().parent
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _read(query, params=()):
    if os.environ.get("RENDER") or not _database().exists():
        return []
    with closing(sqlite3.connect(_database().as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute(query, params).fetchall()


def _one(code, columns):
    rows = _read(f"SELECT {columns} FROM records WHERE code=?", (code,))
    if not rows:
        raise KeyError(code)
    return rows[0]


@lru_cache(maxsize=128)
def _sha(path, identity):
    return sha256_file(path)


def _verified(path, sha):
    stat = path.stat()
    if (
        not path.is_file()
        or _sha(
            path,
            (
                stat.st_dev,
                stat.st_ino,
                stat.st_size,
                stat.st_ctime_ns,
                stat.st_mtime_ns,
            ),
        )
        != sha
    ):
        raise ValueError(
            "Source media changed. Its metadata and review no longer apply."
        )
    return path


def path_for(id: str):
    relative, sha = _one(id, "path, sha")
    return _verified(_inside(ROOT / relative), sha)


def catalog():
    """List only media records. No filesystem locations, remote download URLs or annotations."""
    out = []
    for record, relative, sha in _read(
        "SELECT record,path,sha FROM records ORDER BY rowid"
    ):
        row = json.loads(record)
        try:
            _verified(_inside(ROOT / relative), sha)
        except (OSError, ValueError):
            row["available"] = False
        out.append(row)
    return out


def reference(id: str):
    """Scoring-only call. Unmarked and partially reviewed recordings differ from negatives."""
    raw, checksum = _one(id, "review, review_hash")
    if raw is None:
        return None
    if _hash(raw) != checksum:
        raise ValueError("The imported review changed")
    path_for(id)
    return dict(**json.loads(raw), lock=checksum)


def _hash(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _json(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _open(path, ext):
    if ext not in FORMATS:
        raise ValueError("Choose MP4, M4V, MOV, WebM or MKV")
    fmt = FORMATS[ext][0]
    # Force the expected demuxer before parsing. Disallow playlists, URL inputs
    # and MOV external data references, including on mislabeled uploads.
    options = {"fflags": "-genpts", "protocol_whitelist": "file"}
    if fmt == "mov":
        options["enable_drefs"] = "0"
    return av.open(path, mode="r", format=fmt, container_options=options)


def _video(file):
    if not file.streams.video:
        raise ValueError("No video stream")
    stream = file.streams.video[0]
    stream.cctx.thread_count = 1
    width, height = stream.cctx.width, stream.cctx.height
    if (
        min(width, height) < 1
        or max(width, height) > 8192
        or width * height > 34_000_000
    ):
        raise ValueError("Invalid or oversized video dimensions")
    return stream


def _inspect(path, ext, entry):
    """Decode once. Persist display PTS, including irregular spacing and nonzero starts."""
    stamps = array("q")
    with _open(path, ext) as video:
        stream = _video(video)
        unit = stream.time_base
        codec = stream.cctx.name
        w, h = stream.cctx.width, stream.cctx.height
        for frame in video.decode(stream):
            if (
                frame.pts is None
                or frame.time_base != unit
                or (stamps and frame.pts <= stamps[-1])
            ):
                raise ValueError(
                    "Recording must have strictly increasing presentation timestamps"
                )
            if frame.is_corrupt or (frame.width, frame.height) != (w, h):
                raise ValueError("Corrupt frame or resolution changed during recording")
            if not stamps:
                native_rotation = (-frame.rotation) % 360
                rotation = (
                    entry.rotation if entry.rotation is not None else native_rotation
                )
                if rotation not in (0, 90, 180, 270):
                    raise ValueError(
                        "Specify a supported clockwise rotation in the manifest"
                    )
            stamps.append(frame.pts)
            if len(stamps) > 2_000_000 or (stamps[-1] - stamps[0]) * unit > 7200:
                raise ValueError(
                    "Split recordings over two hours or two million frames"
                )
        if not stamps:
            raise ValueError("No decodable frames")
        duration = frame.duration
        if not duration and stream.duration:
            duration = (stream.start_time or 0) + stream.duration - stamps[-1]
        if not duration and video.duration:
            duration = round(Fraction(video.duration, av.time_base) / unit) - (
                stamps[-1] - stamps[0]
            )
        if not duration or duration < 0:
            raise ValueError("Missing final frame duration")
        span = (stamps[-1] - stamps[0] + duration) * unit
        if span > 7200:
            raise ValueError("Split recordings over two hours")
        rate = stream.average_rate or len(stamps) / span
    if rotation in (90, 270):
        w, h = h, w
    playable = (ext == ".mp4" and codec in {"h264", "av1"}) or (
        ext == ".webm" and codec in {"vp8", "vp9", "av1"}
    )
    duration_s = float(span)
    if entry.cuts != sorted(set(entry.cuts)) or any(
        not 0 < t < duration_s for t in entry.cuts
    ):
        raise ValueError("Cuts must increase inside the video timeline")
    if entry.review:
        entry.review.validate_duration(duration_s)
    details = dict(
        format=ext[1:],
        codec=codec,
        mime_type=FORMATS[ext][1],
        width=w,
        height=h,
        rotation=rotation,
        frames=len(stamps),
        time_base=str(unit),
        start_pts=stamps[0],
        duration_s=duration_s,
        average_rate=str(rate),
        browser_playable=playable
        and not rotation
        and not native_rotation
        and not stamps[0],
    )
    return details, zlib.compress(stamps.tobytes(), level=1)


def preview(id: str, seconds: float):
    """Return the displayed RGB frame, elapsed PTS and ordinal at the requested time."""
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("Invalid time")
    path = path_for(id)
    record, compressed = _one(id, "record,timeline")
    row = json.loads(record)
    stamps = array("q", zlib.decompress(compressed))
    unit = Fraction(row["time_base"])
    index = (
        bisect_right(stamps, seconds, key=lambda t: float((t - stamps[0]) * unit)) - 1
    )
    with _open(path, "." + row["format"]) as video:
        stream = _video(video)
        if index:
            video.seek(stamps[index], stream=stream, backward=True)
        for frame in video.decode(stream):
            if frame.pts == stamps[index]:
                image = frame.to_image(threads=1)
                if row["rotation"]:
                    image = image.rotate(-row["rotation"], expand=True)
                return image, float((frame.pts - stamps[0]) * unit), index
            if frame.pts > stamps[index]:
                break
    raise ValueError("Cannot retrieve registered frame")


def _allocated():
    return sum(path.stat().st_size for path in _prepare().iterdir() if path.is_file())


def register(entry: Entry, path: Path, *, store=False):
    """Commit one complete recording atomically. Identical registrations are reusable."""
    path = _verified(_inside(path), entry.sha256)
    ext = path.suffix.lower()
    folder = _prepare()
    code = "U" + _hash(entry.recording_id)[:12].upper()
    fingerprint = _hash(_json(entry.model_dump(exclude={"file", "url"})))
    existing = _read("SELECT fingerprint,record FROM records WHERE code=?", (code,))
    if existing:
        if fingerprint != existing[0][0]:
            raise ValueError(
                "Recording ID already bound to a different entry. Use a versioned ID."
            )
        path_for(code)
        return json.loads(existing[0][1])
    if store and path.stat().st_size > MAX_FILE:
        raise ValueError("File exceeds 128 MiB")
    details, timeline = _inspect(path, ext, entry)
    _verified(path, entry.sha256)
    row = entry.model_dump(exclude={"file", "url", "review"})
    row.update(
        details,
        id=code,
        code=code,
        group="imported",
        available=True,
        filename=code + ext,
        bytes=path.stat().st_size,
    )
    review = None
    if entry.review is not None:
        review = _json(
            dict(
                **entry.review.model_dump(),
                sha256=entry.sha256,
                recording_id=entry.recording_id,
                split=entry.split,
            )
        )
    with closing(sqlite3.connect(_database())) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS records (
            code TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, sha TEXT NOT NULL,
            split TEXT NOT NULL, path TEXT NOT NULL, record TEXT NOT NULL,
            timeline BLOB NOT NULL, review TEXT, review_hash TEXT)""")
        db.execute("BEGIN IMMEDIATE")
        if (
            entry.split != "unassigned"
            and db.execute(
                "SELECT 1 FROM records WHERE sha=? AND split NOT IN ('unassigned',?)",
                (entry.sha256, entry.split),
            ).fetchone()
        ):
            raise ValueError(
                "Identical media cannot be in both development and locked-test splits"
            )
        if (
            _allocated() + len(timeline) + len(_json(row)) + len(review or "")
            > MAX_LIBRARY
        ):
            raise ValueError("Local library storage limit reached")
        if store:
            if path.parent != folder:
                raise ValueError("Expected a staged private upload")
            target = folder / (entry.sha256 + ext)
            if target.exists():
                _verified(target, entry.sha256)
            else:
                os.link(path, target)
            path = target
        db.execute(
            "INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?)",
            (
                code,
                fingerprint,
                entry.sha256,
                entry.split,
                str(path.relative_to(ROOT)),
                _json(row),
                timeline,
                review,
                _hash(review) if review else None,
            ),
        )
    return row


def _loopback(request):
    if not request.client or request.client.host not in ("127.0.0.1", "::1"):
        return False
    try:
        host = request.url.hostname
        origin = request.headers.get("origin")
        if origin:
            u = urlsplit(origin)
            if u.netloc != request.url.netloc or u.scheme != request.url.scheme:
                return False
    except ValueError:
        return False
    return (
        host in ("localhost", "127.0.0.1", "::1")
        and request.headers.get("sec-fetch-site", "none") in ("none", "same-origin")
        and not os.environ.get("RENDER")
    )


def _accept_upload(path, sha):
    entry = Entry(
        recording_id="upload-" + sha[:24],
        file=path.name,
        sha256=sha,
        split="unassigned",
        source="Private local upload",
        license="Private use only",
        credit="Local operator",
        title="Uploaded recording",
        location="Local upload · " + sha[:6].upper(),
        limitations="Unreviewed. No ground-truth performance claims.",
    )
    return register(entry, path, store=True)


@router.post("/upload")
async def upload(request: Request, filename: str):
    """Bounded same-origin raw uploads. The server never fetches a client-supplied URL."""
    if not _loopback(request):
        raise HTTPException(403, "Uploads are available only on this Mac")
    ext = Path(filename).suffix.lower()
    if ext not in FORMATS:
        raise HTTPException(415, "Choose an MP4, M4V, MOV, WebM or MKV video")
    length = request.headers.get("content-length")
    if length and (
        not length.isdecimal() or len(length) > 10 or int(length) > MAX_FILE
    ):
        raise HTTPException(413, "This upload exceeds 128 MiB")
    if not _pending.acquire(blocking=False):
        raise HTTPException(429, "Another video is being imported")
    try:
        limit = min(MAX_FILE, MAX_LIBRARY - _allocated())
        with tempfile.NamedTemporaryFile(dir=_prepare(), suffix=ext) as target:
            digest = hashlib.sha256()
            async for chunk in request.stream():
                if target.tell() + len(chunk) > limit:
                    raise HTTPException(
                        413, "Upload exceeds the file or local library storage limit"
                    )
                target.write(chunk)
                digest.update(chunk)
            if not target.tell():
                raise HTTPException(422, "The file was empty")
            target.flush()
            row = await run_in_threadpool(
                _accept_upload, Path(target.name), digest.hexdigest()
            )
            return {"code": row["code"], "record": row}
    except (av.FFmpegError, OSError, ValueError, OverflowError, sqlite3.Error):
        raise HTTPException(
            422,
            "Cannot register video. Check the file format, timestamp track and available storage.",
        ) from None
    finally:
        _pending.release()
