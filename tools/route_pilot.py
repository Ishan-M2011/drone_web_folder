"""Small real-image route pilot. Run smoke, collect, then score in separate processes."""

import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import itertools
import json
import math
import statistics as st

import numpy as np
from PIL import Image

from flight_lab.aerial import DEFAULTS, Search, map_image, scenes
from flight_lab.core import BUILD, LABELS, ONNX, ROOT, model, read, save
from flight_lab.model import sha256_file
from flight_lab.observations import Confirmation, Observer, center_box

LOCAL = ROOT / "exports" / "local"
REVIEW = LOCAL / "blind-maps" / "marks.json"
REVIEW_HASH = "c32cd2278990ce174cebefb0d758e13190eac69546483b9e7f0862d0d1398e76"
KEY = LOCAL / "map-key.json"
KEY_HASH = "ca20cb3d250fae2d231ff113045e6f31d3d9a93e603ace95e5952f4c4aba3ee3"
# First three distinct start corners from consecutive seeds beginning at 42.
SEEDS = (42, 45, 46)
STRATEGIES = ("grid", "bayes", "mcts")
FIRST = "houston-harvey"
PROTOCOL = dict(
    mode="center",
    threshold=0.75,
    confirmations=2,
    calibration=DEFAULTS,
    marks_sha256=REVIEW_HASH,
    key_sha256=KEY_HASH,
    opportunity="Landmark center in the captured or evaluated ground footprint.",
    match="Delivered alert with matching category and landmark center in confirming input.",
    unit="One route per scene, seed and method. Landmark outcomes grouped by route and class.",
)


def now():
    return datetime.now(timezone.utc).isoformat()


def cases():
    ids = sorted(s["id"] for s in scenes() if s["id"] != FIRST)
    return [(site, seed) for site in [FIRST, *ids] for seed in SEEDS]


def run(site, seed, strategy):
    search = Search(site, strategy, seed, DEFAULTS)
    watch = Observer(PROTOCOL["mode"], PROTOCOL["threshold"], PROTOCOL["confirmations"])
    rows = []
    while not search.done:
        t = search.elapsed_s
        image = search.observe()
        row = watch.inspect(
            image, t, delay=DEFAULTS["delay_s"], limit=DEFAULTS["budget_s"]
        )[0]
        geo = search.advance(
            row["scores"],
            row["raw"][row["selected"]]["box"],
            input_boxes=[v["box"] for v in row["raw"]],
        )
        if (
            row["sha256"] != ONNX
            or len(row["raw"]) != 1
            or geo["delivered_s"] > DEFAULTS["budget_s"] + 1e-8
        ):
            raise ValueError("Model or budget mismatch.")
        rows.append(dict(measurement=row, geo=geo))
    return rows


def trial_name(site, seed, strategy):
    return f"{site}-{seed}-{strategy}.json.gz"


def verify_group(group):
    starts = set()
    for rows in group:
        starts.add(
            (tuple(rows[0]["geo"]["position"]), rows[0]["measurement"]["source_sha256"])
        )
        for a, b in zip(rows, rows[1:]):
            if a["geo"]["next_observation"]["position"] != b["geo"]["position"]:
                raise ValueError("Route and camera pose disagree.")
            if a["measurement"]["source_sha256"] == b["measurement"]["source_sha256"]:
                raise ValueError("Repeated source pixels across a moving route.")
        last = rows[-1]["geo"]
        if not last["done"] or not 0 < last["ai_coverage"] <= last["coverage"] <= 1:
            raise ValueError("No usable classifier footprint.")
    if len(starts) != 1:
        raise ValueError("Unpaired origin.")


def fingerprint():
    files = [
        "aerial.py",
        "aerial_camera.py",
        "aerial_assets.py",
        "aerial_policy.py",
        "planners.py",
        "navigation.py",
        "model.py",
        "observations.py",
    ]
    paths = [ROOT / "flight_lab" / f for f in files] + [ROOT / "protocols/aerial.json"]
    return {str(p.relative_to(ROOT)): sha256_file(p) for p in paths}


