"""Post-flight evaluator. No reference data is available to observation or routing code."""

from fractions import Fraction
from functools import lru_cache
from statistics import mean
from .core import read, ROOT, ASSETS, BUILD, LABELS
from .model import sha256_file


@lru_cache
def references():
    path = ASSETS / "research/blind-lock.json"
    lock = read(ROOT / "protocols/patrol-lock.json")
    if sha256_file(path) != lock["sha256"]:
        raise ValueError("Invalid review lock")
    records = read(path)["reviews"]
    result = {}
    for k, r in records.items():
        events = []
        for e in r["original"]["events"]:
            crop = next(
                (
                    i
                    for i in r["crop"]["events"]
                    if i["category"] == e["category"] and i["clear"]
                ),
                None,
            )
            if k == "P02" and e["id"] == "2":
                crop = next(i for i in r["crop"]["events"] if i["id"] == "3")
            events.append(
                dict(
                    label=e["category"],
                    id=e["id"],
                    clear=e["clear"],
                    uncertain=e["uncertain"],
                    crop=crop["clear"] if crop else [],
                )
            )
        result[k] = dict(
            events=events, sha256=r["source_sha256"], lock=lock["sha256"], fps=24
        )
    path = BUILD / "study-results.json"
    study = read(ROOT / "protocols/study-result.json")
    if sha256_file(path) != study["sha256"]:
        raise ValueError("Invalid study archive")
    x = read(path)
    for c in x["protocol"]["clips"]:
        marks = x["review"]["annotations"][c["id"]]
        events = (
            [
                dict(
                    label="flooded_areas",
                    id="1",
                    clear=marks["original"],
                    uncertain=[],
                    crop=marks["crop"],
                )
            ]
            if marks["original"]
            else []
        )
        result["study-" + c["id"]] = dict(
            events=events,
            sha256=c["sha256"],
            lock=study["review_sha256"],
            fps=24,
            scope="Flood-only reference",
        )
    # Only exact verified media may inherit an annotation. Optional recordings
    # can be absent on smaller installations.
    from .recordings import _timeline, path_for, catalog

    supplement = read(ROOT / "protocols/visibility.json")
    for record in catalog():
        key = record["id"]
        if not record["available"] or key not in supplement["sources"]:
            continue
        marks = supplement["sources"][key]
        full, crop = marks["full"], marks["crop"]
        if record["sha256"] != marks["sha256"] or any(
            part["inspected_frames"] != record["frames"] for part in (full, crop)
        ):
            raise ValueError("Visibility reference differs from registered footage")
        stamps = _timeline(path_for(key), record["frames"])
        events = []
        if full["clear"] or full["uncertain"]:
            events.append(
                dict(
                    label="flooded_areas",
                    id="1",
                    clear=full["clear"],
                    uncertain=full["uncertain"],
                    crop=crop["clear"],
                )
            )
        result[key] = dict(
            events=events,
            sha256=marks["sha256"],
            lock=supplement["review_sha256"],
            fps=float(Fraction(record["average_rate"])),
            pts=[
                float((stamp - stamps[0]) * Fraction(record["time_base"]))
                for stamp in stamps
            ],
            scope=supplement["scope"],
            intervals={"source": full, "center": crop},
        )
    return result


def ratio(a, b):
    return a / b if b else None


def within(i, intervals):
    return any(lo <= i <= hi for lo, hi in intervals)


