"""Offline CPU checks of archived development records and inference. See research/models.md."""

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
from random import Random
import statistics
from zipfile import ZipFile

import numpy as np
from PIL import Image, features, __version__ as pillow_version

from flight_lab.detector import (
    CONFIDENCE,
    CONTRACT,
    SIZE,
    SOURCE,
    UNIFIED,
    PersonDetector,
    letterbox,
    overlaps,
)
from flight_lab.model import Classifier, sha256_file

AIDER = "2c6605dca4efbce148ffa76c7a3346a2ae262697a4e26469ea7d251c6dac7b7b"
ZIP = "5c5c1eb25653642da7ee79ef30dfd3eb82eccaeb1e7a5ee587b3582bf056ba00"
PREDICTIONS = "c008dc649e09fea901d1ce3af116e17a6573341e0ba467dfec0ce9a9e325d357"
VALIDATION = "2ce363b82becf50e700ff65fe6852a803b9dff0eed7e0633e55c0a5d4a743701"
LAND_LEDGER = "24eda59349dfe8d7a9a8c2996f6da1542521d179daafff0273b396b8bffa04af"
LAND_CPU = "8d5f2bed846e95a419dfc619a4967d7cd4840bc011e9dde6cc0815480b75d004"


def check(path, digest):
    if sha256_file(path) != digest:
        raise ValueError(f"Different file than the archived input: {path.name}")
    return path


def read(path):
    with (gzip.open if path.suffix == ".gz" else open)(path, "rt") as f:
        return json.load(f)


def grade(rows, threshold=CONFIDENCE, side=SIZE):
    """Score source-pixel boxes once each, in confidence order, at IoU >= 0.5."""
    tp = fp = count = empty_fp = 0
    sizes = Counter()
    matches = Counter()
    for row in rows:
        truth = np.asarray(row["truth"], dtype=float).reshape(-1, 4)
        count += len(truth)
        found = set()
        for *box, score in sorted(row["predictions"], key=lambda b: -b[4]):
            if score < threshold:
                continue
            ious = overlaps(np.array(box), truth)
            if found:
                ious[list(found)] = -1
            if len(ious) and max(ious) >= 0.5:
                found.add(int(ious.argmax()))
                tp += 1
            else:
                fp += 1
                empty_fp += int(not len(truth))
        for i, (x1, y1, x2, y2) in enumerate(truth):
            size = min(x2 - x1, y2 - y1) * side / max(row["width"], row["height"])
            band = "<8" if size < 8 else "8-<16" if size < 16 else "16-<32" if size < 32 else ">=32"
            sizes[band] += 1
            matches[band] += int(i in found)
    return dict(
        views=len(rows),
        people=count,
        empty=sum(not row["truth"] for row in rows),
        tp=tp,
        fp=fp,
        fn=count - tp,
        empty_fp=empty_fp,
        precision=tp / (tp + fp) if tp + fp else None,
        recall=tp / count if count else None,
        input_side=side,
        shorter_side={k: [matches[k], sizes[k]] for k in sizes},
    )


def export_land(land, output):
    """Only unpickle the exact local historical detector verified by SHA-256."""
    import onnx
    import torch
    from ultralytics import YOLO

    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    file = check(land / "e02/output/full_cycle/coco_epoch00.pt", SOURCE)
    model = YOLO(str(file))
    if model.task != "detect" or model.names != {0: "person"}:
        raise ValueError("Unexpected land detector.")
    net = model.model.float().eval().fuse(verbose=False)
    head = net.model[-1]
    head.export = True
    head.dynamic = False
    head.format = "onnx"
    sample = torch.zeros((1, 3, SIZE, SIZE))
    data = io.BytesIO()
    with torch.inference_mode():
        net(sample)
        torch.onnx.export(
            net,
            sample,
            data,
            input_names=["rgb"],
            output_names=["person"],
            opset_version=17,
            dynamo=False,
        )
    graph = onnx.load_from_string(data.getvalue())
    onnx.helper.set_model_props(graph, {"flight_lab": CONTRACT, "source_sha256": SOURCE})
    onnx.checker.check_model(graph)
    with output.open("xb") as f:
        f.write(graph.SerializeToString())


