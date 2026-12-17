"""Post-flight, multi-label evaluation. This module never participates in navigation or inference."""

from bisect import bisect_right
import gzip
import hashlib
import csv
import io
import json
import math
from collections import Counter
from statistics import mean, median

from . import assessment
from .core import ROOT

TASKS = ("flooded_areas", "fire", "collapsed_building", "traffic_incident")
EPS = 1e-8


def _ratio(n, d):
    return n / d if d else None


def _contains(intervals, t):
    return any(a <= t < b for a, b in intervals or ())


def _first(intervals):
    return min((a for a, _ in intervals or ()), default=None)


def _time_of(rows, field):
    return min((a[field] for a in rows if a.get(field) is not None), default=None)


def _percentile(values, fraction):
    if not values:
        return None
    x = sorted(values)
    index = (len(x) - 1) * fraction
    i = int(index)
    return x[i] + (index - i) * (x[math.ceil(index)] - x[i])


def locked_reference(record):
    """Convert inclusive frame numbers into half-open source time intervals."""
    if record.get("group") in ("map", "imported"):
        return None
    key = record.get("id")
    ref = assessment.references().get(key)
    if not ref:
        return None
    if ref["sha256"] != record["sha256"]:
        raise ValueError("Visibility lock differs from the recorded video")
    pts = ref.get("pts")
    end = record["duration_s"]

    def stamp(i):
        if pts is not None:
            return pts[i] if i < len(pts) else end
        return min(end, i / ref["fps"])

    def seconds(intervals):
        return [[stamp(a), stamp(b + 1)] for a, b in intervals]

    events = [
        dict(
            id=e["id"],
            label=e["label"],
            clear=seconds(e["clear"]),
            uncertain=seconds(e["uncertain"]),
            crop=seconds(e["crop"]),
            confidence=None,
        )
        for e in ref["events"]
    ]
    return dict(
        annotation_source="blinded AI visual review",
        lock=ref["lock"],
        scope=["flooded_areas"] if ref.get("scope") else list(TASKS),
        sha256=ref["sha256"],
        events=events,
        reviewed_intervals=[[0.0, end]],
        split="development" if record.get("group") == "library" else "locked-test",
    )


def _pixel_labels():
    """Verify the exact 110 camera/crop pairs in the secondary Houston review."""
    folder = ROOT / "exports/local/route-pilot"
    receipt = folder / "collected.json"
    if not receipt.is_file():
        return {}

    def read(path, expected):
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(f"Changed Houston review evidence in {path.name}")
        return raw

    saved = json.loads(
        read(
            receipt, "ad63bef501b5ec53482d271431616a738f36e1616e6193378b198e4f2095856f"
        )
    )
    data = json.loads(
        read(
            ROOT / "protocols/route-annotations.json",
            "3d256d0fb422ea7c8ec109afb97f00285494bbc5dd019c7709e157fce7d375ea",
        )
    )
    index = {}
    for code, series in data["sequence_key"].items():
        name = series["trial"]
        rows = json.loads(gzip.decompress(read(folder / name, saved["hashes"][name])))
        marks = data["sequences"]["sequences"][code]["frames"]
        timeline = []
        for row, mark in zip(rows, marks, strict=True):
            m = row["measurement"]
            digest = m["source_sha256"]
            crop = m["raw"][0]["input_sha256"]
            source_key = (digest, tuple(m["size"]))
            channel = series["channel"]
            timeline.append([m["time_s"], digest if channel == "camera" else crop])
            v = index.setdefault(source_key, {"crop_sha256": crop})
            if v["crop_sha256"] != crop or v.setdefault(channel, mark) != mark:
                raise ValueError("Conflicting labels for the same pixels")
        payload = json.dumps(timeline, separators=(",", ":")).encode()
        if hashlib.sha256(payload).hexdigest() != data["timeline_sha256"][code]:
            raise ValueError("Houston capture time or pixel signature changed")
    return index


