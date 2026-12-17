"""Read-only reproduction of the signed Generation 3 strict UAS cohort.

Run from the website checkout with python -m tools.verify_gen3_metrics.
This checks reporting and the original policy against frozen probabilities.
The web server never imports this script or its prediction archives.
"""

from collections import Counter, defaultdict
import csv
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
import json
from math import isclose
from statistics import mean

import numpy as np

from flight_lab.core import ROOT
from flight_lab.measures import TASKS, summarize


G = ROOT / "exports/gen3"
REPORT = G / "tests"
SOURCE = ROOT / "research/gen3"
LOCK = "e0f73037a6984f79abfaf916f0a2cb35aa6c7017d1df7c146809ebe355452500"
COMPLETION = "f7afd717278e224d92a8de144b6461dc8c63525ff0be2df5151f9ed35a87b4ad"
ENGINE = "c51294be91887bbfd177a68374662775d756bd205e24dcea7a976973e0f6808a"
HEADS = ("flood", "fire", "collapse", "traffic")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def verified(path, expected):
    with path.open("rb") as handle:
        check(
            hashlib.file_digest(handle, "sha256").hexdigest() == expected,
            f"Changed evidence in {path.name}",
        )
    return path


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def audit_files():
    lock = json.loads(verified(G / "decision.json", LOCK).read_bytes())
    spec = json.loads(
        verified(G / "system-lock.json", lock["system_lock"]).read_bytes()
    )
    check(
        spec["recipe"] == lock["recipe"] and spec["recipe"]["selected"] == "region",
        "Development choice differs",
    )
    done = json.loads(verified(REPORT / "completion.json", COMPLETION).read_bytes())
    check(done["lock"] == LOCK, "Test decision hash differs")
    for key in (
        "fresh-decisions.npz",
        "alerts.csv",
        "frames.csv",
        "macro.csv",
        "deliveries.csv",
    ):
        verified(REPORT / key, done["files"][key])
    verified(G / "panels/released.csv", lock["panels"]["Fresh"]["review"])
    # compact copies the region model's support values without changing them.
    verified(SOURCE / "recognition.py", lock["code"]["recognition.py"])
    path = verified(SOURCE / "dispatch.py", lock["code"]["dispatch.py"])
    module = spec_from_file_location("sealed_g3_dispatch", path)
    gate = module_from_spec(module)
    module.loader.exec_module(gate)
    return spec, gate.Gate


def intervals(frames, head, y):
    """Turn per-observation annotations into compact ranges with identical indexed values."""
    ranges = []
    active = False
    for index, row in enumerate(frames):
        start = float(row["timestamp"])
        if row[head] == y:
            end = float(
                frames[index + 1]["timestamp"]
                if index + 1 < len(frames)
                else row["duration"]
            )
            if active:
                ranges[-1][1] = end
            else:
                ranges.append([start, end])
        active = row[head] == y
    return ranges


def reference(record, frames):
    events = []
    for head, label in zip(HEADS, TASKS, strict=True):
        clear = intervals(frames, head, "1")
        unknown = intervals(frames, head, "")
        if clear or unknown:
            events.append(
                dict(
                    id=frames[0]["event"],
                    label=label,
                    clear=clear,
                    uncertain=unknown,
                    crop=None,
                )
            )
    return dict(
        sha256=record["sha256"],
        events=events,
        scope=list(TASKS),
        reviewed_intervals=[[0.0, record["duration_s"]]],
    )


def simulate(gate, recipe, frames, predictions, support):
    """Replay the original policy on the archived sample clock before any reference join."""
    thresholds = recipe["cutoffs"]["region"]
    gates = [gate(recipe["policy"]["region"][head]) for head in HEADS]
    observations = []
    reviews = []
    for source in frames:
        i = source["index"]
        t = float(source["timestamp"])
        entry = dict(
            time_s=t,
            mode="letterbox",
            observation_end_s=float(source["end_s"]),
            positive=[],
            scores={},
            alerts=[],
            review_flags=[],
            sample_id=source["id"],
        )
        for j, label in enumerate(TASKS):
            p = float(predictions[i, j])
            entry["scores"][label] = p
            if p >= thresholds[j]:
                entry["positive"].append(label)
            action = gates[j].step(t, source["shot"], p, float(support[i, j]))
            if action is None:
                continue
            if action["state"] == "review":
                entry["review_flags"].append(label)
                reviews.append((source["id"], label, "review", t, None))
            else:
                entry["alerts"].append(
                    dict(
                        label=label,
                        confidence=p,
                        confirmed_s=t,
                        first_s=action["first"],
                        delivered_s=t + 0.25,
                        sample_id=source["id"],
                    )
                )
        observations.append(entry)
    return observations, reviews


