"""Seal blinded references or score footage strictly after that operation. Never consult source titles in matching."""

import argparse, csv, json
from datetime import datetime, timezone
from pathlib import Path
from flight_lab.core import read, save, ROOT, ASSETS, TIME_RULE, model
from flight_lab.model import sha256_file
from flight_lab.media import analyze, describe
from flight_lab.study import AI

DATA = ASSETS / "research"
PROTOCOL = ROOT / "research" / "patrol-protocol.md"
RECEIPT = ROOT / "protocols" / "patrol-lock.json"
KEYS = ["P01", "P02", "P03", "P04"]
COMPOSITE = [
    "normal",
    "P02",
    "P04",
    "flooded_areas",
    "traffic_incident",
    "collapsed_building",
    "fire",
]
ORDER = [
    *KEYS,
    "normal",
    "fire",
    "traffic_incident",
    "collapsed_building",
    "flooded_areas",
]


def now():
    return datetime.now(timezone.utc).isoformat()


def source(key):
    return (DATA if key in KEYS else ASSETS / "video") / (key + ".mp4")


def intervals(event, kind="clear"):
    return {i for start, end in event[kind] for i in range(start, end + 1)}


def marked(event, i, kind="clear"):
    return any(a <= i <= b for a, b in event[kind])


def review(folder, name, role, rec):
    file = folder / name / (role + ".json")
    if file.stat().st_mode & 0o222:
        raise ValueError("Not sealed " + name)
    x = read(file)
    if (
        x["annotation_source"] != AI
        or x["code"] != name
        or x["frames"] != rec["frames"]
        or not x["notes"]
    ):
        raise ValueError("Bad annotation")
    for m in x["events"]:
        if not m["evidence"] or intervals(m) & intervals(m, "uncertain"):
            raise ValueError("Invalid evidence")
        for a, b in m["clear"] + m["uncertain"]:
            if not 0 <= a <= b < rec["frames"]:
                raise ValueError("Invalid PTS")
    return dict(**x, sha256=sha256_file(file))


def exclusive(file, obj):
    with file.open("x") as out:
        json.dump(obj, out, ensure_ascii=False, indent=2, allow_nan=False)
    file.chmod(0o444)


def seal(folder):
    groups = {}
    for name, rec in read(folder / "key.json").items():
        k = Path(rec["path"]).stem
        if k not in ORDER or sha256_file(source(k)) != rec["sha256"]:
            raise ValueError("Source mismatch")
        group = groups.setdefault(k, {"source_sha256": rec["sha256"]})
        group[rec["channel"]] = review(folder, name, "A", rec)
        if k in KEYS and rec["channel"] == "original":
            group["independent"] = review(folder, name, "B", rec)
    assert sorted(groups) == sorted(ORDER) and all(
        "original" in x and "crop" in x for x in groups.values()
    )
    lock = dict(
        annotation_source=AI,
        protocol=sha256_file(PROTOCOL),
        locked_utc=now(),
        reviews=groups,
        linking="Match event categories within source. P02 fallen tower is original 2 and crop 3 by visual identity. Crop reviewer calls this collapse. Keep original category other and preserve the disagreement.",
        order=ORDER,
        composite=COMPOSITE,
        timing=TIME_RULE,
    )
    file = DATA / "blind-lock.json"
    exclusive(file, lock)
    exclusive(
        RECEIPT,
        dict(
            locked_utc=lock["locked_utc"],
            annotation_source=AI,
            sha256=sha256_file(file),
            protocol=lock["protocol"],
        ),
    )
    print(read(RECEIPT))


def agreement(review):
    out = {}
    for k in KEYS:

        def marks(role):
            return {
                (m["category"], i)
                for m in review[k][role]["events"]
                for i in intervals(m)
            }

        a, b = marks("original"), marks("independent")
        labels = sorted(set(t for t, i in a | b))
        out[k] = dict(
            hits=len(a & b),
            union=len(a | b),
            jaccard=len(a & b) / len(a | b) if a | b else None,
            by_category={},
        )
        for label in labels:
            aa, bb = ({i for t, i in s if t == label} for s in [a, b])
            out[k]["by_category"][label] = dict(
                jaccard=len(aa & bb) / len(aa | bb),
                onset_difference_s=abs(min(aa) - min(bb)) / 24 if aa and bb else None,
            )
    return out


