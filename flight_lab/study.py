"""Scoring is only reachable after a person has committed a complete blind review."""

from datetime import datetime, timezone
from threading import Lock
from pydantic import BaseModel, ConfigDict, StrictInt
from .core import ROOT, MODEL, TIME_RULE, read, digest, save
from .media import source, analyze, FPS
import argparse

FROZEN = ROOT / "protocols" / "study.json"
LOCK = Lock()


class Marks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    original: list[tuple[StrictInt, StrictInt]]
    crop: list[tuple[StrictInt, StrictInt]]


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    protocol_sha256: str
    annotations: dict[str, Marks]
    reviewed_blind: bool


def frozen():
    data = FROZEN.read_bytes()
    spec = read(FROZEN)
    if spec["model"] != MODEL or spec["timing"] != TIME_RULE:
        raise ValueError("Study contract drift")
    return spec, digest(data)


def validate(sub, spec, identity):
    if sub.protocol_sha256 != identity or not sub.reviewed_blind:
        raise ValueError("Review must be completed blind against this frozen study")
    if set(sub.annotations) != {c["id"] for c in spec["clips"]}:
        raise ValueError("Review every flight")
    for c in spec["clips"]:
        for intervals in sub.annotations[c["id"]].model_dump().values():
            prev = -1
            for a, b in intervals:
                if not prev < a <= b < c["frames"]:
                    raise ValueError(
                        "Use disjoint, ordered frame intervals inside each clip"
                    )
                prev = b


def grade(spec, sub, traces):
    rows = []
    for clip, trace in zip(spec["clips"], traces, strict=True):
        marks = sub.annotations[clip["id"]]
        is_flood = clip["label"] == "flooded_areas"
        first = lambda r: r[0][0] / FPS if r else None
        a, b = first(marks.original), first(marks.crop)
        c = None
        for sample in trace["samples"]:
            alert = sample["alert"]
            if not alert:
                continue
            visible = any(l <= sample["frame"] <= r for l, r in marks.original)
            correct = is_flood and visible and alert["label"] == "flooded_areas"
            alert.update(
                correct=correct,
                source_visible=visible,
                early=is_flood and a is not None and sample["capture_s"] < a,
                wrong_class=is_flood and alert["label"] != "flooded_areas",
            )
            if correct and c is None:
                c = alert["delivered_s"]
        trace["alerts"] = [s["alert"] for s in trace["samples"] if s["alert"]]
        delay = lambda x, y: None if x is None or y is None else round(x - y, 9)
        rows.append(
            dict(
                id=clip["id"],
                label=clip["label"],
                duration_s=clip["duration_s"],
                A=a,
                B=b,
                C=c,
                crop_delay_s=delay(b, a),
                confirmation_delay_s=delay(c, b),
                total_delay_s=delay(c, a),
                miss=is_flood and c is None,
                never_in_crop=is_flood and b is None,
                visible_crop_miss=is_flood and b is not None and c is None,
                false_alerts=sum(not e["correct"] for e in trace["alerts"]),
                alert_count=len(trace["alerts"]),
            )
        )
    cases = [r for r in rows if r["label"] == "flooded_areas"]
    controls = [r for r in rows if r["label"] == "normal"]
    mins = sum(r["duration_s"] for r in controls) / 60
    fa = sum(r["false_alerts"] for r in controls)
    return dict(
        evaluated_flights=len(rows),
        flood_flights=len(cases),
        correctly_alerted_flights=sum(r["C"] is not None for r in cases),
        confirmed_alerts=sum(r["alert_count"] for r in rows),
        correct_alerts=sum(r["alert_count"] - r["false_alerts"] for r in cases),
        misses=sum(r["miss"] for r in cases),
        never_in_crop=sum(r["never_in_crop"] for r in cases),
        never_in_crop_misses=sum(r["miss"] and r["never_in_crop"] for r in cases),
        visible_crop_misses=sum(r["visible_crop_miss"] for r in cases),
        normal_minutes=mins,
        normal_false_alerts=fa,
        normal_false_alerts_per_minute=fa / mins if mins else None,
        flights=rows,
    )


def evaluate(sub):
    spec, identity = frozen()
    validate(sub, spec, identity)
    locked = sub.model_dump(mode="json")
    timestamp = datetime.now(timezone.utc).isoformat()
    with LOCK:
        traces = [analyze(source(c["id"], True), c) for c in spec["clips"]]
    return dict(
        protocol=spec,
        review=locked,
        locked_utc=timestamp,
        results=grade(spec, sub, traces),
        traces=traces,
    )


if __name__ == "__main__":
    from pathlib import Path

    parser = argparse.ArgumentParser()
    parser.add_argument("annotations", type=Path)
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    save(args.results, evaluate(Submission.model_validate(read(args.annotations))))