def assess(record, rows, *, refs=None):
    """Join only after playback. Require the alert's confirming image to show the event."""
    ref = (references() if refs is None else refs).get(record["id"])
    if not ref:
        return dict(
            reviewed=False,
            reason="No sealed visibility marks. Predictions remain unscored.",
        )
    if record["sha256"] != ref["sha256"]:
        raise ValueError("Reference and media differ")
    events = ref["events"]
    limited = bool(ref.get("scope"))
    fps = ref["fps"]

    def time(i):
        return ref["pts"][i] if "pts" in ref else i / fps

    labeled = [e for e in events if e["clear"]]
    results = [
        dict(
            id=e["id"],
            category=e["label"],
            supported=e["label"] in LABELS,
            first_source_s=time(e["clear"][0][0]),
            last_source_s=time(e["clear"][-1][-1]),
            first_center_s=time(e["crop"][0][0]) if e["crop"] else None,
            last_center_s=time(e["crop"][-1][-1]) if e["crop"] else None,
            first_input_s=time(e["clear"][0][0])
            if rows[0]["mode"] in ("full", "multi", "tiles")
            else time(e["crop"][0][0])
            if e["crop"] and rows[0]["mode"] in ("center", "smooth")
            else None,
            prediction_s=None,
            confirmed_s=None,
            delivery_s=None,
            delay_s=None,
        )
        for e in labeled
    ]
    counts = dict(tp=0, tn=0, fp=0, fn=0, uncertain=0)
    alerts = []
    for row in rows:
        i = row["frame"]
        truth = [j for j, e in enumerate(labeled) if within(i, e["clear"])]
        unsure = {e["label"] for e in events if within(i, e["uncertain"])}
        top = row["winner"]
        if limited and top != "flooded_areas":
            top = "normal"
        for j in truth:
            if labeled[j]["label"] == top and results[j]["prediction_s"] is None:
                results[j]["prediction_s"] = row["time_s"]
        if truth:
            counts[
                "tp" if any(labeled[j]["label"] == top for j in truth) else "fn"
            ] += 1
        elif unsure:
            counts["uncertain"] += 1
        else:
            counts["tn" if top == "normal" else "fp"] += 1
        for a in row["alerts"]:
            candidates = [j for j in truth if labeled[j]["label"] == a["label"]]
            match = next(
                (j for j in candidates if results[j]["delivery_s"] is None), None
            )
            if a["delivered_s"] is None:
                status = "late"
            elif limited and a["label"] != "flooded_areas":
                status = "out of scope"
            elif match is not None:
                event = results[match]
                event.update(
                    delivery_s=a["delivered_s"],
                    confirmed_s=a["confirmed_s"],
                    delay_s=a["delivered_s"] - event["first_source_s"],
                )
                status = "correct"
            elif candidates:
                status = "duplicate"
            elif a["label"] in unsure or (not truth and unsure):
                status = "uncertain"
            else:
                status = "false"
            alerts.append(dict(**a, status=status, normal=not truth and not unsure))
    occupied = set()
    for e in events:
        for lo, hi in e["clear"] + e["uncertain"]:
            occupied.update(range(lo, hi + 1))
    if "pts" in ref:
        ends = ref["pts"][1:] + [record["duration_s"]]
        normal_s = sum(
            b - a for i, (a, b) in enumerate(zip(ref["pts"], ends)) if i not in occupied
        )
    else:
        normal_s = (
            max(
                0,
                record.get("frames", round(record["duration_s"] * fps)) - len(occupied),
            )
            / fps
        )
    false = sum(a["status"] == "false" and a["normal"] for a in alerts)
    return dict(
        reviewed=True,
        annotation_source="blinded AI visual review",
        review_sha256=ref["lock"],
        scope=ref.get("scope", "All reviewed events"),
        intervals=ref.get("intervals"),
        events=results,
        alerts=alerts,
        samples=counts,
        normal_seconds=normal_s,
        normal_false=false,
        normal_false_per_minute=ratio(60 * false, normal_s),
        hits=sum(r["delivery_s"] is not None for r in results),
        misses=sum(r["delivery_s"] is None for r in results),
    )


def aggregate(flights):
    events = [e for f in flights for e in f["events"]]
    alerts = [a for f in flights for a in f["alerts"]]
    hit = sum(e["delivery_s"] is not None for e in events)
    fast = sum(e["delay_s"] is not None and e["delay_s"] <= 30 for e in events)
    false = sum(a["status"] == "false" for a in alerts)
    duplicates = sum(a["status"] == "duplicate" for a in alerts)
    normal = sum(f["normal_seconds"] for f in flights)
    counts = {
        k: sum(f["samples"][k] for f in flights)
        for k in ["tp", "tn", "fp", "fn", "uncertain"]
    }
    tp, tn, fp, fn = [counts[k] for k in ("tp", "tn", "fp", "fn")]
    return dict(
        events=len(events),
        hits=hit,
        misses=len(events) - hit,
        within_30s=fast,
        search_success=ratio(hit, len(events)),
        timely_fraction=ratio(fast, len(events)),
        false_alerts=false,
        duplicates=duplicates,
        normal_s=normal,
        false_per_normal_minute=ratio(
            60 * sum(f["normal_false"] for f in flights), normal
        ),
        precision=ratio(hit, hit + false + duplicates),
        recall=ratio(hit, len(events)),
        f1=ratio(2 * hit, len(events) + hit + false + duplicates),
        sample_counts=counts,
        sample_accuracy=ratio(tp + tn, tp + tn + fp + fn),
        sample_false_positive_rate=ratio(fp, tn + fp),
        mean_delay_among_hits_s=mean(
            e["delay_s"] for e in events if e["delay_s"] is not None
        )
        if hit
        else None,
    )
