"""AIDER sensitivity study on 25 previously reviewed photos and five fixed demos only."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from fractions import Fraction
import json
from math import ceil
from pathlib import Path
from time import perf_counter

import av
from PIL import Image, ImageEnhance, ImageOps

from flight_lab.core import ASSETS, BUILD, LABELS, ROOT, TIME_RULE, digest, model, read
from flight_lab.engine import advance_streak
from flight_lab.model import sha256_file

PANEL = "9c17e6f0a97288972c0a2b7754856a647a47445079b02bcb10a3d51703e3225a"
LIBRARY = "e8f9577119b0ec7f80ec2626c4ecafcbf6fcc9daabdb257ee652e668efdede90"
METHODS = ("center", "resize", "letterbox", "tile_mean", "tile_max_event", "dim", "bright")
SHAPE = (224, 224)
BILINEAR = Image.Resampling.BILINEAR


def pin(file, expected):
    if sha256_file(file) != expected:
        raise ValueError(f"Unexpected input: {file.name}")
    return file


def tiles(width, height):
    """Use a fixed image-based grid with at least 25% overlap. No label-dependent crops."""
    side = round(2 * min(width, height) / 3)

    def starts(edge):
        steps = ceil((edge - side) / (side * 0.75))
        return [round(i * (edge - side) / steps) for i in range(steps + 1)]

    for y in starts(height):
        for x in starts(width):
            yield x, y, x + side, y + side


def score(rgb):
    start = perf_counter()
    frames = []

    def predict(image):
        result = model().predict(image)
        frames.append(
            dict(
                input_sha256=digest(result["input"].tobytes()), inference_ms=result["inference_ms"]
            )
        )
        return result["scores"]

    baseline = predict(rgb)
    stretch = predict(rgb.resize(SHAPE, BILINEAR))
    padded = predict(ImageOps.pad(rgb, SHAPE, method=BILINEAR, color=(114, 114, 114)))
    dark = predict(ImageEnhance.Brightness(rgb).enhance(0.75))
    bright = predict(ImageEnhance.Brightness(rgb).enhance(1.25))
    grid = list(tiles(*rgb.size))
    outputs = [predict(rgb.crop(box)) for box in grid]
    mean = {k: sum(r[k] for r in outputs) / len(grid) for k in LABELS}
    # Keep the full vector from one tile, avoiding invalid sums and per-category oracle selection.
    pick = max(range(len(grid)), key=lambda i: max(outputs[i][k] for k in LABELS if k != "normal"))
    scores = dict(
        center=baseline,
        resize=stretch,
        letterbox=padded,
        tile_mean=mean,
        tile_max_event=outputs[pick],
        dim=dark,
        bright=bright,
    )
    return dict(
        size=rgb.size,
        rgb_sha256=digest(rgb.tobytes()),
        scores=scores,
        selected_tile=pick,
        inputs=frames,
        tile_xyxy=grid,
        tile_scores=outputs,
        wall_ms=(perf_counter() - start) * 1000,
    )


def photos(folder):
    specs = read(pin(folder / "external-locked.json", PANEL))
    selected = [r for r in specs if r.get("accept")]
    if len(selected) != 25 or len({r["sha256"] for r in selected}) != 25:
        raise ValueError("Unexpected external panel.")
    items = []
    for spec in selected:
        path = pin(folder / "external" / spec["image"], spec["sha256"])
        with Image.open(path) as photo:
            item = score(photo.convert("RGB"))
        items.append(
            dict(
                id=spec["id"],
                expected=spec["expected"],
                event=spec["event"],
                panel=spec["panel"],
                source_sha256=spec["sha256"],
                **item,
            )
        )
    summary = {}
    for method in METHODS:
        hits = Counter()
        total = Counter()
        alarms = Counter()
        for item in items:
            label = item["expected"]
            values = item["scores"][method]
            winner = max(values, key=values.get)
            total[label] += 1
            hits[label] += int(winner == label)
            if winner != "normal" and values[winner] >= 0.75:
                alarms[
                    "correct"
                    if winner == label
                    else "ordinary"
                    if label == "normal"
                    else "wrong_event"
                ] += 1
        summary[method] = dict(
            hits={k: [hits[k], total[k]] for k in LABELS},
            correct=sum(hits.values()),
            count=len(items),
            macro_recall=sum(hits[k] / total[k] for k in LABELS) / len(LABELS),
            high_confidence_hazards=dict(alarms),
        )
    return dict(summary=summary, images=items)


def video(spec):
    path = pin(ASSETS / "video" / (spec["id"] + ".mp4"), spec["sha256"])
    items = []
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        stream.codec_context.thread_count = 1
        for i, frame in enumerate(container.decode(stream)):
            t = frame.pts * frame.time_base
            if t != Fraction(i, 24):
                raise ValueError("Unexpected playback clock.")
            if t.denominator == 1:
                items.append(
                    dict(
                        frame=i,
                        pts=frame.pts,
                        time_base=str(frame.time_base),
                        capture_s=float(t),
                        **score(frame.to_image().convert("RGB")),
                    )
                )
    if i + 1 != spec["frames"] or len(items) != ceil(spec["duration_s"]):
        raise ValueError("Incomplete demo.")
    summary = {}
    for method in METHODS:
        streak = longest = above = 0
        previous = None
        alerts = []
        winners = Counter()
        peak = 0
        for item in items:
            values = item["scores"][method]
            winner = max(values, key=values.get)
            winners[winner] += 1
            peak = max(peak, values[spec["id"]])
            above += int(winner == spec["id"] and values[winner] >= 0.75)
            available = item["capture_s"] + 0.25
            if available > spec["duration_s"]:
                continue
            previous, streak, confirmed = advance_streak(previous, streak, values, 0.75, 2)
            if previous == spec["id"]:
                longest = max(longest, streak)
            if confirmed:
                alerts.append(dict(label=previous, simulated_s=available, score=values[previous]))
        summary[method] = dict(
            winners=dict(winners),
            peak_nominal=peak,
            nominal_top1_at_threshold=above,
            longest_nominal_streak=longest,
            alerts=alerts,
        )
    old = BUILD / spec["id"] / "trace.json"
    comparison = None
    if old.is_file():
        reference = read(old)
        if reference["clip"]["sha256"] != spec["sha256"]:
            raise ValueError("Different reference demo.")
        errors = []
        for entry, prior in zip(items, reference["samples"], strict=True):
            if (
                entry["frame"] != prior["frame"]
                or entry["inputs"][0]["input_sha256"] != prior["crop_rgb_sha256"]
            ):
                raise ValueError("Reference image or clock drift.")
            errors.append(
                max(abs(entry["scores"]["center"][k] - prior["scores"][k]) for k in LABELS)
            )
        comparison = dict(exact=errors.count(0), count=len(items), maximum_error=max(errors))
    return dict(
        title=spec["title"],
        sha256=spec["sha256"],
        summary=summary,
        baseline_check=comparison,
        samples=items,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    if args.output.exists():
        raise FileExistsError("Keep the existing receipt. Choose a new file.")
    start = datetime.now(timezone.utc)
    if TIME_RULE != dict(sample_s=1, delay_s=0.25, confidence=0.75, confirmations=2):
        raise ValueError("Timing or threshold changed.")
    specs = read(pin(ROOT / "protocols/library.json", LIBRARY))
    photos_result = photos(args.folder)
    movies = {spec["id"]: video(spec) for spec in specs}
    result = dict(
        start_utc=start.isoformat(),
        end_utc=datetime.now(timezone.utc).isoformat(),
        timing=TIME_RULE,
        panel=PANEL,
        library=LIBRARY,
        model=model().info,
        av=av.__version__,
        input_order=["center", "resize", "letterbox", "dim", "bright", "tiles..."],
        photos=photos_result,
        demos=movies,
    )
    with args.output.open("x") as f:
        json.dump(result, f, allow_nan=False, indent=2)
    print(
        json.dumps(
            dict(
                photos=photos_result["summary"], demos={k: v["summary"] for k, v in movies.items()}
            )
        )
    )


if __name__ == "__main__":
    main()
