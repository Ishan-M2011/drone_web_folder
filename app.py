"""AIDER Flight Lab. Local recorded video, simulation and isolated CPU research."""

import io
import os
from typing import Literal
from urllib.parse import urlsplit
from functools import lru_cache
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from flight_lab.core import (
    ASSETS,
    BUILD,
    ROOT,
    LABELS,
    ARCHIVES,
    pack,
    model,
    read,
    digest,
)
from flight_lab.media import source, capture
from flight_lab.routes import archive, compare
from flight_lab.study import (
    Submission,
    frozen,
    evaluate,
    HUMAN,
    AI,
    canonical,
    validate,
)
from flight_lab.model import sha256_file
from flight_lab.research_api import router
from flight_lab.live import router as live_router
from flight_lab import imports, experiments

app = FastAPI(title="AIDER Flight Lab", docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(router)
app.include_router(live_router)
app.include_router(imports.router)
app.include_router(experiments.router)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
library = read(ROOT / "protocols" / "library.json")
study, protocol_id = frozen()
videos = {c["id"]: c for c in library + study["clips"]}
ready = read(BUILD / "ready.json")
if ready.get("research") != digest(
    (ROOT / "protocols" / "research-assets.json").read_bytes()
):
    raise RuntimeError("Research asset revision mismatch. Run python -m tools.build")
if ready["study"] != protocol_id or ready["assets"] != digest(
    (ROOT / "protocols" / "assets.json").read_bytes()
):
    raise RuntimeError("Run python -m tools.build for these assets")
model()
pack()


def verified_study():
    path = BUILD / "study-results.json"
    record = read(ROOT / "protocols" / "study-result.json")
    if sha256_file(path) != record["sha256"]:
        raise RuntimeError("Study result mismatch. Run python -m tools.build")
    result = read(path)
    sub = Submission.model_validate(result["review"])
    validate(sub, study, protocol_id)
    if not (
        result["protocol"] == study
        and sub.annotation_source == result["annotation_source"] == AI
        and digest(canonical(sub)) == record["review_sha256"] == result["review_sha256"]
    ):
        raise RuntimeError("Incorrect study result identity")
    return path, canonical(sub)


study_path, sealed_marks = verified_study()


@app.middleware("http")
async def security(request: Request, call_next):
    if request.method == "POST":
        origin = request.headers.get("origin")
        if origin and (
            urlsplit(origin).scheme not in {"https", "http"}
            or urlsplit(origin).netloc.lower()
            != request.headers.get("host", "").lower()
        ):
            return Response(status_code=403)
        size = request.headers.get("content-length", "0")
        limit = imports.MAX_FILE if request.url.path == "/api/live/upload" else 100000
        if not size.isdecimal() or len(size) > 10 or int(size) > limit:
            return Response(status_code=413)
    if (
        request.url.path.startswith("/api/live/")
        and not os.getenv("RENDER")
        and request.client
        and request.client.host != "testclient"
        and not imports._loopback(request)
    ):
        return Response(status_code=403)
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; object-src 'none'; frame-ancestors 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; media-src 'self'; base-uri 'self'"
    )
    if request.url.path == "/" or request.url.path.endswith((".js", ".css")):
        r.headers["Cache-Control"] = "no-cache"
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    return r


@app.get("/archive")
def archive_lab():
    return FileResponse(ROOT / "static" / "archive.html")


@app.get("/")
def home():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/healthz")
def health():
    ok = all(source(k, k not in LABELS).is_file() for k in videos) and all(
        (BUILD / k / "trace.json").is_file() for k in LABELS
    )
    ok = (
        ok
        and study_path.is_file()
        and all(
            (ASSETS / "research" / f).is_file()
            for f in (
                "stats.json",
                "blind-lock.json",
                "patrol-index.json",
                "patrol.json",
                "overview.json",
                "P01.mp4",
                "P02.mp4",
                "P03.mp4",
                "P04.mp4",
            )
        )
    )
    return JSONResponse(
        {"ready": ok, "videos": len(library), "views": len(pack().files)},
        status_code=200 if ok else 503,
    )


@app.get("/api/library")
def catalog():
    return {"clips": library, "model": model().info}


@app.get("/api/demo/{key}")
def demo(key: str):
    if key not in LABELS:
        raise HTTPException(404)
    return FileResponse(BUILD / key / "trace.json")


@app.get("/media/{key}.mp4")
def movie(key: str):
    if key not in videos:
        raise HTTPException(404)
    return FileResponse(source(key, key not in LABELS), media_type="video/mp4")


@app.get("/poster/{key}.jpg")
def poster(key: str):
    if key not in LABELS:
        raise HTTPException(404)
    return FileResponse(BUILD / key / "poster.jpg")


@lru_cache(maxsize=18)
def decoded(key, index, kind):
    rgb, crop = capture(source(key, key not in LABELS), index)
    b = io.BytesIO()
    (crop if kind == "crop" else rgb).save(b, format="PNG", compress_level=2)
    return b.getvalue()


@app.get("/frames/{key}/{index}/{kind}.png")
def still(key: str, index: int, kind: Literal["full", "crop"]):
    if key not in videos or not 0 <= index < videos[key]["frames"]:
        raise HTTPException(404)
    if key in LABELS and kind == "crop" and (BUILD / key / f"{index}.png").is_file():
        return FileResponse(BUILD / key / f"{index}.png")
    return Response(decoded(key, index, kind), media_type="image/png")


@app.get("/api/study")
def review():
    return dict(
        protocol_sha256=protocol_id,
        clips=[
            {
                k: c[k]
                for k in [
                    "id",
                    "duration_s",
                    "frames",
                    "fps",
                    "width",
                    "height",
                    "crop_fraction",
                ]
            }
            for c in study["clips"]
        ],
    )


@app.get("/api/study/marks")
def study_marks():
    return Response(sealed_marks, media_type="application/json")


@app.get("/api/study/results")
def study_results():
    return FileResponse(study_path, media_type="application/json")


@app.post("/api/study/score")
def score(sub: Submission):
    if sub.annotation_source != HUMAN:
        raise HTTPException(422, "Use the sealed study workflow for AI annotations")
    try:
        return evaluate(sub)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@app.get("/api/baseline")
def saved(heading: int = 180, variant: Literal["v1", "v2"] = "v1"):
    if (heading, variant) not in ARCHIVES:
        raise HTTPException(404)
    return archive(heading, variant)


class RequestComparison(BaseModel):
    model_config = ConfigDict(extra="forbid")
    heading: Literal[0, 90, 180, 270]
    variant: Literal["v1", "v2"]
    x: int = Field(ge=0, le=2)
    y: int = Field(ge=0, le=2)


@app.post("/api/compare")
def run(options: RequestComparison):
    return compare(**options.model_dump())


@app.get("/api/frame/maple-crossing/{key}")
def frame(key: str, sha256: str | None = None):
    p = pack().files.get(key)
    if not p:
        raise HTTPException(404)
    if sha256 and sha256_file(p) != sha256:
        raise HTTPException(409)
    return FileResponse(p)


@app.get("/maple/{key}.png")
def crop(key: str):
    if key not in pack().files:
        raise HTTPException(404)
    return FileResponse(BUILD / "maple" / f"{key}.png")


@app.get("/map.jpg")
def map_image():
    return FileResponse(ASSETS / "pack" / "map.jpg")


@app.get("/api/checks")
def checks():
    return FileResponse(BUILD / "verification" / "baseline.json")


@app.get("/api/protocol")
def attribution():
    return study