def verify_detector(land, export_path, fresh):
    """Use all 93 frozen development frames and the archived CPU reference detections."""
    if not export_path.exists():
        export_land(land, export_path)
    detector = PersonDetector(export_path)
    ledger = check(land / "materialized_records.jsonl.gz", LAND_LEDGER)
    with gzip.open(ledger, "rt") as f:
        frames = {r["id"]: r for line in f if (r := json.loads(line))["split"] == "development"}
    native = read(check(land / "paused_review/epoch0.json.gz", LAND_CPU))
    if len(native) != 93 or set(frames) != {r["id"] for r in native}:
        raise ValueError("Unexpected development roster.")
    if fresh:
        import torch
        from ultralytics import YOLO
        from ultralytics.utils import torch_utils

        torch.set_num_threads(2)
        torch_utils.NUM_THREADS = 2
        native_model = YOLO(str(check(land / "e02/output/full_cycle/coco_epoch00.pt", SOURCE)))
    rows, errors, durations = [], [], []
    archive_errors, native_rows = [], []
    swaps = 0
    for ref in native:
        rec = frames[ref["id"]]
        path = check(land / "fit_upload" / rec["storage"]["asset"], rec["image_sha256"])
        with Image.open(path) as image:
            if image.size != (ref["width"], ref["height"]):
                raise ValueError("Development geometry changed.")
            result = detector.predict(image)
            if fresh:
                current = native_model.predict(
                    [image],
                    imgsz=SIZE,
                    rect=False,
                    batch=1,
                    conf=0.001,
                    iou=0.5,
                    max_det=300,
                    classes=[0],
                    device="cpu",
                    augment=False,
                    half=False,
                    verbose=False,
                    save=False,
                )[0]
                bgr = np.ascontiguousarray(np.asarray(image.convert("RGB"))[:, :, ::-1])
                tensor = native_model.predictor.preprocess([bgr]).numpy()
                if not np.array_equal(tensor, letterbox(image)[1]):
                    raise ValueError("Native and ONNX preprocessors produced different tensors.")
                current_rows = [
                    b[:5] for b in current.boxes.data.cpu().tolist() if b[4] >= CONFIDENCE
                ]
                native_rows.append(dict(ref, predictions=current_rows))
        pred = [r["box"] + [r["confidence"]] for r in result["detections"]]
        expected = [b for b in ref["predictions"] if b[4] >= CONFIDENCE]
        if len(pred) != len(expected):
            raise ValueError(f"Different box count: {ref['id']}")
        # For historical drift also compare spatially corresponding boxes whenever rank flips.
        if pred:
            pool = list(range(len(expected)))
            for index, box in enumerate(pred):
                overlap = overlaps(np.array(box[:4]), np.array(expected)[pool, :4])
                j = pool.pop(int(overlap.argmax()))
                swaps += int(index != j)
                archive_errors.append(np.abs(np.array(box) - expected[j]))
        if fresh:
            expected = current_rows
        durations.append(result["inference_ms"])
        errors.extend(np.abs(np.array(p) - q) for p, q in zip(pred, expected, strict=True))
        rows.append(dict(ref, predictions=pred))
    box_error = float(np.max(np.array(errors)[:, :4]))
    score_error = float(np.max(np.array(errors)[:, 4]))
    same = grade(rows) == grade(native_rows if fresh else native)
    spatial_errors = np.array(archive_errors)
    return dict(
        model=detector.info,
        ledger=LAND_LEDGER,
        reference="native CPU batch 1" if fresh else LAND_CPU,
        archive=dict(
            hash=LAND_CPU,
            changed_rank=swaps,
            spatially_matched_max_box=float(spatial_errors[:, :4].max()),
            spatially_matched_max_score=float(spatial_errors[:, 4].max()),
            same_counts=grade(rows) == grade(native),
        ),
        stats=grade(rows),
        boxes=len(errors),
        max_source_pixel_error=box_error,
        max_score_error=score_error,
        match=same and box_error <= 0.05 and score_error <= 1e-4,
        median_inference_ms=statistics.median(durations),
        p95_inference_ms=float(np.percentile(durations, 95)),
    )


