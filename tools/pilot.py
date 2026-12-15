"""Development only. All starts retained. Store timing, sensitivity and full trial records."""

from pathlib import Path
import sys, json, time
from flight_lab.geometry import Setup
from flight_lab.trial import execute, Policy, ALGORITHMS


def design():
    for n in (10, 20, 30):
        for seed in (711, 712):
            cfg = Setup(n=n, seed=seed, layout=301)
            for algorithm in ALGORITHMS:
                yield cfg, algorithm, "search", Policy()
            if n == 20:
                for algorithm in ALGORITHMS[:3]:
                    yield (
                        Setup(n=n, seed=seed, layout=301, count=4, target="mixed"),
                        algorithm,
                        "ai",
                        Policy(),
                    )
    for seed in range(801, 811):
        cfg = Setup(n=20, terrain="park", layout=302, seed=seed, count=3)
        for algorithm in ALGORITHMS[1:]:
            for hit, fp in ((0.55, 0.25), (0.75, 0.10), (0.85, 0.15), (0.95, 0.02)):
                yield cfg, algorithm, "search", Policy(hit, fp)
            if algorithm.startswith("mcts"):
                for count, depth in ((8, 1), (48, 4)):
                    yield (
                        cfg,
                        algorithm,
                        "search",
                        Policy(iterations=count, depth=depth),
                    )


if __name__ == "__main__":
    from collections import defaultdict
    from statistics import mean

    rows = defaultdict(list)
    with Path(sys.argv[1]).open("x") as out:
        for c, a, m, p in design():
            result = execute(c, a, m, p, detail=False)
            out.write(json.dumps(result, allow_nan=False) + "\n")
            out.flush()
            rows[m, c.n, p].append(result)
    for k, v in rows.items():
        print(
            k,
            len(v),
            {
                f: round(mean(row[f] for row in v), 4)
                for f in ["wall_ms", "found", "coverage", "waypoints", "breaks"]
            },
        )