def route_reference(record, rows):
    """Only exact reviewed Houston pixels qualify. No interpolation between poses."""
    if not rows or not any(
        (r.get("geo") or {}).get("scene_id", record.get("id")) == "houston-harvey"
        for r in rows
    ):
        return None
    labels = _pixel_labels()
    event = dict(
        id="houston-flood",
        label="flooded_areas",
        clear=[],
        uncertain=[],
        crop=[],
        crop_uncertain=[],
    )
    sampled = []
    for row in rows:
        key = (row.get("source_sha256"), tuple(row.get("size", ())))
        pair = labels.get(key)
        if (
            not pair
            or (row.get("geo") or {}).get("scene_id", record.get("id"))
            != "houston-harvey"
        ):
            continue
        t = row["time_s"]
        # One representable time value, irrespective of the distance to the next observation.
        point = [t, math.nextafter(t, math.inf)]
        sampled.append(point)
        if pair["camera"] == "visible":
            event["clear"].append(point)
        if pair["camera"] == "uncertain":
            event["uncertain"].append(point)
        if row.get("mode") in ("center", "smooth") and any(
            raw.get("input_sha256") == pair["crop_sha256"] for raw in row.get("raw", [])
        ):
            if pair["input"] == "visible":
                event["crop"].append(point)
            if pair["input"] == "uncertain":
                event["crop_uncertain"].append(point)
    if not sampled:
        return None
    return dict(
        annotation_source="blinded AI visual review",
        lock="65281118f7638d0e504b65e52657357df335cdad9cdc63ef8c74d64c3ffaa073",
        split="historical",
        scope=["flooded_areas"],
        sha256=record.get("sha256"),
        events=[event] if event["clear"] or event["uncertain"] else [],
        reviewed_intervals=sampled,
        reviewed_samples=len(sampled),
        point_review=True,
    )


def _visibility(event, mode):
    """Full-view timing describes field inclusion. It does not prove resized detail survived."""
    if mode in ("center", "smooth"):
        if event.get("crop") is None:
            return None, "crop unreviewed"
        return _first(event["crop"]), "reviewed center crop"
    if mode in ("letterbox", "full", "multi", "tiles"):
        return _first(event["clear"]), "full-frame field of view"
    return None, "input unreviewed"


def _events(ref, mode, available):
    output = []
    for e in ref.get("events", []):
        first, basis = _visibility(e, mode)
        output.append(
            dict(
                id=e["id"],
                category=e["label"],
                confidence=e.get("confidence"),
                supported=e["label"] in available,
                first_source_s=_first(e["clear"]),
                first_center_s=_first(e.get("crop")),
                first_input_s=first,
                input_basis=basis,
                first_input_sample_s=None,
                prediction_s=None,
                confirmed_s=None,
                delivery_s=None,
                delay_s=None,
                status="miss" if e["clear"] else "uncertain",
            )
        )
    return output


def _truth(ref, t):
    """Only explicit negatives or a complete review establish absence."""
    clear = [j for j, e in enumerate(ref["events"]) if _contains(e["clear"], t)]
    positive = {ref["events"][j]["label"] for j in clear}
    uncertain = {e["label"] for e in ref["events"] if _contains(e.get("uncertain"), t)}
    full = _contains(ref.get("reviewed_intervals"), t) or _contains(
        ref.get("normal"), t
    )
    labels = {
        k: (1 if k in positive else 0 if full and k not in uncertain else None)
        for k in ref["scope"]
    }
    normal = not positive and not uncertain and all(labels.get(k) == 0 for k in TASKS)
    return clear, labels, normal


def _prediction(row):
    if row.get("error") or not row.get("scores"):
        return None
    if "positive" in row:
        return set(row["positive"]) if row["positive"] is not None else None
    # Original AIDER outputs one mutually exclusive winner.
    if row.get("winner") and "normal" in row["scores"]:
        return {row["winner"]} - {"normal"}
    return None


def _grade(alert, t, end, clear, truth, normal, events):
    label = alert["label"]
    delivered = alert.get("delivered_s")
    confirmed = alert.get("confirmed_s", t)
    if abs(confirmed - t) > EPS or (
        delivered is not None and delivered < confirmed - EPS
    ):
        raise ValueError("Alert timestamps must belong to the confirming observation")
    expired = delivered is None or delivered > end + EPS
    matches = [events[j] for j in clear if events[j]["category"] == label]
    credited = next((e for e in matches if e["delivery_s"] is None), None)
    if credited and credited["confirmed_s"] is None:
        credited["confirmed_s"] = confirmed
    if expired:
        status = "expired"
    elif not truth:
        status = "unknown"
    elif label not in truth:
        status = "out of scope"
    elif credited:
        status = "correct"
        credited.update(
            status="hit",
            delivery_s=delivered,
            delay_s=delivered - credited["first_source_s"],
        )
    elif matches:
        status = "duplicate"
    elif truth[label] is None:
        status = "unknown"
    else:
        status = "false"
    return dict(
        alert,
        status=status,
        confirmed_s=confirmed,
        delivered_s=None if expired else delivered,
        event_id=credited["id"] if credited else matches[0]["id"] if matches else None,
        normal=normal,
    )