def collect(path, smoke):
    # Neither phase reads geographic annotations or the scene-to-review key.
    if smoke:
        path.mkdir(parents=True, exist_ok=False)
        meta = dict(
            started=now(),
            sources=fingerprint(),
            model=model().info,
            protocol=PROTOCOL,
            hashes={},
        )
        todo = cases()[:1]
    else:
        meta = read(path / "smoke.json")
        if meta["sources"] != fingerprint() or meta["protocol"] != PROTOCOL:
            raise ValueError("Code or protocol changed after smoke run.")
        if (path / "collected.json").exists():
            raise FileExistsError("Results already sealed. Choose a fresh folder.")
        todo = cases()[1:]
    for site, seed in todo:
        group = []
        for strategy in STRATEGIES:
            name = trial_name(site, seed, strategy)
            rows = run(site, seed, strategy)
            group.append(rows)
            with gzip.open(
                path / name, "xt", compresslevel=3, encoding="utf-8"
            ) as stream:
                json.dump(rows, stream, separators=(",", ":"), allow_nan=False)
            meta["hashes"][name] = sha256_file(path / name)
        verify_group(group)
        print(
            site,
            seed,
            [(len(rows), round(rows[-1]["geo"]["ai_coverage"], 3)) for rows in group],
            flush=True,
        )
    meta["finished"] = now()
    save(path / ("smoke.json" if smoke else "collected.json"), meta)


# The existing run is a frozen receipt. Repeats use new folder names and their own seals.
ORIGINAL_SHA = "ad63bef501b5ec53482d271431616a738f36e1616e6193378b198e4f2095856f"


ANNOTATIONS = ROOT / "protocols" / "route-annotations.json"
ANNOTATIONS_HASH = "3d256d0fb422ea7c8ec109afb97f00285494bbc5dd019c7709e157fce7d375ea"


def archive():
    if sha256_file(ANNOTATIONS) != ANNOTATIONS_HASH:
        raise ValueError("Bundled route annotations changed.")
    return read(ANNOTATIONS)


