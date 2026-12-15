"""Rebuild blind contact sheets from sealed observations without running a model or planner."""

import argparse
from collections import defaultdict, Counter
import gzip
import hashlib
import statistics
import json
import secrets
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from flight_lab.aerial_camera import Camera
from flight_lab.model import _rgb_input, sha256_file
from flight_lab.observations import checksum
from tools import route_pilot as pilot

PILOT = pilot.LOCAL / "route-pilot"
REVIEW = pilot.LOCAL / "route-review"
KEY = pilot.LOCAL / "route-review-key.json"


def cases():
    return [
        (pilot.trial_name(pilot.FIRST, seed, method), channel)
        for seed in pilot.SEEDS
        for method in pilot.STRATEGIES
        for channel in ("camera", "input")
    ]


def random_codes():
    pairs = cases()
    rng = secrets.SystemRandom()
    rng.shuffle(pairs)
    return {
        str(k): dict(trial=t, channel=c)
        for k, (t, c) in zip(sorted(rng.sample(range(1000, 10000), len(pairs))), pairs)
    }


def pixels(camera, image, row):
    position = row["geo"]["position"]
    cell = tuple(
        round((v * camera.span - x) / camera.step)
        for v, x in zip(position, camera.origin)
    )
    if camera.normalized(cell) != position:
        raise ValueError("Unrecognized camera pose.")
    source = camera.capture(image, cell).convert("RGB")
    crop = _rgb_input(source)[0]
    m = row["measurement"]
    if (
        checksum(source) != m["source_sha256"]
        or checksum(crop) != m["raw"][0]["input_sha256"]
    ):
        raise ValueError("Pixels differ from the original model evaluation.")
    return {"camera": source, "input": crop}


def sheets(path, times, size):
    w, h = size
    for offset in range(0, len(times), 9):
        panel = Image.new("RGB", (3 * w, 3 * (h + 26)), (22, 24, 30))
        draw = ImageDraw.Draw(panel)
        for i, t in enumerate(times[offset : offset + 9]):
            num = offset + i + 1
            x, y = i % 3 * w, i // 3 * (h + 26)
            with Image.open(path / f"{num:02}.png") as src:
                panel.paste(src.resize(size, Image.Resampling.LANCZOS), (x, y + 26))
            draw.text(
                (x + 6, y + 3),
                f"{num:02}    {t:.3f} s",
                fill="white",
                font=ImageFont.load_default(size=17),
            )
        panel.save(path / f"sheet-{1 + offset // 9}.jpg", quality=95, subsampling=0)


def produce(output, key_path, existing=None):
    pilot.seal(PILOT)
    codes = pilot.read(existing)["sequences"] if existing else random_codes()
    if sorted((a["trial"], a["channel"]) for a in codes.values()) != sorted(
        cases()
    ) or any(len(k) != 4 or not k.isdigit() for k in codes):
        raise ValueError("Invalid review key.")
    if key_path.exists():
        raise FileExistsError(key_path)
    output.mkdir(mode=0o700, exist_ok=False)
    for code in codes:
        (output / code).mkdir(mode=0o700)
    idx = {code: [] for code in codes}
    site = next(s for s in pilot.scenes() if s["id"] == pilot.FIRST)
    image = pilot.map_image(pilot.FIRST)
    for name in sorted({v["trial"] for v in codes.values()}):
        with gzip.open(PILOT / name, "rt") as stream:
            rows = json.load(stream)
        first = rows[0]["geo"]
        camera = Camera(site, first["calibration"], first["seed"])
        keys = {v["channel"]: k for k, v in codes.items() if v["trial"] == name}
        for n, row in enumerate(rows, 1):
            for channel, im in pixels(camera, image, row).items():
                code = keys[channel]
                idx[code].append(row["measurement"]["time_s"])
                dest = output / code / f"{n:02}.png"
                im.info.clear()
                im.save(dest, "PNG")
                with Image.open(dest) as check:
                    if checksum(check) != checksum(im):
                        raise ValueError("Saved pixels differ.")
    for code, record in codes.items():
        sheets(
            output / code,
            idx[code],
            (480, 270) if record["channel"] == "camera" else (224, 224),
        )
    pilot.save(output / "index.json", idx)
    members = {
        str(p.relative_to(output)): sha256_file(p)
        for p in sorted(output.rglob("*"))
        if p.is_file()
    }
    receipt = dict(collected_sha256=pilot.ORIGINAL_SHA, sequences=codes, hashes=members)
    if existing and receipt != pilot.read(existing):
        raise ValueError("Rebuilt files differ from original key.")
    with key_path.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2)
    for f in [key_path, *(output / m for m in members)]:
        f.chmod(0o400)
    print(len(idx), "sequences,", sum(map(len, idx.values())), "verified frames")
    print("Key SHA-256", sha256_file(key_path))