def classifier_replay(model, source, historical, current):
    """Rebuild the original JPEGs and vary only the decoder before the website transform."""
    import cv2

    cv2.setNumThreads(1)
    clf = Classifier(check(model, AIDER))
    prior = read(check(historical / "historical-scores.json", PREDICTIONS))
    validator = read(check(historical / "historical-validator.json", VALIDATION))
    if (
        prior["model_sha256"] != clf.info["source_sha256"]
        or prior["model_sha256"] != validator["model_sha256"]
    ):
        raise ValueError("Historical and ONNX source hashes differ.")
    old = {r["id"]: r for r in prior["details"]}
    native = {}
    if current:
        new = read(current)
        native = {r["id"]: r["probabilities"] for r in new["details"]}
        if set(native) != set(old) or new["model_sha256"] != clf.info["source_sha256"]:
            raise ValueError("Different current native images or source checkpoint.")
    rows, counts = [], {}
    with ZipFile(check(source, ZIP)) as archive:
        for label in clf.info["labels"]:
            names = sorted(
                n
                for n in archive.namelist()
                if n.startswith("AIDER/" + label + "/")
                and n.lower().endswith((".jpg", ".jpeg", ".png"))
            )
            Random(42).shuffle(names)
            n = int(len(names) * 0.2)
            counts[label] = dict(validation=n, train=len(names) - n)
            for i, name in enumerate(names[:n]):
                if old[name]["label"] != label:
                    raise ValueError("Historical label mismatch.")
                with Image.open(io.BytesIO(archive.read(name))) as im:
                    im.thumbnail((640, 640))
                    buf = io.BytesIO()
                    im.convert("RGB").save(buf, format="JPEG", quality=85)
                with Image.open(io.BytesIO(buf.getvalue())) as im:
                    pil = im.convert("RGB")
                bgr = cv2.imdecode(np.frombuffer(buf.getvalue(), np.uint8), cv2.IMREAD_COLOR)
                cv = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
                a = clf.predict(pil)
                same = np.array_equal(pil, cv)
                b = a if same else clf.predict(cv)
                saved = old[name]["probabilities"]
                row = dict(
                    name=name,
                    label=label,
                    index=i,
                    decoded_identical=same,
                    crop_identical=np.array_equal(a["input"], b["input"]),
                    saved=max(saved, key=saved.get),
                    pillow=max(a["scores"], key=a["scores"].get),
                    opencv=max(b["scores"], key=b["scores"].get),
                    max_saved_error=max(abs(v - a["scores"][k]) for k, v in saved.items()),
                )
                if len({row[k] for k in ("saved", "pillow", "opencv")}) > 1:
                    row["scores"] = dict(pillow=a["scores"], opencv=b["scores"])
                if current:
                    row["max_native_error"] = max(
                        abs(v - a["scores"][k]) for k, v in native[name].items()
                    )
                    row["native"] = max(native[name], key=native[name].get)
                rows.append(row)
    if len(rows) != 1286 or {r["name"] for r in rows} != set(old):
        raise ValueError("Split mismatch.")
    return dict(
        model=AIDER,
        source=ZIP,
        saved=PREDICTIONS,
        validator=VALIDATION,
        opencv=cv2.__version__,
        counts=counts,
        validator_top1=validator["results"]["metrics/accuracy_top1"],
        correct={k: sum(r[k] == r["label"] for r in rows) for k in ("saved", "pillow", "opencv")},
        decoded_identical=sum(r["decoded_identical"] for r in rows),
        crop_identical=sum(r["crop_identical"] for r in rows),
        disagreements=[r for r in rows if "scores" in r],
        within_1e_minus_4=sum(r["max_saved_error"] <= 1e-4 for r in rows),
        max_pillow_error=max(r["max_saved_error"] for r in rows),
        current_batch16=dict(
            hash=sha256_file(current),
            agreement=sum(r["native"] == r["pillow"] for r in rows),
            correct=sum(r["native"] == r["label"] for r in rows),
            within_1e_minus_4=sum(r["max_native_error"] <= 1e-4 for r in rows),
            max_error=max(r["max_native_error"] for r in rows),
        )
        if current
        else None,
    )


