"""Validate locked visual evidence before scoring either flight."""

from datetime import datetime, timezone
from threading import Lock
from typing import Literal
from time import perf_counter
import json
from pydantic import BaseModel, ConfigDict, StrictInt, StrictBool, Field
from .core import ROOT, MODEL, TIME_RULE, read, digest, save
from .media import source, analyze, FPS
import argparse

FROZEN = ROOT / "protocols" / "study.json"
LOCK = Lock()
AI = "blinded AI visual review"
HUMAN = "blinded human visual review"
AMENDMENT = ROOT / "protocols" / "review-amendment.md"
SHA = r"^[0-9a-f]{64}$"
Interval = tuple[StrictInt, StrictInt]


class VisualEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sequence: str
    source_sha256: str = Field(pattern=SHA)
    decoded_rgb_sha256: str = Field(pattern=SHA)
    frames_reviewed: StrictInt
    native_checks: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    uncertain: list[Interval] = Field(default_factory=list)
    uncertainty_reason: str = ""


class Seal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    locked_utc: datetime
    amendment_sha256: str = Field(pattern=SHA)
    evidence: dict[str, dict[Literal["original", "crop"], VisualEvidence]]


class Marks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    original: list[tuple[StrictInt, StrictInt]]
    crop: list[tuple[StrictInt, StrictInt]]


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    protocol_sha256: str
    annotations: dict[str, Marks]
    reviewed_blind: StrictBool
    annotation_source: Literal[
        "blinded AI visual review", "blinded human visual review"
    ]
    seal: Seal | None = None


def frozen():
    data = FROZEN.read_bytes()
    spec = read(FROZEN)
    if spec["model"] != MODEL or spec["timing"] != TIME_RULE:
        raise ValueError("Study contract drift")
    return spec, digest(data)


def validate_bounds(intervals, frames):
    prev = -1
    for a, b in intervals:
        if not prev < a <= b < frames:
            raise ValueError("Use disjoint, ordered frame intervals inside each clip")
        prev = b


def validate(sub, spec, identity):
    if sub.protocol_sha256 != identity or not sub.reviewed_blind:
        raise ValueError("Review must be completed blind against this frozen study")
    if set(sub.annotations) != {c["id"] for c in spec["clips"]}:
        raise ValueError("Review every flight")
    seal = sub.seal
    if (sub.annotation_source == AI) != (seal is not None):
        raise ValueError("AI review requires a separate, complete evidence seal")
    if seal and (
        set(seal.evidence) != set(sub.annotations)
        or seal.amendment_sha256 != digest(AMENDMENT.read_bytes())
        or seal.locked_utc.tzinfo is None
        or not datetime.fromisoformat(spec["locked_utc"])
        <= seal.locked_utc
        <= datetime.now(timezone.utc)
    ):
        raise ValueError("Invalid scope, amendment or lock time")
    seen = set()
    for c in spec["clips"]:
        key = c["id"]
        channels = sub.annotations[key].model_dump()
        if seal and set(seal.evidence[key]) != set(channels):
            raise ValueError("Provide evidence for both views")
        for mode, intervals in channels.items():
            validate_bounds(intervals, c["frames"])
            if seal:
                info = seal.evidence[key][mode]
                if (
                    info.source_sha256 != c["sha256"]
                    or info.frames_reviewed != c["frames"]
                    or info.sequence in seen
                ):
                    raise ValueError("Incomplete or mismatched visual review")
                seen.add(info.sequence)
                validate_bounds(info.uncertain, c["frames"])
                validate_bounds(sorted(intervals + info.uncertain), c["frames"])
                if info.uncertain and not info.uncertainty_reason.strip():
                    raise ValueError("Explain uncertainty")


