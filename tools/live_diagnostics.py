"""Paired stress tests on every one-second observation of the five development videos.

No labels, stored probabilities or segmentation masks go into the graph. The
optional detector check samples the first eight seconds of each development
recording and does not participate in any scene decision.
"""

import argparse
import io
from collections import Counter
from datetime import datetime, timezone
from statistics import mean

import onnxruntime as ort
from PIL import Image, ImageEnhance, ImageFilter

from flight_lab.assessment import aggregate, assess
from flight_lab.core import ASSETS, LABELS, ONNX, ROOT, read, save
from flight_lab.model import _probabilities, _rgb_input, sha256_file
from flight_lab.observations import Confirmation, Tracks, center_box, checksum
from flight_lab.recordings import Flight

PROBES = ("unchanged", "dark", "bright", "resolution", "horizontal", "jpeg")


def perturb(image, name):
    """Change one image property per paired comparison."""
    if name == "unchanged":
        return image
    if name in ("dark", "bright"):
        return ImageEnhance.Brightness(image).enhance(0.5 if name == "dark" else 1.5)
    if name == "resolution":
        small = image.resize((160, 90), Image.Resampling.BILINEAR)
        return small.resize(image.size, Image.Resampling.BILINEAR)
    if name == "horizontal":
        # Nineteen adjacent source pixels, a uniform linear blur proxy.
        return image.filter(ImageFilter.BoxBlur((9, 0)))
    if name == "jpeg":
        data = io.BytesIO()
        image.save(data, format="JPEG", quality=20, subsampling=2)
        with Image.open(data) as received:
            return received.convert("RGB")
    raise ValueError(name)


def engine():
    path = ASSETS / "emergency_verified.onnx"
    if sha256_file(path) != ONNX:
        raise ValueError("AIDER graph checksum mismatch")
    options = ort.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    session = ort.InferenceSession(
        path.read_bytes(), sess_options=options, providers=["CPUExecutionProvider"]
    )
    import json

    meta = json.loads(session.get_modelmeta().custom_metadata_map["aider_flight_lab"])
    if meta["labels"] != LABELS:
        raise ValueError("Unexpected label order")
    return session


def measure(session, image, t, frame_idx, rule, limit):
    crop, pixels = _rgb_input(image)
    (arr,) = session.run(["probabilities"], {"rgb": pixels})
    scores = dict(zip(LABELS, map(float, _probabilities(arr[0])), strict=True))
    _, alerts = rule.update(
        [dict(box=center_box(*image.size), scores=scores)], t, 0.25, limit
    )
    return dict(
        time_s=t,
        frame=frame_idx,
        mode="center",
        winner=max(scores, key=scores.get),
        scores=scores,
        alerts=alerts,
        input_sha256=checksum(crop),
    )


def audit(pilot):
    """Read immutable pilot outputs for consistency, without replaying evaluation."""
    summary = read(pilot / "summary.json")
    if summary["model"] != ONNX or summary["smoke"]:
        raise ValueError("Expected a complete AIDER pilot")
    if summary["protocol"] != sha256_file(ROOT / "research/live-protocol.md"):
        raise ValueError("Pilot protocol changed")
    result = {}
    for group, tests in summary["splits"].items():
        data = {}
        for method, trial in tests.items():
            if method == "paired":
                continue
            for flight in trial["flights"]:
                item = read(pilot / f"{method}-{flight['id']}.json")
                if flight != dict(id=item["record"], **item["score"]):
                    raise ValueError("Scored rows and pilot summary differ")
                shots = item["observations"]
                signature = [
                    (s["frame"], s["time_s"], s["source_sha256"]) for s in shots
                ]
                ref = data.setdefault(flight["id"], signature)
                # Even 2 Hz observations must reproduce the 1 Hz source frames.
                if (signature[::2] if method == "faster" else signature) != ref:
                    raise ValueError("Unmatched media samples")
        result[group] = {k: len(v) for k, v in data.items()}
    return result