def historical_boxes(root, route):
    """Recompute 101-point interpolated AP50 and cutoff TP/FP from the original PR rows."""
    folder = root / "output/person_final" / route
    lock = read(folder / "final_lock.json")
    archived = read(folder / f"final_{route}_comparison.json")
    sealed = check(root / "dataset" / f"sealed_person_{route}.bin", lock["archive_sha256"])
    with ZipFile(sealed) as z:
        if hashlib.sha256(z.read("manifest.csv")).hexdigest() != lock["final_manifest_sha256"]:
            raise ValueError("Sealed roster mismatch.")
    results = {}
    for key, spec in lock["models"].items():
        old = archived["models"][key]
        check(root / "dataset" / spec["weights"], spec["sha256"])
        if old["checkpoint_sha256"] != spec["sha256"]:
            raise ValueError("Checkpoint changed.")
        path = folder / key / "pr.csv"
        precision, recall = [], []
        tp = fp = 0
        with path.open() as f:
            for row in csv.DictReader(f):
                precision.append(float(row["precision"]))
                recall.append(float(row["recall"]))
                if float(row["confidence"]) >= spec["confidence"]:
                    tp, fp = int(row["tp"]), int(row["fp"])
        envelope = np.maximum.accumulate(precision[::-1])[::-1]
        r = np.array(recall)
        ap = float(np.mean([np.max(envelope[r >= t], initial=0) for t in np.linspace(0, 1, 101)]))
        op = old["operating_point"]
        if (tp, fp) != (op["tp"], op["fp"]) or abs(ap - old["ap50"]) > 1e-7:
            raise ValueError(
                f"Historical curve readback failed for {route} {key}: {tp}, {fp}, {ap}"
            )
        results[key] = dict(
            checkpoint=spec["sha256"],
            mode=spec["mode"],
            confidence=spec["confidence"],
            tp=tp,
            fp=fp,
            fn=op["fn"],
            ap50=ap,
            curve_sha256=sha256_file(path),
        )
    return dict(views=lock["final_frame_count"], groups=lock["final_group_count"], models=results)


def replay_nomad(root, path):
    """Re-evaluate the previously reported 288 NOMAD test tiles without changing any cutoff."""
    import cv2

    detector = PersonDetector(check(path, UNIFIED))
    records = []
    seconds = []
    with ZipFile(root / "dataset/sealed_person_land.bin") as z:
        for row in csv.DictReader(io.StringIO(z.read("manifest.csv").decode())):
            file = row["image"]
            rgb = cv2.cvtColor(
                cv2.imdecode(np.frombuffer(z.read(file), np.uint8), cv2.IMREAD_COLOR),
                cv2.COLOR_BGR2RGB,
            )
            image = Image.fromarray(rgb)
            truth = []
            for label in z.read(
                file.replace("images/", "labels/").replace(".jpg", ".txt")
            ).splitlines():
                cls, x, y, w, h = map(float, label.split())
                if cls != 0:
                    raise ValueError("Expected only person annotations.")
                truth.append(
                    [
                        (x - w / 2) * image.width,
                        (y - h / 2) * image.height,
                        (x + w / 2) * image.width,
                        (y + h / 2) * image.height,
                    ]
                )
            output = detector.predict(image)
            seconds.append(output["inference_ms"])
            predictions = [b["box"] + [b["confidence"]] for b in output["detections"]]
            records.append(
                dict(
                    width=image.width,
                    height=image.height,
                    truth=truth,
                    predictions=predictions,
                    altitude=row["altitude_m"],
                    group=row["group"],
                )
            )
    if len(records) != 288 or len({r["group"] for r in records}) != 2:
        raise ValueError("NOMAD test roster changed.")
    cut = detector.info["confidence"]
    return dict(
        model=detector.info,
        median_inference_ms=statistics.median(seconds),
        all=grade(records, cut, 960),
        altitude_m={
            h: grade([r for r in records if r["altitude"] == h], cut, 960)
            for h in sorted({r["altitude"] for r in records})
        },
    )