def _performance(rows, predicted, alerts, end):
    answered = [r for r, p in zip(rows, predicted, strict=True) if p is not None]
    latency = [r["inference_ms"] for r in answered if r.get("inference_ms") is not None]
    cost = [r["processing_ms"] for r in answered if r.get("processing_ms") is not None]
    wall = [r["wall_ms"] for r in answered if r.get("wall_ms") is not None]
    geo = next((r["geo"] for r in reversed(rows) if r.get("geo")), {})
    pred = [r for r, p in zip(rows, predicted, strict=True) if p]
    return dict(
        samples=len(rows),
        answered=len(answered),
        unanswered=len(rows) - len(answered),
        first_prediction_s=_time_of(pred, "time_s"),
        first_confirmation_s=_time_of(alerts, "confirmed_s"),
        first_delivery_s=_time_of(alerts, "delivered_s"),
        search_time_s=geo.get("delivered_s") if geo else end,
        last_sample_s=rows[-1]["time_s"] if rows else None,
        median_inference_ms=median(latency) if latency else None,
        p95_inference_ms=_percentile(latency, 0.95),
        median_processing_ms=median(cost) if cost else None,
        p95_processing_ms=_percentile(cost, 0.95),
        fps=_ratio(1000 * len(cost), sum(cost)),
        median_wall_ms=median(wall) if wall else None,
        p95_wall_ms=_percentile(wall, 0.95),
        wall_fps=_ratio(1000 * len(wall), sum(wall)),
        **{
            k: geo.get(k)
            for k in (
                "coverage",
                "ai_coverage",
                "distance_m",
                "unobserved",
                "information_gain_bits",
                "revisits",
                "repeated_edges",
                "strategy",
                "seed",
            )
        },
    )


def _rates(events, alerts, frames, normal_s, negative_s, reviewed):
    eligible = [e for e in events if e["first_source_s"] is not None]
    hits = [e["delay_s"] for e in eligible if e["status"] == "hit"]
    fast = sum(v <= 30 for v in hits)
    status = Counter(a["status"] for a in alerts)
    known = status["correct"] + status["duplicate"] + status["false"]
    uncertain = status["unknown"]
    normal_false = sum(a["normal"] and a["status"] == "false" for a in alerts)
    tp, fp, tn, fn = (frames[k] for k in ("tp", "fp", "tn", "fn"))
    total = tp + fp + tn + fn
    n, h = len(eligible), len(hits)
    return dict(
        events=n if reviewed else None,
        hits=h if reviewed else None,
        misses=n - h if reviewed else None,
        within_30s=fast if reviewed else None,
        recognition=_ratio(h, n),
        recall=_ratio(h, n),
        timely_fraction=_ratio(fast, n),
        precision=_ratio(h, known),
        lower_precision=_ratio(h, known + uncertain) if reviewed else None,
        upper_precision=_ratio(h + uncertain, known + uncertain) if reviewed else None,
        f1=_ratio(2 * h, n + known) if n else None,
        median_delay_s=median(hits) if hits else None,
        first_correct_prediction_s=_time_of(eligible, "prediction_s"),
        first_correct_confirmation_s=_time_of(eligible, "confirmed_s"),
        first_correct_delivery_s=_time_of(eligible, "delivery_s"),
        duplicates=status["duplicate"] if reviewed else None,
        false_alerts=status["false"] if reviewed else None,
        unknown_alerts=uncertain,
        out_of_scope=status["out of scope"],
        expired=status["expired"],
        delivered=len(alerts) - status["expired"],
        normal_s=normal_s,
        normal_false=normal_false if normal_s is not None else None,
        false_per_normal_hour=_ratio(3600 * normal_false, normal_s),
        negative_s=negative_s,
        false_per_negative_hour=_ratio(3600 * status["false"], negative_s),
        tp=tp,
        fp=fp,
        tn=tn,
        fn=fn,
        unknown=frames["unknown"],
        unanswered_labels=frames["unanswered"],
        frame_precision=_ratio(tp, tp + fp),
        frame_recall=_ratio(tp, tp + fn),
        frame_f1=_ratio(2 * tp, 2 * tp + fp + fn) if tp + fn else None,
        false_positive_rate=_ratio(fp, fp + tn),
        accuracy=_ratio(tp + tn, total),
    )