def diagnose(session, record, output, pilot, tracker):
    key = record["id"]
    baseline = read(pilot / f"center-{key}.json")
    if baseline["sha256"] != record["sha256"]:
        raise ValueError("Video checksum mismatch")
    expected = baseline["observations"]
    traces = {name: [] for name in PROBES}
    rules = {name: Confirmation() for name in PROBES}
    tracks, linked = Tracks(), []
    errors = []
    with Flight(key, 1) as video:
        for (image, t, idx), sample in zip(video, expected, strict=True):
            if (sample["frame"], sample["time_s"], sample["source_sha256"]) != (
                idx,
                t,
                checksum(image),
            ):
                raise ValueError("Re-decoded source changed")
            for name in PROBES:
                row = measure(
                    session,
                    perturb(image, name),
                    t,
                    idx,
                    rules[name],
                    record["duration_s"],
                )
                if name == "unchanged":
                    delta = max(
                        abs(row["scores"][k] - sample["scores"][k]) for k in LABELS
                    )
                    errors.append(delta)
                    if (
                        sample["raw"][0]["input_sha256"] != row["input_sha256"]
                        or delta > 1e-4
                        or sample["winner"] != row["winner"]
                        or [(a["label"], a["delivered_s"]) for a in sample["alerts"]]
                        != [(a["label"], a["delivered_s"]) for a in row["alerts"]]
                    ):
                        raise ValueError("Unchanged baseline failed replay")
                traces[name].append(row)
            if tracker and t < 8:
                from flight_lab.people import detect

                det = detect(tracker, image)
                linked.append(
                    dict(
                        time_s=t,
                        boxes=tracks.assign(det["boxes"]),
                        detector_sha256=det["sha256"],
                    )
                )
    save(
        output / f"{key}.json",
        dict(source=record["sha256"], rows=traces, tracks=linked),
    )
    labels = Counter(b["track"] for row in linked for b in row["boxes"])
    details = {}
    for name, rows in traces.items():
        result = assess(record, rows)
        if not result["reviewed"]:
            raise ValueError("Missing locked review")
        details[name] = dict(
            changes=sum(
                pair["winner"] != row["winner"]
                for pair, row in zip(traces["unchanged"], rows, strict=True)
            ),
            mean_score=mean(row["scores"][key] for row in rows),
            peak_score=max(row["scores"][key] for row in rows),
            score=result,
        )
    return dict(
        count=len(expected),
        max_replay_error=max(errors),
        probes=details,
        tracks=dict(
            frames=len(linked),
            boxes=sum(labels.values()),
            ids=len(labels),
            repeated=sum(n > 1 for n in labels.values()),
            longest=max(labels.values(), default=0),
        ),
    )


def run(pilot, output, tracker):
    records = read(ROOT / "protocols/library.json")
    if [r["id"] for r in records] != LABELS:
        raise ValueError("Expected all five development videos in manifest order")
    counts = audit(pilot)
    session = engine()
    output.mkdir(exist_ok=False, parents=True)
    flights = {}
    for record in records:
        key = record["id"]
        flights[key] = diagnose(session, record, output, pilot, tracker)
        print(key, flights[key]["count"], flights[key]["tracks"])
    totals = {}
    for name in PROBES:
        results = [f["probes"][name] for f in flights.values()]
        totals[name] = dict(
            **aggregate([r["score"] for r in results]),
            changed_winners=sum(r["changes"] for r in results),
        )
        print(name, totals[name])
    save(
        output / "summary.json",
        dict(
            created_utc=datetime.now(timezone.utc).isoformat(),
            model=ONNX,
            pilot_sha256=sha256_file(pilot / "summary.json"),
            script_sha256=sha256_file(ROOT / "tools/live_diagnostics.py"),
            tracker=tracker,
            matched_samples=counts,
            ort_version=ort.__version__,
            pillow_version=Image.__version__,
            threads=1,
            flights=flights,
            summary=totals,
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", default="paired-v1")
    parser.add_argument("--name", default="diagnostics")
    parser.add_argument("--tracker", choices=("land", "e00"))
    args = parser.parse_args()
    if any(not s.replace("-", "").isalnum() for s in (args.pilot, args.name)):
        raise SystemExit("Provide simple folder names")
    parent = ROOT / "exports/local"
    run(parent / args.pilot, parent / args.name, args.tracker)