def replay(spec, gate):
    streams = defaultdict(list)
    ledger = G / "panels/released.csv"
    with np.load(REPORT / "fresh-decisions.npz", allow_pickle=False) as packet:
        ids = packet["id"]
        hashes = packet["sha256"]
        scores = packet["region"]
        support = packet["compact_support"]
    for i, row in enumerate(rows(ledger)):
        check(
            row["id"] == ids[i] and row["sha256"] == hashes[i],
            "Mismatched sample identity",
        )
        if row["consensus"] == "1" and row["platform"] == "UAS":
            streams[row["recording"]].append(dict(row, index=i))
    check(i + 1 == len(ids) == len(scores) == len(support), "Unindexed score vectors")
    results = []
    calls = []
    for name, frames in streams.items():
        frames.sort(key=lambda r: float(r["timestamp"]))
        observations, reviews = simulate(gate, spec["recipe"], frames, scores, support)
        record = dict(
            id=name,
            duration_s=float(frames[0]["duration"]),
            # The ordered reviewed samples are the source for this audit.
            sha256=hashlib.sha256(
                "".join(row["sha256"] for row in frames).encode()
            ).hexdigest(),
        )
        result = summarize(record, observations, reference(record, frames))
        calls.extend(reviews)
        for a in result["alerts"]:
            status = "hit" if a["status"] == "correct" else a["status"]
            calls.append(
                (a["sample_id"], a["label"], status, a["confirmed_s"], a["delivered_s"])
            )
        results.append(result)
    return results, calls


def archived(table):
    return (
        r
        for r in rows(REPORT / table)
        if r["scope"] == "uav" and r["system"] == "region"
    )


def reconcile(results, calls):
    # The label and timestamp paired with every hint and delivery must match.
    labels = dict(zip(HEADS, TASKS, strict=True))
    expected = Counter(
        (
            r["id"],
            labels[r["task"]],
            r["status"],
            float(r["confirmation_s"]),
            float(r["delivered_s"]) if r["delivered_s"] else None,
        )
        for r in archived("deliveries.csv")
    )
    check(Counter(calls) == expected, "Per-sample status, time or identity differs")
    f1 = {}
    for row in archived("frames.csv"):
        task = labels[row["task"]]
        counts = {
            k: sum(r["per_category"][task][k] for r in results)
            for k in ("tp", "fn", "fp", "tn")
        }
        for k, v in counts.items():
            check(v == int(row[k]), f"{task} {k} differs")
        f1[task] = 2 * counts["tp"] / (2 * counts["tp"] + counts["fp"] + counts["fn"])
        check(isclose(f1[task], float(row["f1"])), f"{task} F1 differs")
    sample_count = sum(r["performance"]["samples"] for r in results)
    macro = mean(f1.values())
    (target,) = archived("macro.csv")
    check(
        len(f1) == 4
        and isclose(macro, float(target["macro_f1"]))
        and sample_count == int(target["samples"]),
        "Macro F1 or sample count differs",
    )
    encounters = [
        e for r in results for e in r["events"] if e["first_source_s"] is not None
    ]
    events = defaultdict(list)
    for e in encounters:
        events[e["id"], e["category"]].append(e)
    totals = Counter()
    for r in results:
        for k in (
            "hits",
            "review_flags",
            "delivered",
            "unknown_alerts",
            "duplicates",
            "false_alerts",
            "normal_false",
            "normal_s",
            "expired",
        ):
            totals[k] += r["totals"][k]
    known = totals["delivered"] - totals["unknown_alerts"]
    hours = totals["normal_s"] / 3600
    found = sum(any(x["status"] == "hit" for x in group) for group in events.values())
    fast = sum(
        any(x["delay_s"] is not None and x["delay_s"] <= 30 for x in group)
        for group in events.values()
    )
    measured = dict(
        events=len(events),
        detected=found,
        within30=fast,
        recognition=found / len(events),
        on_time=fast / len(events),
        encounters=len(encounters),
        encounter_hits=totals["hits"],
        reviews=totals["review_flags"],
        alerts=totals["delivered"],
        duplicate=totals["duplicates"],
        false=totals["false_alerts"],
        unknown=totals["unknown_alerts"],
        expired=totals["expired"],
        precision=totals["hits"] / known,
        normal_false=totals["normal_false"],
        normal_hours=hours,
        rate_normal=totals["normal_false"] / hours,
    )
    (all_tasks,) = (r for r in archived("alerts.csv") if r["task"] == "all")
    for field, val in measured.items():
        check(
            isclose(val, float(all_tasks[field]), abs_tol=1.0e-10),
            f"{field} differs, obtained {val}, expected {all_tasks[field]}",
        )
    return dict(
        **measured,
        macro_f1=macro,
        frame_f1=f1,
        samples=sample_count,
        recordings=len(results),
    )


def verify():
    spec, gate = audit_files()
    measured = reconcile(*replay(spec, gate))
    engine = json.loads(
        verified(G / "historical/region-engine.json", ENGINE).read_bytes()
    )
    check(
        engine["lock"] == json.loads((G / "decision.json").read_bytes())["system_lock"],
        "Wrong speed profile",
    )
    fps = engine["n"] / engine["wall_seconds"]
    check(isclose(fps, engine["wall_fps"]), "Archived speed differs")
    return dict(
        scope="strict UAS",
        algorithm=spec["recipe"]["selected"],
        **measured,
        historical_cpu_fps=fps,
        historical_cpu_samples=engine["n"],
    )


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
