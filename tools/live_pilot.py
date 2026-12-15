"""Small paired video pilot. Usage: python -m tools.live_pilot [--smoke]."""

import argparse
import itertools
import statistics as st
from datetime import datetime, timezone
import numpy as np

from flight_lab.assessment import assess, aggregate
from flight_lab.observations import Observer, MODES
from flight_lab.core import ONNX, LABELS, ROOT, save
from flight_lab.model import sha256_file
from flight_lab.recordings import Flight, catalog

DEV = list(LABELS)
TEST = ["P01", "P02", "P03", "P04", "study-a", "study-b"]
CONFIGS = {k: (k, 1, 0.75, 2) for k in MODES}
CONFIGS.update(
    lower=("center", 1, 0.55, 2),
    faster=("center", 2, 0.75, 2),
    single=("center", 1, 0.75, 1),
)


def paired(a, b, groups):
    # Equal weighting for sites in the randomization test. The CI resamples complete sites.
    pairs = {}
    for key, x, y in zip(groups, a, b, strict=True):
        change = y["hits"] - x["hits"]
        d, n = pairs.get(key, (0, 0))
        pairs[key] = d + change, n + len(x["events"])
    changes = np.array([p for p in pairs.values() if p[1] > 0])
    if not len(changes):
        return {}
    rate = changes[:, 0] / changes[:, 1]
    observed = abs(rate.sum())
    p = sum(
        abs(rate @ np.array(signs)) >= observed - 1e-10
        for signs in itertools.product((-1, 1), repeat=len(rate))
    ) / (2 ** len(rate))
    sim = np.random.default_rng(7321).choice(
        len(rate), size=(4000, len(rate)), replace=True
    )
    totals = changes[sim].sum(axis=1)
    return dict(
        sites=len(rate),
        event_delta=float(changes[:, 0].sum() / changes[:, 1].sum()),
        site_mean_delta=float(rate.mean()),
        exact_two_sided_p=p,
        cluster_ci95=np.quantile(totals[:, 0] / totals[:, 1], [0.025, 0.975]).tolist(),
    )


def run(path, smoke=False):
    index = {r["id"]: r for r in catalog()}
    data = dict(
        start=datetime.now(timezone.utc).isoformat(),
        model=ONNX,
        protocol=sha256_file(ROOT / "research/live-protocol.md"),
        configs=CONFIGS,
        splits={},
        smoke=smoke,
    )
    path.mkdir(exist_ok=False, parents=True)
    for group, ids, modes in [
        ("development", DEV, list(CONFIGS)),
        ("evaluation", TEST, ["center", "multi"]),
    ]:
        split = data["splits"][group] = {}
        if smoke:
            if group != "development":
                break
            ids = ids[:1]
            modes = ["center", "multi"]
        for name in modes:
            mode, hz, threshold, repeats = CONFIGS[name]
            flights = []
            latencies = []
            calls = 0
            for key in ids:
                record = index[key]
                obs = Observer(mode, threshold, repeats)
                rows = []
                with Flight(key, hz) as video:
                    for im, t, i in video:
                        r = obs.inspect(im, t, limit=record["duration_s"])[0]
                        rows.append(dict(**r, frame=i))
                        latencies.append(r["inference_ms"])
                        calls += len(r["raw"])
                score = assess(record, rows)
                if not score["reviewed"]:
                    raise ValueError("Unreviewed input")
                flights.append(dict(id=key, **score))
                save(
                    path / f"{name}-{key}.json",
                    dict(
                        record=key,
                        sha256=record["sha256"],
                        observations=rows,
                        score=score,
                    ),
                )
            summary = aggregate(flights)
            summary.update(
                calls=calls,
                samples=len(latencies),
                median_ms=st.median(latencies),
                p95_ms=float(np.percentile(latencies, 95)),
            )
            split[name] = dict(summary=summary, flights=flights)
            print(
                group,
                name,
                "hits",
                summary["hits"],
                "/",
                summary["events"],
                "false",
                summary["false_alerts"],
                "time",
                round(summary["median_ms"], 2),
                flush=True,
            )
        split["paired"] = paired(
            split["center"]["flights"],
            split["multi"]["flights"],
            ["P03" if k == "study-b" else k for k in ids],
        )
    data["end"] = datetime.now(timezone.utc).isoformat()
    save(path / "summary.json", data)
    if not smoke:
        save(ROOT / "build/live-pilot.json", data)
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--name", default=None)
    opts = parser.parse_args()
    label = opts.name or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    if not label.replace("-", "").isalnum():
        raise SystemExit("Invalid folder name")
    run(ROOT / "exports/local" / label, opts.smoke)
