"""Build the aggregate Seattle dispatch artifact offline. See research/seattle.md."""

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
from math import fsum, isclose, log
from pathlib import Path
from random import Random
from ssl import create_default_context
from unittest import TestCase
from urllib.parse import urlencode
from urllib.request import urlopen

SOURCE = "https://data.seattle.gov/resource/kzjm-xkqj.json"
START, SPLIT, LATE, END = (
    date(2026, m, d) for m, d in [(8, 1), (11, 1), (11, 26), (12, 1)]
)
EXPECTED = {
    START: "4fc2911aa0e89bed66593a61680c211efb58e518f70f9c804ba81c29deecb3ac",
    SPLIT: "c07d42fc7264d17e9c43b37341b2e9775d60b166af9b013524585bf998e27517",
}
SIZES = (10, 20, 30)
S, N, W, E = map(Decimal, ("47.45", "47.75", "-122.5", "-122.1475"))
SEED, DRAWS = 20261101, 2000


def encode(data):
    return (
        json.dumps(
            data,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        + "\n"
    ).encode()


def snapshot(directory, start, end, download):
    """Accept the archived format and Socrata JSON, pinning all five fields."""
    path = directory / f"dispatch_{start}_{end}.json"
    if path.exists():
        raw = path.read_bytes()
    elif download:
        # Each frozen period fits in one request. A partial response fails the hash.
        query = urlencode(
            {
                "$select": "incident_number,datetime,type,latitude,longitude",
                "$where": f"datetime >= '{start}T00:00:00' AND datetime < '{end}T00:00:00'",
                "$order": "datetime ASC,incident_number ASC",
                "$limit": 50000,
            }
        )
        import certifi

        context = create_default_context(cafile=certifi.where())
        with urlopen(SOURCE + "?" + query, timeout=60, context=context) as response:
            raw = response.read()
    else:
        raise FileNotFoundError(
            f"Missing {path}. Supply archived file or use --download."
        )
    rows = sorted(
        json.loads(raw),
        key=lambda r: (r.get("datetime", ""), r.get("incident_number", "")),
    )
    digest = sha256(encode(rows)).hexdigest()
    if digest != EXPECTED[start]:
        raise ValueError(
            f"{start}: changed source or partial retrieval ({digest}). Use frozen data."
        )
    if not path.exists():
        with path.open("xb") as out:
            out.write(raw)
    return rows


def grid_cell(lat, lon, n):
    """Northwest first. Call only with coordinates in [S,N) × [W,E)."""
    x = int((lon - W) * n // (E - W))
    y = n - 1 - int((lat - S) * n // (N - S))
    return y * n + x


def parse(rows, start, end, forbidden=frozenset()):
    dropped = Counter()
    calls, ids, accepted = [], set(), set()
    for row in rows:
        key = (row.get("incident_number") or "").strip()
        if key and key in forbidden:
            raise ValueError("Incident number present in both periods")
        if key:
            ids.add(key)
        try:
            stamp = datetime.fromisoformat(row["datetime"])
        except (KeyError, TypeError, ValueError):
            dropped["invalid_time"] += 1
            continue
        if stamp.tzinfo or not start <= stamp.date() < end:
            raise ValueError("Wrong timestamp convention or period")
        kind = (row.get("type") or "").strip()
        if not key or not kind:
            dropped["missing_id_or_type"] += 1
            continue
        try:
            lat, lon = Decimal(row["latitude"]), Decimal(row["longitude"])
            if not (lat.is_finite() and lon.is_finite()):
                raise ValueError
        except (KeyError, TypeError, ValueError, InvalidOperation):
            dropped["missing_or_invalid_coords"] += 1
            continue
        if not (S <= lat < N and W <= lon < E):
            dropped["outside_bounds"] += 1
            continue
        if key in accepted:
            dropped["duplicate_id"] += 1
            continue
        accepted.add(key)
        calls.append((stamp, kind, lat, lon))
    days = Counter(t.date() for t, *_ in calls)
    if len(days) != (end - start).days:
        raise ValueError("Date without any eligible dispatches")
    if len(calls) + sum(dropped.values()) != len(rows):
        raise ValueError("Row accounting error")
    hours = Counter(t.hour for t, *_ in calls)
    categories = Counter(k for _, k, *_ in calls)
    coords = Counter((lat, lon) for _, _, lat, lon in calls)
    summary = {
        "start": start.isoformat(),
        "end_exclusive": end.isoformat(),
        "n": len(calls),
        "raw": len(rows),
        "excluded": dropped,
        "days": len(days),
        "daily_min": min(days.values()),
        "daily_max": max(days.values()),
        "hourly": [hours[i] for i in range(24)],
        "types": len(categories),
        "common_types": dict(categories.most_common(8)),
        "distinct_coords": len(coords),
        "repeat_coords": sum(n > 1 for n in coords.values()),
        "calls_at_repeat_coords": sum(n for n in coords.values() if n > 1),
        # Selected overlapping literal type labels, not inferred environmental truth.
        "type_contains": {
            text: sum(v for k, v in categories.items() if text in k)
            for text in ["Freeway", "MVI", "Brush Fire", "Water Rescue Response"]
        },
    }
    return calls, ids, summary


def forecast(history, n):
    counts = [0] * (n * n)
    for _, _, lat, lon in history:
        counts[grid_cell(lat, lon, n)] += 1
    active = sum(c > 0 for c in counts)
    denom = len(history) + len(counts) * 0.5
    models = {
        "history": [(c + 0.5) / denom for c in counts],
        "uniform": [1 / len(counts)] * len(counts),
        "flat_active": [
            ((len(history) / active if c else 0) + 0.5) / denom for c in counts
        ],
    }
    for weights in models.values():
        if min(weights) <= 0 or not isclose(fsum(weights), 1, abs_tol=1e-12, rel_tol=0):
            raise ValueError("Invalid prior")
    return models, counts


def top_weights(p):
    """Membership in the first 10% by mass, with random tie-breaking in expectation."""
    k = len(p) // 10
    cutoff = sorted(p, reverse=True)[k - 1]
    tie = (k - sum(x > cutoff for x in p)) / p.count(cutoff)
    return [tie if x == cutoff else float(x > cutoff) for x in p]


def scores(p, counts, expected_calls):
    n = sum(counts)
    weights = top_weights(p)
    return {
        "nll": -fsum(c * log(q) for c, q in zip(counts, p)) / n,
        "top10": fsum(c * w for c, w in zip(counts, weights)) / n,
        "brier": 1
        + fsum(q * q for q in p)
        - 2 * fsum(c * q for c, q in zip(counts, p)) / n,
        "count_mae": fsum(abs(c - q * expected_calls) for c, q in zip(counts, p))
        / len(p),
    }


def ci_by_day(daily):
    rng = Random(SEED)
    samples = []
    pairs = [(fsum(a), len(a)) for _, a in sorted(daily.items())]
    for _ in range(DRAWS):
        picked = rng.choices(pairs, k=len(pairs))
        samples.append(fsum(s for s, _ in picked) / sum(k for _, k in picked))
    samples.sort()
    return [samples[DRAWS // 40 - 1], samples[DRAWS - DRAWS // 40 - 1]]


def evaluate(frozen, testing, n):
    models, train = frozen
    p = models["history"]
    daily = defaultdict(list)
    observed, late = [0] * len(p), [0] * len(p)
    for stamp, _, lat, lon in testing:
        i = grid_cell(lat, lon, n)
        observed[i] += 1
        daily[stamp.date()].append(log(p[i] * len(p)))
        if stamp.date() >= LATE:
            late[i] += 1

    def compare(counts, days):
        volume = days * sum(train) / (SPLIT - START).days
        return {key: scores(probs, counts, volume) for key, probs in models.items()}

    outcome = compare(observed, (END - SPLIT).days)
    outcome.update(
        {
            "nll_gain": outcome["uniform"]["nll"] - outcome["history"]["nll"],
            "nll_gain_ci95": ci_by_day(daily),
            "late": {
                "start": LATE.isoformat(),
                "n": sum(late),
                **compare(late, (END - LATE).days),
            },
            "unseen_calls": sum(c for c, prev in zip(observed, train) if not prev),
        }
    )
    return outcome, [v / len(testing) for v in observed]


def build(directory, download=False):
    history, ids, train = parse(
        snapshot(directory, START, SPLIT, download), START, SPLIT
    )
    frozen = {str(n): forecast(history, n) for n in SIZES}
    grids = {size: models["history"] for size, (models, _) in frozen.items()}
    train["maps"] = {
        size: {
            "active_cells": sum(c > 0 for c in counts),
            "peak_cell": counts.index(max(counts)),
            "peak_count": max(counts),
            "top10_share": sum(sorted(counts, reverse=True)[: len(counts) // 10])
            / len(history),
        }
        for size, (_, counts) in frozen.items()
    }
    fingerprint = sha256(encode(grids)).hexdigest()

    # No test input is opened before the historical arrays and baselines are final.
    testing, _, test = parse(snapshot(directory, SPLIT, END, download), SPLIT, END, ids)
    seen = {(lat, lon) for _, _, lat, lon in history}
    test["calls_at_historical_coords"] = sum(
        (lat, lon) in seen for _, _, lat, lon in testing
    )
    validation, test_grids = {}, {}
    for size in grids:
        validation[size], test_grids[size] = evaluate(frozen[size], testing, int(size))
    if sha256(encode(grids)).hexdigest() != fingerprint:
        raise ValueError("Evaluation modified prior")
    return {
        "source": SOURCE,
        "schema": 1,
        "bounds": dict(
            zip(("south", "north", "west", "east"), map(float, (S, N, W, E)))
        ),
        "order": "north-to-south rows, west-to-east columns",
        "canonical_sha256": {start.isoformat(): h for start, h in EXPECTED.items()},
        "prior_sha256": fingerprint,
        "pseudocount": 0.5,
        "bootstrap": {"unit": "day", "draws": DRAWS, "seed": SEED},
        "train": train,
        "test": test,
        "validation": validation,
        "grids": grids,
        "test_grids": test_grids,
        "test_grids_use": "Synthetic placement only. Never pass to planners.",
    }


class SeattleTests(TestCase):
    """Tiny synthetic fixtures. No network or source files required."""

    def test_edges_and_order(self):
        epsilon = Decimal("0.000001")
        for n in SIZES:
            self.assertEqual(grid_cell(N - epsilon, W, n), 0)
            self.assertEqual(grid_cell(S, E - epsilon, n), n * n - 1)
            self.assertEqual(
                grid_cell((S + N) / 2, (W + E) / 2, n), (n // 2 - 1) * n + n // 2
            )

    def test_period_and_identity(self):
        day = date(2026, 11, 2)
        row = dict(
            incident_number="A",
            datetime="2026-11-01T00:00:00",
            type="Test",
            latitude=str(S),
            longitude=str(W),
        )
        invalid = [dict(row, latitude=str(N)), dict(row, longitude="NaN")]
        calls, ids, data = parse([*invalid, row, row], SPLIT, day)
        self.assertEqual(len(calls), 1)
        self.assertEqual(
            data["excluded"],
            {"outside_bounds": 1, "missing_or_invalid_coords": 1, "duplicate_id": 1},
        )
        for start, end, forbidden in [
            (START, SPLIT, set()),
            (SPLIT, day, ids),
            (SPLIT, END, set()),
        ]:
            with self.assertRaises(ValueError):
                parse([row], start, end, forbidden)

    def test_outcomes_cannot_modify_map(self):
        frozen = forecast([(datetime(2026, 8, 1), "A", S, W)], 10)
        before = encode(frozen)
        for lon in [W, W + Decimal("0.1")]:
            result, weights = evaluate(
                frozen, [(datetime(2026, 11, 28), "B", S, lon)], 10
            )
            self.assertEqual(encode(frozen), before)
            self.assertEqual(sum(weights), 1)
            self.assertAlmostEqual(result["uniform"]["nll"], log(100))
            self.assertAlmostEqual(result["uniform"]["top10"], 0.1)
            self.assertAlmostEqual(result["uniform"]["brier"], 0.99)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--directory",
        type=Path,
        required=True,
        help="External cache and output directory",
    )
    parser.add_argument(
        "--download", action="store_true", help="Fetch missing snapshots from the City"
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Rebuild in memory and compare to existing artifact",
    )
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    target = args.directory / "seattle.json"
    payload = encode(build(args.directory, args.download))
    if args.check:
        if target.read_bytes() != payload:
            raise ValueError("Artifact does not match frozen calculation")
    else:
        with target.open("xb") as out:
            out.write(payload)
    print(sha256(payload).hexdigest(), target)


if __name__ == "__main__":
    main()