def video_scores(folder):
    """Recount the original temporal experiments by class, without relying on saved hits."""
    truth, predicted, hits = Counter(), Counter(), Counter()
    groups = set()
    with (folder / "test_predictions.csv").open() as f:
        for item in csv.DictReader(f):
            scores = json.loads(item["scores"])
            winner = max(scores, key=scores.get)
            (label,) = json.loads(item["actual_labels"])
            if [winner] != json.loads(item["predicted_labels"]):
                raise ValueError("Archived action label disagrees with scores.")
            groups.add(item["group"])
            truth[label] += 1
            predicted[winner] += 1
            hits[label] += int(winner == label)
    f1 = [2 * hits[k] / (truth[k] + predicted[k]) for k in truth]
    return dict(
        checkpoint=sha256_file(folder / "temporal_best.pt"),
        prediction_sha256=sha256_file(folder / "test_predictions.csv"),
        count=sum(truth.values()),
        groups=len(groups),
        correct=sum(hits.values()),
        macro_f1=statistics.mean(f1),
        per_class={
            k: dict(tp=hits[k], fn=truth[k] - hits[k], fp=predicted[k] - hits[k]) for k in truth
        },
    )


def actions(folder, tracking):
    freeze = read(folder / "freeze.json")
    for name, expected in freeze["weights"].items():
        check(tracking / name, expected)
    results = {}
    for site in freeze["sites"]:
        ref = read(folder / f"{site}-accuracy.json")
        check(folder / "freeze.json", ref["freeze_sha256"])
        check(folder / f"{site}-blind.json", ref["prediction_sha256"])
        results[site] = dict(
            expected=ref["action"], **{k: v["predicted_action"] for k, v in ref["rows"].items()}
        )
    return results


def traffic(folder):
    fit = folder / "fit18/output/traffic_full_cycle"
    settings = read(fit / "training.json")
    final = read(folder / "final/output/traffic_full_cycle/final.json")
    check(fit / "selected.pt", final["model_sha256"])
    for role in ("head", "encoder"):
        name = settings["settings"][role + "_file"]
        check(folder / "dataset/final" / name, settings["settings"][role + "_sha256"])
    threshold = settings["settings"]["threshold"]
    results = {}
    for arm, ref in final["result"]["arms"].items():
        scores = {}
        for kind in ("routine_stream", "reviewed_contact"):
            subset = [w for w in final["windows"] if w["kind"] == kind]
            scores[kind] = [sum(w["score"][arm] >= threshold for w in subset), len(subset)]
        if scores["routine_stream"][0] != ref["normal"]["independent_pooled"]["alerted_windows"]:
            raise ValueError("Routine-traffic alarms differ.")
        results[arm] = scores
    return dict(
        selected=final["model_sha256"],
        threshold=threshold,
        epoch=settings["best_epoch"],
        count=len(final["windows"]),
        arms=results,
    )