def score_one(key, review, samples):
    original = review["original"]["events"]
    crop = review["crop"]["events"]
    entries = []
    for m in original:
        if not m["clear"]:
            continue
        candidate = next(
            (x for x in crop if x["category"] == m["category"] and x["clear"]), None
        )
        if key == "P02" and m["id"] == "2":
            candidate = next(x for x in crop if x["id"] == "3")
        if candidate:
            crop = [v for v in crop if v is not candidate]
        entries.append(
            dict(
                id=key + "-" + m["id"],
                category=m["category"],
                clear=m["clear"],
                uncertain=m["uncertain"],
                evidence=m["evidence"],
                crop_clear=candidate["clear"] if candidate else [],
                crop_evidence=candidate["evidence"] if candidate else None,
                first=m["clear"][0][0] / 24,
                last=m["clear"][-1][1] / 24,
                crop=candidate["clear"][0][0] / 24 if candidate else None,
                prediction=None,
                confirmed=None,
                alert=None,
                delay=None,
                crop_to_alert=None,
            )
        )
    occupied = set().union(
        *(intervals(m) | intervals(m, "uncertain") for m in original)
    )
    normal = (review["original"]["frames"] - len(occupied)) / 24
    alerts = []
    for s in samples:
        i = s["frame"]
        eligible = [m for m in entries if marked(m, i)]
        uncertain = [m for m in original if marked(m, i, "uncertain")]
        s["reference"] = [m["id"] for m in eligible]
        s["uncertain"] = [m["category"] for m in uncertain]
        candidates = [m for m in eligible if m["category"] == s["winner"]]
        if candidates and s["delivered"] and candidates[0]["prediction"] is None:
            candidates[0]["prediction"] = s["available_s"]
        if not s["alert"]:
            continue
        fresh = next((m for m in candidates if m["alert"] is None), None)
        if fresh:
            status = "correct"
            fresh["confirmed"] = s["available_s"]
            fresh["alert"] = s["alert"]["delivered_s"]
            fresh["delay"] = fresh["alert"] - fresh["first"]
            if fresh["crop"] is not None:
                fresh["crop_to_alert"] = fresh["alert"] - fresh["crop"]
        elif candidates:
            status = "duplicate"
        elif (uncertain and not eligible) or s["winner"] in s["uncertain"]:
            status = "uncertain"
        else:
            status = "false"
        s["alert"].update(
            status=status,
            id=fresh["id"] if fresh else candidates[0]["id"] if candidates else None,
            normal=i not in occupied,
        )
        alerts.append(s["alert"])
    return dict(
        events=entries,
        alerts=alerts,
        normal_seconds=normal,
        normal_false=sum(a["normal"] for a in alerts),
        uncertain=any(m["uncertain"] for m in original),
        annotation_source=AI,
    )


def summary(flights):
    events = [e for f in flights for e in f["events"]]
    minutes = sum(f["normal_seconds"] for f in flights) / 60
    false = sum(f["normal_false"] for f in flights)
    alerts = [a for f in flights for a in f["alerts"]]
    detected = [e for e in events if e["alert"] is not None]
    return dict(
        flights=len(flights),
        controls=sum(not r["events"] and not r["uncertain"] for r in flights),
        controls_with_alarms=sum(
            bool(r["alerts"]) for r in flights if not r["events"] and not r["uncertain"]
        ),
        incidents=len(events),
        found=len(detected),
        misses=len(events) - len(detected),
        within30=sum(0 <= e["delay"] <= 30 for e in detected),
        duplicates=sum(a["status"] == "duplicate" for a in alerts),
        false=sum(a["status"] == "false" for a in alerts),
        uncertain_alerts=sum(a["status"] == "uncertain" for a in alerts),
        normal_minutes=minutes,
        normal_false=false,
        false_per_minute=false / minutes if minutes else None,
    )


