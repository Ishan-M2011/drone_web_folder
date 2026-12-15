"""Read-only evidence audit. Re-decode the patrol media and check simulated opportunity counts."""

from collections import Counter
from itertools import pairwise
import gzip
import json
from flight_lab.core import read, LABELS, TIME_RULE
from flight_lab.media import analyze
from . import batch, patrol, supplement


def check_patrol():
    supplement.verify(patrol.DATA)
    marks = read(patrol.DATA / "blind-lock.json")["reviews"]
    expected = read(patrol.DATA / "patrol.json")
    assert expected["timing"] == TIME_RULE
    traces = {}
    worst = 0
    for name in patrol.ORDER:
        ref = expected["flights"][name]
        assert marks[name]["source_sha256"] == ref["spec"]["sha256"]
        fresh = analyze(patrol.source(name), ref["spec"])
        trace = patrol.score_one(name, marks[name], fresh["samples"])
        for k in ["events", "normal_seconds", "normal_false", "annotation_source"]:
            assert trace[k] == ref[k], (name, k)
        for a, b in zip(fresh["samples"], ref["samples"], strict=True):
            for k in [
                "frame",
                "capture_s",
                "pts",
                "time_base",
                "available_s",
                "delivered",
                "crop_rgb_sha256",
                "winner",
                "streak",
                "reference",
                "uncertain",
            ]:
                assert a[k] == b[k], (name, a["frame"], k)
            error = max(abs(a["scores"][i] - b["scores"][i]) for i in LABELS)
            worst = max(worst, error)
            assert error <= 0.0001
            assert bool(a["alert"]) == bool(b["alert"])
            if a["alert"]:
                for k in (
                    "status",
                    "id",
                    "normal",
                    "delivered_s",
                    "label",
                    "capture_s",
                ):
                    assert a["alert"][k] == b["alert"][k]
        traces[name] = trace
        print(name, len(fresh["samples"]), "reproduced")
    for group, names in [
        ("new", patrol.KEYS),
        ("composite", patrol.COMPOSITE),
        ("legacy", patrol.ORDER[4:]),
    ]:
        assert patrol.summary([traces[k] for k in names]) == expected["summary"][group]
    print("Largest score discrepancy", worst)


def check_simulated():
    design, lock = batch.validate()
    starts, targets, planners, ai_starts = set(), set(), set(), set()
    counters = Counter()
    opportunities = Counter()
    with gzip.open(patrol.DATA / "trials.jsonl.gz") as f:
        for line, (key, group, cfg, algo) in zip(f, batch.design(design), strict=True):
            row = json.loads(line)
            assert row["key"] == key and row["lock"] == lock
            assert (
                row["config"] == cfg.model_dump(mode="json")
                and row["algorithm"] == algo
            )
            if group == "uniform":
                starts.add(cfg.seed + 13)
                targets.add(cfg.seed + 811)
                planners.add(cfg.seed)
            if group not in ("hazard", "ordinary"):
                continue
            ai_starts.add(cfg.seed + 13)
            counters[group] += 1
            samples = row["samples"]
            counters["captures"] += len(samples)
            counters["late"] += sum(s["ready"] is None for s in samples)
            if group == "ordinary":
                counters["ordinary_alerts"] += len(row["alerts"])
                continue
            for k in ("physical", "crop"):
                counters[k] += any(s["truth"][0][k] for s in samples)
            both = any(
                a["truth"][0]["crop"]
                and b["truth"][0]["crop"]
                and b["ready"] is not None
                and b["ready"] + cfg.camera["radio"] <= cfg.budget
                for a, b in pairwise(samples)
            )
            opportunities[algo] += both
            counters["paired"] += both
            counters["detected"] += row["events"][0]["alert"] is not None
    stats = read(patrol.DATA / "stats.json")
    assert counters["captures"] == stats["frame"]["n"]
    assert counters["physical"] == stats["ai"]["visible"]
    assert counters["ordinary_alerts"] == stats["ai"]["normal_false"]
    assert counters["detected"] == stats["ai"]["flights"]["tp"]
    print(dict(counters), dict(opportunities))
    print(
        "Seed intersections, search starts with planners and AI starts with search targets",
        len(starts & planners),
        len(ai_starts & targets),
    )


if __name__ == "__main__":
    check_simulated()
    check_patrol()