def record_hash(obj):
    return hashlib.sha256(
        (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()
    ).hexdigest()


def locked_review(archived=False):
    """The only join between anonymous review data and scenes, after collection."""
    if archived:
        data = archive()
        marks, mapping = data["maps"], data["map_key"]
        if record_hash(marks) != REVIEW_HASH or record_hash(mapping) != KEY_HASH:
            raise ValueError("Archived map review lock mismatch.")
    else:
        if sha256_file(REVIEW) != REVIEW_HASH or sha256_file(KEY) != KEY_HASH:
            raise ValueError("Review lock mismatch.")
        marks = read(REVIEW)
        mapping = read(KEY)
    if marks["annotation_source"] != "blinded AI visual review" or set(mapping) != set(
        marks["images"]
    ):
        raise ValueError("Incomplete blinded review.")
    reviews = {}
    for code, case in mapping.items():
        key = case["id"]
        ref = marks["images"][code]
        if ref["status"] not in ("visible", "none", "uncertain") or (
            (ref["status"] == "visible") != bool(ref["regions"])
        ):
            raise ValueError("Invalid visibility record.")
        if archived:
            expected = data["map_rgb_sha256"][code]
        else:
            file = REVIEW.parent / (code + ".png")
            if sha256_file(file) != case["sha256"]:
                raise ValueError("Anonymous input changed.")
            with Image.open(file) as image:
                expected = hashlib.sha256(image.convert("RGB").tobytes()).hexdigest()
        if hashlib.sha256(map_image(key).tobytes()).hexdigest() != expected:
            raise ValueError("Review pixels and map do not match.")
        reviews[key] = ref
    if set(reviews) != {s["id"] for s in scenes()}:
        raise ValueError("Missing reviewed scene.")
    return reviews


def verify_rows(rows, site, seed, method, span):
    """Audit saved observation, camera and flight logs without calling the model."""
    confirm = Confirmation(PROTOCOL["threshold"], PROTOCOL["confirmations"])
    for step, row in enumerate(rows, 1):
        m, g = row["measurement"], row["geo"]
        t = m["time_s"]
        arrival = t + DEFAULTS["delay_s"]
        (raw,) = m["raw"]
        status, alerts = confirm.update(
            m["raw"], t, DEFAULTS["delay_s"], DEFAULTS["budget_s"]
        )
        if (
            status != m["status"]
            or alerts != m["alerts"]
            or raw["box"] != center_box(*m["size"])
        ):
            raise ValueError(
                "Confirmation state or evaluated input disagrees with log."
            )
        if (
            (g["scene_id"], g["seed"], g["strategy"], g["step"])
            != (site, seed, method, step)
            or g["calibration"] != DEFAULTS
            or g["elapsed_s"] != t
            or g["delivered_s"] != arrival
            or arrival > DEFAULTS["budget_s"] + 1e-8
            or m["mode"] != "center"
            or m["sha256"] != ONNX
            or m["scores"] != raw["scores"]
            or set(m["scores"]) != set(LABELS)
            or any(not (0 <= p <= 1) for p in m["scores"].values())
            or not math.isclose(sum(m["scores"].values()), 1, abs_tol=1e-4)
            or m["winner"] != max(m["scores"], key=m["scores"].get)
            or g["position"] != g["path"][-1]
            or g["done"] != (step == len(rows))
            or not 0 < g["ai_coverage"] <= g["coverage"] <= 1
        ):
            raise ValueError("Unverified trial or invalid observation.")
        if step == 1:
            if t != 0 or g["distance_m"] != 0:
                raise ValueError("Invalid origin.")
        else:
            prev = rows[step - 2]["geo"]
            if (
                prev["next_observation"]["elapsed_s"] != t
                or t <= prev["elapsed_s"]
                or g["distance_m"] <= prev["distance_m"]
                or g["path"] != prev["path"] + prev["planned_path"][1:]
                or g["coverage"] < prev["coverage"]
                or g["ai_coverage"] < prev["ai_coverage"]
            ):
                raise ValueError("Trajectory, coverage or clock mismatch.")
        for alert in m["alerts"]:
            if (
                alert["label"] != m["winner"]
                or alert["confirmed_s"] != t
                or alert["confidence"] < PROTOCOL["threshold"]
                or alert["delivered_s"] != arrival
            ):
                raise ValueError("Unverified delivery.")
    last = rows[-1]["geo"]
    distance = sum(math.dist(a, b) for a, b in itertools.pairwise(last["path"])) * span
    if not math.isclose(distance, last["distance_m"], abs_tol=1e-6):
        raise ValueError("Path length and measured distance differ.")


def seal(path):
    collected = path / "collected.json"
    if path.name == "route-pilot" and sha256_file(collected) != ORIGINAL_SHA:
        raise ValueError("Collected receipt changed.")
    meta = read(collected)
    smoke = read(path / "smoke.json")
    expected = {
        trial_name(site, seed, method)
        for site, seed in cases()
        for method in STRATEGIES
    }
    if (
        set(meta["hashes"]) != expected
        or {p.name for p in path.glob("*.json.gz")} != expected
        or meta["protocol"] != PROTOCOL
        or meta["model"]["sha256"] != ONNX
        or smoke["sources"] != meta["sources"]
        or smoke["protocol"] != PROTOCOL
        or smoke["finished"] > meta["finished"]
        or smoke["started"] != meta["started"]
        or any(
            smoke["hashes"][trial_name(FIRST, SEEDS[0], method)]
            != meta["hashes"][trial_name(FIRST, SEEDS[0], method)]
            for method in STRATEGIES
        )
    ):
        raise ValueError("Missing, altered or unpaired trials.")
    for name, h in meta["hashes"].items():
        if sha256_file(path / name) != h:
            raise ValueError("Trial changed: " + name)
    return meta


def visible(poly, rect, partial=False):
    """Nadir pilot only. The sealed camera and AI footprints are axis-aligned."""
    (left, top), (right, north), (east, bottom), (west, south) = poly
    if (left, top, right, bottom) != (west, north, east, south):
        raise ValueError("Oblique footprints require polygon clipping.")
    x0, y0, x1, y1 = rect
    if partial:
        return max(x0, left) < min(x1, right) and max(y0, top) < min(y1, bottom)
    return left <= (x0 + x1) / 2 <= right and top <= (y0 + y1) / 2 <= bottom


def opportunity(rows, regions, label):
    boxes = [r["box"] for r in regions if r["category"] == label]
    result = dict(
        category=label,
        first_camera_s=None,
        first_input_s=None,
        first_camera_overlap_s=None,
        first_input_overlap_s=None,
        prediction_s=None,
        confirmed_s=None,
        delivery_s=None,
        delay_s=None,
        camera_samples=0,
        input_samples=0,
        consecutive_inputs=False,
    )
    prev = False
    for row in rows:
        m, g = row["measurement"], row["geo"]
        t = m["time_s"]
        hits = {}
        for kind, key in (("camera", "footprint"), ("input", "ai_footprint")):
            poly = g[key]
            if any(visible(poly, b, partial=True) for b in boxes):
                k = "first_" + kind + "_overlap_s"
                if result[k] is None:
                    result[k] = t
            hits[kind] = any(visible(poly, b) for b in boxes)
            if not hits[kind]:
                continue
            k = "first_" + kind + "_s"
            if result[k] is None:
                result[k] = t
            result[kind + "_samples"] += 1
        if hits["input"] and not hits["camera"]:
            raise ValueError("Model input extends outside captured view.")
        if hits["input"]:
            if prev:
                result["consecutive_inputs"] = True
            if m["winner"] == label and result["prediction_s"] is None:
                result["prediction_s"] = t
            if result["delivery_s"] is None:
                for alert in m["alerts"]:
                    if alert["label"] == label and alert["delivered_s"] is not None:
                        result["confirmed_s"] = t
                        result["delivery_s"] = alert["delivered_s"]
                        result["delay_s"] = (
                            alert["delivered_s"] - result["first_camera_s"]
                        )
                        break
        prev = hits["input"]
    result["missed"] = result["delivery_s"] is None
    return result


def assess_route(rows, reference):
    end = rows[-1]["geo"]
    regions = reference["regions"]
    outcomes = [
        opportunity(rows, regions, label)
        for label in sorted({x["category"] for x in regions})
    ]
    notifications = []
    for r in rows:
        for a in r["measurement"]["alerts"]:
            matched = any(
                e["category"] == a["label"] and e["delivery_s"] == a["delivered_s"]
                for e in outcomes
            )
            notifications.append(
                dict(
                    label=a["label"],
                    confirmed_s=a["confirmed_s"],
                    delivery_s=a["delivered_s"],
                    matched=matched,
                )
            )
    return dict(
        scene=end["scene_id"],
        seed=end["seed"],
        strategy=end["strategy"],
        review_status=reference["status"],
        events=outcomes,
        alerts=notifications,
        observations=len(rows),
        distance_m=end["distance_m"],
        elapsed_s=end["delivered_s"],
        last_capture_s=end["elapsed_s"],
        coverage=end["coverage"],
        ai_coverage=end["ai_coverage"],
        gain_bits=end["information_gain_bits"],
        revisits=end["revisits"],
        repeated_edges=end["repeated_edges"],
        path=end["path"],
        capture_s=[r["geo"]["elapsed_s"] for r in rows],
        poses=[r["geo"]["position"] for r in rows],
        median_inference_ms=st.median(r["measurement"]["inference_ms"] for r in rows),
    )


def aggregate(runs, latencies):
    events = [e for r in runs for e in r["events"]]
    alerts = [a for r in runs for a in r["alerts"]]
    controls = [r for r in runs if r["review_status"] == "none"]
    control_s = sum(r["elapsed_s"] for r in controls)
    control_alerts = sum(len(r["alerts"]) for r in controls)
    matched = sum(a["matched"] for a in alerts)
    return dict(
        runs=len(runs),
        observations=sum(r["observations"] for r in runs),
        **{
            "mean_" + metric: st.mean(r[metric] for r in runs)
            for metric in (
                "coverage",
                "ai_coverage",
                "distance_m",
                "elapsed_s",
                "revisits",
                "repeated_edges",
                "gain_bits",
            )
        },
        median_inference_ms=st.median(latencies),
        p95_inference_ms=float(np.percentile(latencies, 95)),
        eligible=len(events),
        camera_opportunities=sum(e["first_camera_s"] is not None for e in events),
        input_opportunities=sum(e["first_input_s"] is not None for e in events),
        camera_overlap=sum(e["first_camera_overlap_s"] is not None for e in events),
        input_overlap=sum(e["first_input_overlap_s"] is not None for e in events),
        consecutive_inputs=sum(e["consecutive_inputs"] for e in events),
        matched_alerts=matched,
        unmatched_alerts=len(alerts) - matched,
        missed=sum(e["missed"] for e in events),
        within_30s=sum(e["delay_s"] is not None and e["delay_s"] <= 30 for e in events),
        search_success=matched / len(events) if events else None,
        controls=len(controls),
        control_seconds=control_s,
        control_alerts=control_alerts,
        control_alerts_per_minute=60 * control_alerts / control_s
        if control_s
        else None,
    )


def area(scene):
    if scene.startswith("fort-myers-"):
        return "Fort Myers"
    if scene.startswith("houston-"):
        return "Houston"
    return "Dallas area"


def paired(runs, strategy, reference, metric):
    """Average starts within scene and scenes within acquisition area before resampling."""
    x = {(r["scene"], r["seed"], r["strategy"]): r[metric] for r in runs}
    diffs = {}
    for site in sorted({r["scene"] for r in runs}):
        diff = st.mean(
            x[site, seed, strategy] - x[site, seed, reference] for seed in SEEDS
        )
        diffs.setdefault(area(site), []).append(diff)
    grouped = {a: st.mean(v) for a, v in diffs.items()}
    vals = np.asarray(list(grouped.values()))
    observed = float(np.mean(vals))
    p = st.mean(
        int(abs(vals @ signs) / len(vals) >= abs(observed) - 1e-12)
        for signs in itertools.product((-1, 1), repeat=len(vals))
    )
    # For three groups all possible ordered cluster draws fit in 27 rows.
    boot = [st.mean(z) for z in itertools.product(vals, repeat=len(vals))]
    return dict(
        strategy=strategy,
        reference=reference,
        metric=metric,
        groups=len(vals),
        delta=observed,
        by_area=grouped,
        exact_two_sided_p=p,
        ci95=np.quantile(boot, [0.025, 0.975]).tolist(),
    )


def score(path):
    meta = seal(path)
    reviews = locked_review(archived=path.name != "route-pilot")
    spans = {s["id"]: s["width_m"] for s in scenes()}
    runs = []
    latencies = {method: [] for method in STRATEGIES}
    for site, seed in cases():
        group = []
        for method in STRATEGIES:
            with gzip.open(path / trial_name(site, seed, method), "rt") as stream:
                rows = json.load(stream)
            verify_rows(rows, site, seed, method, spans[site])
            group.append(rows)
            runs.append(assess_route(rows, reviews[site]))
            latencies[method].extend(r["measurement"]["inference_ms"] for r in rows)
        verify_group(group)
    methods = {
        m: aggregate([r for r in runs if r["strategy"] == m], latencies[m])
        for m in STRATEGIES
    }
    paired_results = [
        paired(runs, a, b, key)
        for a, b in (("bayes", "grid"), ("mcts", "grid"), ("mcts", "bayes"))
        for key in ("coverage", "ai_coverage", "distance_m", "elapsed_s")
    ]
    return dict(
        annotation_source="blinded AI visual review",
        model_sha256=ONNX,
        protocol=PROTOCOL,
        collected_sha256=sha256_file(path / "collected.json"),
        started=meta["started"],
        finished=meta["finished"],
        seeds=list(SEEDS),
        scenes=list(spans),
        observations=sum(r["observations"] for r in runs),
        strategies=methods,
        paired=paired_results,
        runs=runs,
        limitations="Sparse review landmarks, one positive location. A missed landmark is not necessarily a missed incident. No operational inference.",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["smoke", "collect", "score"])
    p.add_argument(
        "--name",
        default="route-pilot",
        help="New directory name inside exports/local for repeat collection.",
    )
    options = p.parse_args()
    if not options.name.replace("-", "").isalnum():
        p.error("Use a simple folder name.")
    if options.name == "route-pilot" and options.stage != "score":
        p.error("The original run is sealed. Choose a new --name for repeat trials.")
    path = LOCAL / options.name
    if options.stage == "score":
        summary = score(path)
        dest = (
            BUILD / "route-pilot.json"
            if options.name == "route-pilot"
            else path / "summary.json"
        )
        if dest.exists():
            previous = read(dest)
            previous.pop("pixel_review", None)
            if previous != summary:
                raise FileExistsError(
                    "Earlier analysis differs. Keep it and use a fresh folder."
                )
        else:
            save(dest, summary)
        print(dest)
        print(json.dumps(summary["strategies"], indent=2))
    else:
        collect(path, options.stage == "smoke")


if __name__ == "__main__":
    main()