KEY_HASH = "6d9bc895d1e4c79cc6c00c05da16372e07a94ce427073f32b2e8212c0dc0c898"
MARKS = REVIEW / "marks.json"
MARKS_HASH = "65281118f7638d0e504b65e52657357df335cdad9cdc63ef8c74d64c3ffaa073"
RULE_HASH = "91565b33c5e78430c42078ff2649c79c876e28f121fd155bbc8201bc47faea0e"
PRIMARY_HASH = "3fff688b4478fe462a32f9719c3eb32e25e728bbb5c531e05c7524bb1d200a91"
SOURCE = "blinded AI visual review"
FLOOD = "flooded_areas"


def locked_sequences(archived=False):
    if (
        not MARKS_HASH
        or not archived
        and (sha256_file(MARKS) != MARKS_HASH or sha256_file(KEY) != KEY_HASH)
    ):
        raise ValueError("Anonymous sequence lock mismatch.")
    rules = (
        (pilot.ROOT / "research/route-findings.md")
        .read_bytes()
        .split(b"\n## Secondary results", 1)[0]
    )
    if hashlib.sha256(rules).hexdigest() != RULE_HASH:
        raise ValueError("The recorded analysis rules have changed.")
    if archived:
        data = pilot.archive()
        marks = data["sequences"]
        if (
            pilot.record_hash(marks) != MARKS_HASH
            or data["sequence_key_sha256"] != KEY_HASH
        ):
            raise ValueError("Archived sequence lock mismatch.")
        key = {
            "sequences": data["sequence_key"],
            "collected_sha256": pilot.ORIGINAL_SHA,
        }
        times = data["timeline_sha256"]
    else:
        marks = pilot.read(MARKS)
        key = pilot.read(KEY)
        for path, h in key["hashes"].items():
            if sha256_file(REVIEW / path) != h:
                raise ValueError("Anonymous review image or timeline changed.")
        times = pilot.read(REVIEW / "index.json")
    labels = marks["sequences"]
    if (
        key["collected_sha256"] != pilot.ORIGINAL_SHA
        or marks["annotation_source"] != SOURCE
        or set(times) != set(labels)
        or set(labels) != set(key["sequences"])
    ):
        raise ValueError("Review does not cover the sealed trials.")
    grouped = defaultdict(dict)
    for code, info in key["sequences"].items():
        frames = labels[code]["frames"]
        if (not archived and len(frames) != len(times[code])) or not set(frames) <= {
            "visible",
            "uncertain",
            "none",
        }:
            raise ValueError("Incomplete sequence.")
        grouped[info["trial"]][info["channel"]] = (code, times[code], frames)
    return grouped


def analyze(rows, camera, crop):
    """Secondary endpoint. Retain uncertain, unmatched and duplicate notifications."""
    times = [row["measurement"]["time_s"] for row in rows]
    ctimes = [t for t, c in zip(times, camera, strict=True) if c == "visible"]
    itimes = [t for t, i in zip(times, crop, strict=True) if i == "visible"]
    out = dict(
        strategy=rows[0]["geo"]["strategy"],
        seed=rows[0]["geo"]["seed"],
        first_camera_s=ctimes[0] if ctimes else None,
        last_camera_s=ctimes[-1] if ctimes else None,
        first_input_s=itimes[0] if itimes else None,
        last_input_s=itimes[-1] if itimes else None,
        prediction_s=None,
        confirmed_s=None,
        delivery_s=None,
        delay_s=None,
        camera_samples=len(ctimes),
        input_samples=len(itimes),
        joint_samples=0,
        joint_consecutive=False,
        camera_uncertain=camera.count("uncertain"),
        input_uncertain=crop.count("uncertain"),
        capture_s=times,
        camera=camera,
        input=crop,
        alerts=[],
    )
    previous = False
    for row, c, i in zip(rows, camera, crop, strict=True):
        m = row["measurement"]
        joint = c == i == "visible"
        out["joint_samples"] += int(joint)
        out["joint_consecutive"] |= joint and previous
        previous = joint
        if joint and m["winner"] == FLOOD and out["prediction_s"] is None:
            out["prediction_s"] = m["time_s"]
        for alert in m["alerts"]:
            t = alert["delivered_s"]
            if t is None:
                raise ValueError("Expected a sealed, delivered alert.")
            if joint and alert["label"] == FLOOD:
                if out["delivery_s"] is None:
                    outcome = "correct"
                    out.update(
                        confirmed_s=m["time_s"], delivery_s=t, delay_s=t - ctimes[0]
                    )
                else:
                    outcome = "duplicate"
            elif alert["label"] != FLOOD or c == i == "none":
                outcome = "unmatched"
            else:
                outcome = "uncertain"
            out["alerts"].append(
                dict(
                    label=alert["label"],
                    confirmed_s=m["time_s"],
                    delivery_s=t,
                    outcome=outcome,
                )
            )
    if ctimes:
        out["status"] = "correct" if out["delivery_s"] is not None else "missed"
    elif itimes or "uncertain" in camera or "uncertain" in crop:
        out["status"] = "uncertain"
    else:
        out["status"] = "no_clear_flood"
    return out