def _average_precision(values):
    """Step integral with tied scores grouped, undefined without both polarities."""
    n = sum(y for _, y in values)
    if n in (0, len(values)):
        return None
    pos = previous = 0
    result = 0.0
    ordered = sorted(values, reverse=True)
    for i, (score, y) in enumerate(ordered, 1):
        pos += y
        if i == len(ordered) or score != ordered[i][0]:
            result += (pos - previous) * pos / i
            previous = pos
    return result / n


def summarize(record, rows, reference=None):
    """Grade one finished recording or path after the last inference call."""
    if reference is None:
        reference = (
            route_reference(record, rows)
            if record.get("group") == "map"
            else locked_reference(record)
        )
    reviewed = reference is not None
    ref = reference or dict(scope=[], events=[])
    if reviewed and ref.get("sha256") != record.get("sha256"):
        raise ValueError("Reference belongs to different media")
    end = record["duration_s"]
    mode = rows[0].get("mode") if rows else None
    if rows and rows[0].get("model_id") == "ladi":
        mode = "ladi"
    predictions = [_prediction(r) for r in rows]
    available = {k for r in rows for k in r.get("scores") or {} if k in TASKS}
    events = _events(ref, mode, available)
    scope = ref["scope"]
    full_review = set(TASKS).issubset(scope)
    normal_s = 0.0 if full_review else None
    counts = {k: Counter() for k in TASKS}
    negative = {k: 0.0 if k in scope else None for k in TASKS}
    probs = {k: [] for k in TASKS}
    # Do not extrapolate normal exposure beyond a human- or AI-reviewed boundary.
    spans = (ref.get("normal") or []) + (ref.get("reviewed_intervals") or [])
    transitions = {
        k: sorted(
            {
                t
                for pair in spans
                + [
                    pair
                    for e in ref["events"]
                    if e["label"] == k
                    for pair in e["clear"] + e.get("uncertain", [])
                ]
                for t in pair
            }
        )
        for k in scope
    }

    def until_change(k, t, duration):
        if ref.get("point_review"):
            return 0.0
        changes = transitions[k]
        pos = bisect_right(changes, t)
        return min(duration, changes[pos] - t) if pos < len(changes) else duration

    alerts = []
    for i, (row, pred) in enumerate(zip(rows, predictions, strict=True)):
        t = row["time_s"]
        if (
            not math.isfinite(t)
            or not 0 <= t <= end + EPS
            or (i and t <= rows[i - 1]["time_s"])
        ):
            raise ValueError(
                "Require strictly increasing in-range presentation timestamps"
            )
        stop = rows[i + 1]["time_s"] if i + 1 < len(rows) else end
        duration = max(
            0.0, min(1.05, min(stop, row.get("observation_end_s", end), end) - t)
        )
        if pred is None:
            duration = 0.0
        clear, truth, normal = _truth(ref, t)
        if normal:
            normal_s += min(until_change(k, t, duration) for k in scope)
        for j, event in enumerate(events):
            source = ref["events"][j]
            if (
                event["first_input_sample_s"] is None
                and event["first_input_s"] is not None
            ):
                if (
                    _contains(source.get("crop"), t)
                    if mode in ("center", "smooth")
                    else j in clear
                ):
                    event["first_input_sample_s"] = t
            if (
                j in clear
                and pred
                and event["category"] in pred
                and event["prediction_s"] is None
            ):
                event["prediction_s"] = t
        for k in TASKS:
            y = truth.get(k)
            if y == 0:
                negative[k] += until_change(k, t, duration)
            if y is None:
                counts[k]["unknown"] += 1
            elif pred is None or k not in row["scores"]:
                counts[k]["unanswered"] += 1
            else:
                counts[k][("tn", "fp", "fn", "tp")[2 * y + int(k in pred)]] += 1
                probs[k].append((row["scores"][k], y))
        for a in row.get("alerts", []):
            alerts.append(_grade(a, t, end, clear, truth, normal, events))
    per_category = {}
    for k in TASKS:
        stats = _rates(
            [e for e in events if e["category"] == k],
            [a for a in alerts if a["label"] == k],
            counts[k],
            normal_s,
            negative[k],
            k in scope,
        )
        stats.update(
            average_precision=_average_precision(probs[k]),
            supported=k in available,
            reviewed=k in scope,
        )
        per_category[k] = stats
    totals = _rates(
        events,
        alerts,
        sum(counts.values(), Counter()),
        normal_s,
        sum(v for v in negative.values() if v is not None) if reviewed else None,
        reviewed,
    )
    f1 = [v["frame_f1"] for v in per_category.values() if v["frame_f1"] is not None]
    totals.update(
        macro_f1=mean(f1) if len(f1) == len(TASKS) else None,
        supported_frame_f1=mean(f1) if f1 else None,
        positive_categories=len(f1),
        review_flags=sum(len(r.get("review_flags") or []) for r in rows),
    )
    return dict(
        reviewed=reviewed,
        annotation_source=ref.get("annotation_source"),
        reviewed_samples=ref.get("reviewed_samples"),
        review_sha256=ref.get("lock"),
        scope=scope,
        split=ref.get("split"),
        events=events,
        alerts=alerts,
        totals=totals,
        per_category=per_category,
        performance=_performance(rows, predictions, alerts, end),
    )