def score():
    path = DATA / "blind-lock.json"
    receipt = read(RECEIPT)
    if sha256_file(path) != receipt["sha256"] or receipt["protocol"] != sha256_file(
        PROTOCOL
    ):
        raise ValueError("Different sealed marks")
    marks = read(path)
    review = marks["reviews"]
    start = now()
    if start <= marks["locked_utc"]:
        raise ValueError("Marks must precede inference")
    if (DATA / "patrol.json").exists():
        raise FileExistsError("Keep earlier results")
    traces = {}
    specs = {s["id"]: s for s in read(ROOT / "protocols" / "library.json")}
    info = {}
    for k in ORDER:
        spec = read(DATA / (k + ".json")) if k in KEYS else specs[k]
        f = source(k)
        meta = describe(f)
        if (
            spec["sha256"] != meta["sha256"]
            or meta["sha256"] != review[k]["source_sha256"]
        ):
            raise ValueError("Changed footage")
        raw = analyze(f, spec, DATA / "crops" / k if k in KEYS else None)
        flight = score_one(k, review[k], raw["samples"])
        traces[k] = dict(
            **flight,
            samples=raw["samples"],
            wall_ms=raw["wall_processing_ms"],
            spec=spec,
        )
        rows = []
        for s in raw["samples"]:
            rows.append(
                {
                    key: v
                    if key != "alert" or not v
                    else {
                        a: b
                        for a, b in v.items()
                        if a not in {"status", "id", "normal"}
                    }
                    for key, v in s.items()
                    if key not in {"reference", "uncertain"}
                }
            )
        info[k] = dict(**meta, id=k, samples=rows)
        print(k, len(rows), len(flight["events"]), len(flight["alerts"]), flush=True)
    pairs = agreement(review)
    result = dict(
        annotation_source=AI,
        receipt=receipt,
        scoring_started_utc=start,
        model=model().info,
        timing=TIME_RULE,
        agreement=pairs,
        flights=traces,
        summary={
            k: summary([traces[i] for i in v])
            for k, v in [("new", KEYS), ("composite", COMPOSITE), ("legacy", ORDER[4:])]
        },
    )
    save(
        DATA / "patrol-index.json",
        dict(annotation_source=AI, flights=info, composite=COMPOSITE, order=ORDER),
    )
    save(
        DATA / "agreement.json", dict(annotation_source=AI, source_frame_category=pairs)
    )
    with (DATA / "patrol.csv").open("x") as f:
        w = csv.writer(f)
        w.writerow(
            "annotation_source clip incident label first_frame_s last_frame_s first_crop_s first_prediction_s confirmation_s delivered_s delay_s crop_to_alert_s outcome false_alerts normal_seconds".split()
        )
        for k, r in traces.items():
            for idx, e in enumerate(r["events"] or [{}]):
                w.writerow(
                    [
                        AI,
                        k,
                        e.get("id"),
                        e.get("category"),
                        *[
                            e.get(q)
                            for q in (
                                "first",
                                "last",
                                "crop",
                                "prediction",
                                "confirmed",
                                "alert",
                                "delay",
                                "crop_to_alert",
                            )
                        ],
                        "uncertain"
                        if not e and r["uncertain"]
                        else "control"
                        if not e
                        else "miss"
                        if e["alert"] is None
                        else "detected",
                        sum(a["status"] == "false" for a in r["alerts"])
                        if idx == 0
                        else None,
                        r["normal_seconds"] if idx == 0 else None,
                    ]
                )
    exclusive(DATA / "patrol.json", result)
    print(result["summary"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--seal", type=Path)
    p.add_argument("--score", action="store_true")
    args = p.parse_args()
    if bool(args.seal) == bool(args.score):
        p.error("Select a single operation")
    if args.seal:
        seal(args.seal)
    else:
        score()