def aggregate(runs):
    outcomes = Counter(r["status"] for r in runs)
    alerts = Counter(a["outcome"] for r in runs for a in r["alerts"])
    delays = [r["delay_s"] for r in runs if r["delay_s"] is not None]
    return dict(
        runs=len(runs),
        camera_opportunities=sum(r["camera_samples"] > 0 for r in runs),
        input_opportunities=sum(r["input_samples"] > 0 for r in runs),
        joint_opportunities=sum(r["joint_samples"] > 0 for r in runs),
        joint_consecutive=sum(r["joint_consecutive"] for r in runs),
        correct=outcomes["correct"],
        missed=outcomes["missed"],
        within_30s=sum(d <= 30 for d in delays),
        uncertain=outcomes["uncertain"],
        no_clear_flood=outcomes["no_clear_flood"],
        unmatched_alerts=alerts["unmatched"],
        uncertain_alerts=alerts["uncertain"],
        duplicate_alerts=alerts["duplicate"],
        median_delay_s=statistics.median(delays) if delays else None,
        **{
            k: sum(r[k] for r in runs)
            for k in (
                "camera_samples",
                "input_samples",
                "joint_samples",
                "camera_uncertain",
                "input_uncertain",
            )
        },
    )


def verify_timeline(entries, digest):
    payload = json.dumps(entries, separators=(",", ":")).encode()
    if hashlib.sha256(payload).hexdigest() != digest:
        raise ValueError("Different capture times or pixels. New review required.")


def score(path=PILOT, *, archived=False):
    labels = locked_sequences(archived=archived)
    pilot.seal(path)
    runs = []
    repeats = {"camera": defaultdict(list), "input": defaultdict(list)}
    for seed in pilot.SEEDS:
        for method in pilot.STRATEGIES:
            name = pilot.trial_name(pilot.FIRST, seed, method)
            with gzip.open(path / name, "rt") as f:
                rows = json.load(f)
            results = {}
            for channel in repeats:
                code, times, marks = labels[name][channel]
                timeline = []
                for n, (row, mark) in enumerate(zip(rows, marks, strict=True), 1):
                    m = row["measurement"]
                    sha = (
                        m["source_sha256"]
                        if channel == "camera"
                        else m["raw"][0]["input_sha256"]
                    )
                    if archived:
                        timeline.append([m["time_s"], sha])
                    else:
                        with Image.open(REVIEW / code / f"{n:02}.png") as im:
                            if m["time_s"] != times[n - 1] or checksum(im) != sha:
                                raise ValueError(
                                    "Observation and reviewed frame differ."
                                )
                    repeats[channel][sha].append(mark)
                if archived:
                    verify_timeline(timeline, times)
                results[channel] = marks
            runs.append(analyze(rows, results["camera"], results["input"]))
    return dict(
        annotation_source=SOURCE,
        marks_sha256=MARKS_HASH,
        key_sha256=KEY_HASH,
        rules_sha256=RULE_HASH,
        observations=sum(len(r["capture_s"]) for r in runs),
        repeats={
            k: dict(
                distinct=len(v),
                repeated=sum(len(a) > 1 for a in v.values()),
                disagree=sum(len(set(a)) > 1 for a in v.values()),
            )
            for k, v in repeats.items()
        },
        strategies={
            s: aggregate([r for r in runs if r["strategy"] == s])
            for s in pilot.STRATEGIES
        },
        total=aggregate(runs),
        runs=runs,
    )


def append_review(path=PILOT):
    """Only attach an annotation when every capture and pixel hash agrees."""
    dest = pilot.BUILD / "route-pilot.json" if path == PILOT else path / "summary.json"
    report = pilot.score(path)
    if path == PILOT and pilot.record_hash(report) != PRIMARY_HASH:
        raise ValueError("Primary summary changed.")
    review = score(path, archived=path != PILOT)
    if dest.exists():
        old = pilot.read(dest)
        previous = old.pop("pixel_review", None)
        if old != report or previous is not None and previous != review:
            raise ValueError("An existing analysis differs.")
        if previous is not None:
            return review
    pilot.save(dest, {**report, "pixel_review": review})
    return review


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--name", default=REVIEW.name)
    p.add_argument(
        "--reuse-key",
        action="store_true",
        help="Use existing codes for a byte-for-byte replication in a fresh directory.",
    )
    p.add_argument(
        "--score",
        action="store_true",
        help="Join a locked review to the original evidence without rerunning trials.",
    )
    options = p.parse_args()
    if (
        not options.name.replace("-", "").isalnum()
        or Path(options.name).name != options.name
    ):
        p.error("Choose a new directory name.")
    if options.score:
        if options.reuse_key:
            p.error("Use --reuse-key only for regenerating anonymous images.")
        path = PILOT if options.name == REVIEW.name else pilot.LOCAL / options.name
        print(json.dumps(append_review(path)["total"], indent=2))
        return
    produce(
        pilot.LOCAL / options.name,
        pilot.LOCAL / (options.name + "-key.json"),
        KEY if options.reuse_key else None,
    )


if __name__ == "__main__":
    main()