def archived_models(records, cycle, tracking):
    final = records / "improvement/next_round/final"
    boxes = {r: historical_boxes(final / "person", r) for r in ("land", "water")}
    deployment = {}
    for name in ("prior_unified", "water_prior_temporal"):
        directory = final / "deployment" / name
        parity = read(directory / "dynamic_pipeline_parity.json")
        check(directory / "person_dynamic_fp32.onnx", parity["onnx_sha256"])
        check(final / "person/dataset" / (name + ".pt"), parity["checkpoint_sha256"])
        cases = parity["results"]
        deployment[name] = dict(
            sha256=parity["onnx_sha256"],
            cases=len(cases),
            same_count=sum(r["pytorch_boxes"] == r["onnx_boxes"] for r in cases),
        )
    modern = {}
    for route in ("land", "water"):
        paths = cycle / route
        with (paths / "measured/development.csv").open() as f:
            for row in csv.DictReader(f):
                k = row["arm"]
                epoch = int(row["epoch"])
                file = next(paths.glob(f"e*/output/full_cycle/{k}_epoch{epoch:02}.pt"))
                check(file, row["weights_sha256"])
                data = read(file.with_name(f"{k}_dev_{epoch:02}.json.gz"))
                result = grade(data, side=1280 if route == "land" else 960)
                if any(result[t] != int(row[t]) for t in ("tp", "fp", "fn")):
                    raise ValueError(f"Development counts differ for {route} {file.name}")
                modern[route + "_" + file.stem] = dict(
                    checkpoint=row["weights_sha256"], stats=result
                )
    modern["land_historical_converted"] = grade(
        read(cycle / "land/paused_review/historical_converted.json.gz")
    )
    modern["water_adapted_05"] = grade(
        read(cycle / "water/paused_review/adapted_dev_05.json.gz"), side=960
    )
    reports = {
        n: video_scores(records / "kaggle" / n / "output/video_model")
        for n in ("aeriform", "tudat")
    }
    reports["aeriform_field"] = actions(
        records / "aeriform_field_20261130/lead/fresh-flight-accuracy-v6", tracking
    )
    reports["traffic"] = traffic(cycle / "traffic")
    vidi = read(records / "vidi_pilot/download_report.json")
    with (records / "vidi_pilot/manifest.csv").open() as f:
        reports["vidi"] = dict(
            attempts=vidi["attempted"],
            failures=len(vidi["failed"]),
            downloaded=vidi["downloaded"],
            manifest_rows=sum(1 for _ in csv.DictReader(f)),
        )
    replay = replay_nomad(
        final / "person", records / "goal_closeout/land/checkpoints/person_dynamic_fp32.onnx"
    )
    return dict(
        archived_pr=boxes,
        archived_parity=deployment,
        development=modern,
        temporal=reports,
        nomad_unified_replay=replay,
    )


def main():
    os.environ.update(YOLO_AUTOINSTALL="false", YOLO_OFFLINE="true")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    routes = p.add_subparsers(dest="task", required=True)
    d = routes.add_parser("detector")
    d.add_argument("land", type=Path)
    d.add_argument("onnx", type=Path)
    d.add_argument(
        "--fresh", action="store_true", help="Also compare current native batch-one predictions."
    )
    c = routes.add_parser("classifier")
    c.add_argument("onnx", type=Path)
    c.add_argument("zip", type=Path)
    c.add_argument("historical", type=Path)
    c.add_argument("--current", type=Path, help="Fresh native frozen_replay.py output.")
    a = routes.add_parser("archive")
    a.add_argument("records", type=Path)
    a.add_argument("cycle", type=Path)
    a.add_argument("tracking", type=Path)
    args = p.parse_args()
    if args.output.exists():
        raise FileExistsError("Choose a new receipt location.")
    start = datetime.now(timezone.utc)
    if args.task == "archive":
        result = archived_models(args.records, args.cycle, args.tracking)
    elif args.task == "detector":
        result = verify_detector(args.land, args.onnx, args.fresh)
    else:
        result = classifier_replay(args.onnx, args.zip, args.historical, args.current)
    result.update(
        pillow=pillow_version,
        jpeg=features.version("jpg"),
        libjpeg_turbo=features.version("libjpeg_turbo"),
    )
    result.update(start_utc=start.isoformat(), end_utc=datetime.now(timezone.utc).isoformat())
    with args.output.open("x") as f:
        json.dump(result, f, allow_nan=False, indent=2)
    print(json.dumps(result, indent=2))
    if result.get("match") is False:
        raise SystemExit("Detector parity check failed.")


if __name__ == "__main__":
    main()