def grade(spec, sub, traces):
    rows = []
    for clip, trace in zip(spec["clips"], traces, strict=True):
        marks = sub.annotations[clip["id"]]
        is_flood = clip["label"] == "flooded_areas"

        def first(r):
            return r[0][0] / FPS if r else None

        a, b = first(marks.original), first(marks.crop)
        evidence = sub.seal.evidence[clip["id"]] if sub.seal else {}

        def state(mode):
            if getattr(marks, mode):
                return "visible"
            if mode in evidence and evidence[mode].uncertain:
                return "uncertain"
            return "never visible"

        src, crop = state("original"), state("crop")

        def intervals(ranges):
            return [
                dict(first_frame=lo, last_frame=hi, first_s=lo / FPS, last_s=hi / FPS)
                for lo, hi in ranges
            ]

        def status_at(mode, frame):
            if any(lo <= frame <= hi for lo, hi in getattr(marks, mode)):
                return "visible"
            if mode in evidence and any(
                lo <= frame <= hi for lo, hi in evidence[mode].uncertain
            ):
                return "uncertain"
            return "absent"

        c = None
        for sample in trace["samples"]:
            for mode in ("original", "crop"):
                sample[mode + "_visibility"] = status_at(mode, sample["frame"])
            alert = sample["alert"]
            if not alert:
                continue
            visible = sample["original_visibility"] == "visible"
            correct = is_flood and visible and alert["label"] == "flooded_areas"
            alert.update(
                correct=correct,
                source_uncertain=sample["original_visibility"] == "uncertain",
                crop_visible=sample["crop_visibility"] == "visible",
                source_visible=visible,
                early=is_flood and a is not None and sample["capture_s"] < a,
                wrong_class=is_flood and alert["label"] != "flooded_areas",
            )
            if correct and c is None:
                c = alert["delivered_s"]
        trace["alerts"] = [s["alert"] for s in trace["samples"] if s["alert"]]

        def delay(x, y):
            return None if x is None or y is None else round(x - y, 9)

        rows.append(
            dict(
                id=clip["id"],
                label=clip["label"],
                duration_s=clip["duration_s"],
                annotation_source=sub.annotation_source,
                original_intervals=intervals(marks.original),
                crop_intervals=intervals(marks.crop),
                uncertain_intervals={
                    mode: intervals(info.uncertain)
                    for mode, info in evidence.items()
                    if info.uncertain
                },
                original_status=src,
                crop_status=crop,
                A=a,
                B=b,
                C=c,
                crop_delay_s=delay(b, a),
                confirmation_delay_s=delay(c, b),
                total_delay_s=delay(c, a),
                miss=is_flood and c is None,
                never_in_crop=is_flood and crop == "never visible",
                uncertain_crop_miss=is_flood and crop == "uncertain" and c is None,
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
        annotation_source=sub.annotation_source,
        evaluated_flights=len(rows),
        uncertain_crop_misses=sum(r["uncertain_crop_miss"] for r in cases),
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


def evaluate(sub, lock_digest=None):
    spec, identity = frozen()
    validate(sub, spec, identity)
    locked = sub.model_dump(mode="json", exclude_none=True)
    if sub.seal and digest(canonical(sub)) != lock_digest:
        raise ValueError("AI annotations must match the pre-scoring SHA-256")
    with LOCK:
        timestamp = datetime.now(timezone.utc).isoformat()
        start = perf_counter()
        traces = [analyze(source(c["id"], True), c) for c in spec["clips"]]
        results = grade(spec, sub, traces)
        processing = (perf_counter() - start) * 1000
    return dict(
        protocol=spec,
        amendment=AMENDMENT.read_text() if sub.seal else None,
        annotation_source=sub.annotation_source,
        review=locked,
        review_sha256=lock_digest or digest(canonical(sub)),
        locked_utc=locked["seal"]["locked_utc"] if sub.seal else timestamp,
        scoring_started_utc=timestamp,
        scoring_wall_ms=processing,
        results=results,
        traces=traces,
    )


def canonical(sub):
    return (
        json.dumps(
            sub.model_dump(mode="json", exclude_none=True),
            indent=2,
            ensure_ascii=False,
            sort_keys=True,
            allow_nan=False,
        )
        + "\n"
    ).encode()


if __name__ == "__main__":
    from pathlib import Path

    parser = argparse.ArgumentParser()
    parser.add_argument("annotations", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("--sha256", help="Pre-scoring digest, required for AI marks")
    args = parser.parse_args()
    raw = args.annotations.read_bytes()
    sub = Submission.model_validate_json(raw)
    if args.results.exists():
        parser.error("Choose an unused output path")
    if sub.annotation_source == AI and (
        digest(raw) != args.sha256 or raw != canonical(sub)
    ):
        parser.error("AI marks must match the exact pre-scoring file and digest")
    save(
        args.results,
        evaluate(sub, args.sha256 if sub.annotation_source == AI else None),
    )
