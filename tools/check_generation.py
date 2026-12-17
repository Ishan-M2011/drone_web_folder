"""Replay every stored Study 03 CPU observation, keeping scored data outside the inference API."""

import csv
import gzip
import json
import itertools
from time import perf_counter
from statistics import median
from flight_lab.generations import G, ROOT, NAMES, Pipeline
from flight_lab.recordings import Flight, catalog
from flight_lab.aerial_camera import Camera
from flight_lab.aerial_assets import map_image, scenes
from tools.route_review import pixels


def original_route(trial):
    with gzip.open(ROOT / "exports/local/route-pilot" / (trial + ".json.gz")) as f:
        rows = json.load(f)
    first = rows[0]["geo"]
    site = next(x for x in scenes() if x["id"] == first["scene_id"])
    cam = Camera(site, first["calibration"], first["seed"])
    image = map_image(site["id"])
    for i, r in enumerate(rows):
        yield pixels(cam, image, r)["camera"], r["measurement"]["time_s"], i


def audit():
    directory = G / "historical"
    with (
        (directory / "region-scores.csv").open() as p,
        (directory / "region-cpu.csv").open() as q,
    ):
        refs = list(zip(csv.DictReader(p), csv.DictReader(q), strict=True))
    durations = {v["id"]: v["duration_s"] for v in catalog()}
    started = perf_counter()
    times = []
    errs = []
    alerts = review = expired = 0
    for name, subset in itertools.groupby(refs, lambda x: x[0]["record"]):
        sub = list(subset)
        route = sub[0][0]["source"] == "route"
        inputs = original_route(name) if route else Flight(name, 1)
        engine = Pipeline("g3", route=route)
        end = 90 if route else durations[name]
        try:
            for (im, t, i), (ref, states) in zip(inputs, sub, strict=True):
                r = engine.inspect(im, t, limit=end, visuals=False)["measurement"]
                assert (
                    int(ref["index"]) == i and abs(t - float(ref["timestamp"])) < 1e-6
                ), (name, t, i)
                assert r["source_sha256"] == ref["sha256"], (name, t, i)
                for k, label in NAMES.items():
                    errs.append(abs(r["scores"][label] - float(ref["p_" + k])))
                    errs.append(abs(r["support"][label] - float(ref["s_" + k])))
                    assert (label in r["positive"]) == bool(int(ref["d_" + k])), (
                        name,
                        t,
                        k,
                    )
                expected = [NAMES[k] for k in states["notifications"].split()]
                assert [a["label"] for a in r["alerts"]] == expected, (
                    name,
                    t,
                    expected,
                    r["alerts"],
                )
                assert r["review_flags"] == [NAMES[k] for k in states["review"].split()]
                for a in r["alerts"]:
                    assert a["delivered_s"] == (
                        t + 0.25 if t + 0.25 <= end + 1e-8 else None
                    )
                    expired += a["delivered_s"] is None
                alerts += len(expected)
                review += len(r["review_flags"])
                times.append(r["processing_ms"])
        finally:
            engine.close()
        if not route or len(times) % 10 == 0:
            print(name, len(times), max(errs), flush=True)
    wall = perf_counter() - started
    assert len(times) == 2133 and max(errs) < 1e-6 and alerts == 31 and review == 183
    print(
        json.dumps(
            dict(
                observations=len(times),
                wall_s=wall,
                wall_fps=len(times) / wall,
                median_ms=median(times),
                p95_ms=sorted(times)[int(0.95 * len(times))],
                errors_over_1e_8=sum(v > 1e-8 for v in errs),
                max_absolute_error=max(errs),
                confirmed=alerts,
                expired=expired,
                review=review,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    audit()