def _csv_cell(value):
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(
            value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        )
    if isinstance(value, str) and (
        value.lstrip().startswith(("=", "+", "-", "@"))
        or value.startswith(("\t", "\r", "\n"))
    ):
        return "'" + value
    return value


def _export_rows(experiment):
    """Long-form sections so zero observations, zero alerts and missed events survive."""
    record = experiment.get("record") or {}
    for key, model in experiment["models"].items():
        base = dict(
            model_id=key,
            recording_id=record.get(
                "recording_id", record.get("id", record.get("code"))
            ),
            recording_code=record.get("code"),
            recording_sha256=record.get("sha256"),
            duration_s=record.get("duration_s"),
            run_status=model.get("status"),
            run_error=model.get("error"),
        )
        report = model.get("summary")
        if report:
            base.update(
                annotation_source=report["annotation_source"],
                review_sha256=report["review_sha256"],
                reviewed=report["reviewed"],
                reviewed_samples=report.get("reviewed_samples"),
                scope=report["scope"],
                split=report["split"],
            )
            yield dict(
                **base, section="summary", **report["totals"], **report["performance"]
            )
            for label, values in report["per_category"].items():
                yield dict(base, section="category", category=label, **values)
            for event in report["events"]:
                values = event.copy()
                values["event_id"] = values.pop("id")
                yield dict(base, section="event", **values)
            for alert in report["alerts"]:
                values = alert.copy()
                values["alert_id"] = values.pop("id", None)
                values["category"] = values.pop("label")
                yield dict(base, section="alert", **values)
        else:
            yield dict(base, section="run")
        for i, row in enumerate(model["rows"]):
            selected = {
                k: row.get(k)
                for k in (
                    "time_s",
                    "frame",
                    "shot",
                    "utc",
                    "source_sha256",
                    "sha256",
                    "mode",
                    "preprocessing",
                    "winner",
                    "positive",
                    "review_flags",
                    "inference_ms",
                    "processing_ms",
                    "wall_ms",
                    "error",
                    "status",
                    "alerts",
                    "selected",
                    "support",
                    "thresholds",
                )
            }
            selected["model_sha256"] = selected.pop("sha256")
            selected["sample_index"] = i
            selected["input_sha256"] = [
                item.get("input_sha256") for item in row.get("raw") or []
            ]
            selected.update(
                {
                    "score_" + k: (row.get("scores") or {}).get(k)
                    for k in (*TASKS, "normal")
                }
            )
            selected.update(
                {
                    k: (row.get("geo") or {}).get(k)
                    for k in (
                        "latitude",
                        "longitude",
                        "strategy",
                        "seed",
                        "coverage",
                        "ai_coverage",
                        "distance_m",
                        "revisits",
                        "repeated_edges",
                        "information_gain_bits",
                        "decision",
                        "reason",
                    )
                }
            )
            yield dict(base, section="observation", **selected)


def csv_export(experiment):
    """Serialize only provided rows and already-revealed summaries, with no review lookup."""
    columns = dict.fromkeys(k for row in _export_rows(experiment) for k in row)
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=list(columns), lineterminator="\r\n")
    writer.writeheader()
    for row in _export_rows(experiment):
        writer.writerow({k: _csv_cell(v) for k, v in row.items()})
    return out.getvalue()
