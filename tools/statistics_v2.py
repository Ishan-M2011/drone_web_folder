"""Offline, deterministic summaries. Input is every frozen individual trial plus its samples."""

from collections import defaultdict
from statistics import mean, median
from pathlib import Path
from scipy import stats
import numpy as np
import argparse, gzip, json, csv
from .batch import validate, design, locate
from flight_lab.core import LABELS, save
from flight_lab.trial import ALGORITHMS


def ratio(a, b):
    return a / b if b else None


def avg(xs):
    ys = [v for v in xs if v is not None]
    return mean(ys) if ys else None


def confusion(tp, tn, fp, fn):
    return dict(
        tp=tp,
        tn=tn,
        fp=fp,
        fn=fn,
        accuracy=ratio(tp + tn, tp + tn + fp + fn),
        precision=ratio(tp, tp + fp),
        recall=ratio(tp, tp + fn),
        f1=ratio(2 * tp, 2 * tp + fn + fp),
        fpr=ratio(fp, fp + tn),
    )


def curves(y, q):
    """One point per tied score, then select a bounded set for the web."""
    y = np.asarray(y, dtype=int)
    v = np.asarray(q)
    idx = np.argsort(-v, kind="stable")
    levels = np.r_[np.flatnonzero(np.diff(v[idx]) != 0), len(y) - 1]
    tp = np.cumsum(y[idx])[levels]
    fp = 1 + levels - tp
    positives = int(sum(y))
    negatives = len(y) - positives
    if min(positives, negatives) == 0:
        return dict(n=len(y), positive=positives, points=[], auc=None, ap=None)
    tpr = tp / positives
    fpr = fp / negatives
    precision = tp / (tp + fp)
    subset = np.unique(np.linspace(0, len(tp) - 1, min(len(tp), 200)).astype(int))
    return dict(
        n=len(y),
        positive=positives,
        auc=float(np.trapezoid(np.r_[0, tpr], np.r_[0, fpr])),
        ap=float(sum(precision * np.diff(np.r_[0, tpr]))),
        points=[[None, 0, 0, None]]
        + [
            [
                float(v[idx][levels[i]]),
                float(fpr[i]),
                float(tpr[i]),
                float(precision[i]),
            ]
            for i in subset
        ],
    )


def frame_stats(records):
    out = []
    for row in records:
        for s in row["samples"]:
            target = next(
                (row["events"][ob["id"]]["label"] for ob in s["truth"] if ob["crop"]),
                "normal",
            )
            out.append((target, s))
    matrix = [[0] * 5 for k in LABELS]
    for label, s in out:
        matrix[LABELS.index(label)][LABELS.index(s["winner"])] += 1
    m = np.array(matrix)
    by = {}
    for i, k in enumerate(LABELS):
        tp = int(m[i, i])
        fp = int(m[:, i].sum()) - tp
        fn = int(m[i].sum()) - tp
        by[k] = confusion(tp, len(out) - tp - fp - fn, fp, fn)
    counts = confusion(
        int(m.sum() - m[3].sum() - m[:, 3].sum() + m[3, 3]),
        int(m[3, 3]),
        int(m[3].sum() - m[3, 3]),
        int(m[:, 3].sum() - m[3, 3]),
    )
    curve = curves(
        [k != "normal" for k, s in out], [1 - s["scores"]["normal"] for k, s in out]
    )
    return dict(
        n=len(out),
        labels=LABELS,
        matrix=matrix,
        binary=counts,
        classes=by,
        multiclass_accuracy=float(m.trace() / m.sum()),
        curve=curve,
        median_ms=median(s["processing_ms"] for k, s in out),
        p95_ms=float(np.percentile([s["processing_ms"] for k, s in out], 95)),
    )


def collapse(rows):
    t = [r["first"] for r in rows if r["first"] is not None]
    physical = [r["events"][0]["physical"] for r in rows]
    crop = [r["events"][0]["crop"] for r in rows]
    timeline = []
    for s in range(0, 91, 5):
        timeline.append(
            [
                s,
                mean(
                    next(v["coverage"] for v in reversed(r["samples"]) if v["t"] <= s)
                    for r in rows
                ),
                sum(x <= s for x in t) / len(rows),
            ]
        )
    return dict(
        n=len(rows),
        found=len(t),
        rate=len(t) / len(rows),
        timeout=1 - len(t) / len(rows),
        rmst=mean(min(90, r["first"]) if r["first"] is not None else 90 for r in rows),
        physical=sum(x is not None for x in physical),
        crop=sum(x is not None for x in crop),
        mean_physical=avg(physical),
        mean_crop=avg(crop),
        conditional_mean=avg(t),
        conditional_median=median(t) if t else None,
        meters=mean(r["meters"] for r in rows),
        waypoints=mean(r["waypoints"] for r in rows),
        coverage=mean(r["coverage"] for r in rows),
        repeat=avg(r["repeat"] for r in rows),
        crop_coverage=mean(r["crop_coverage"] for r in rows),
        finds_per_km=ratio(1000 * len(t), sum(r["meters"] for r in rows)),
        timeline=timeline,
        bins=[
            sum(i <= x < i + 10 or i == 80 and x == 90 for x in t)
            for i in range(0, 90, 10)
        ],
    )


def by_draw(rows, fn):
    groups = defaultdict(list)
    for r in rows:
        groups[r["config"]["layout"], r["config"]["seed"]].append(fn(r))
    assert len(groups) == 100 and all(len(v) == 3 for v in groups.values())
    return np.array([mean(groups[k]) for k in sorted(groups)], dtype=float).reshape(
        5, 20
    )


def interval(a, indices):
    boot = a[np.arange(5)[None, :, None], indices].mean(axis=(1, 2))
    return [float(i) for i in np.percentile(boot, [2.5, 97.5])]


def contrast(rows, control, indices, rng):
    out = {}
    signs = rng.choice([-1, 1], (20000, 100))
    for key, fn in dict(
        rmst=lambda r: 90 if r["first"] is None else r["first"],
        rate=lambda r: r["found"],
        coverage=lambda r: r["coverage"],
    ).items():
        a = by_draw(rows, fn) - by_draw(control, fn)
        diff = float(a.mean())
        p = (
            1 + int(np.sum(np.abs(signs @ a.ravel() / 100) >= abs(diff) - 1e-12))
        ) / 20001
        out[key] = dict(difference=diff, interval=interval(a, indices), sign_p=p)
        if key == "coverage" and a.std() > 0:
            sw = stats.shapiro(a.ravel()).pvalue
            out[key]["shapiro_p"] = float(sw)
            if sw >= 0.05:
                test = stats.ttest_rel(
                    by_draw(rows, fn).ravel(), by_draw(control, fn).ravel()
                )
                out[key].update(
                    paired_t=float(test.statistic), df=99, t_p=float(test.pvalue)
                )
    return out


def cohort(table, group, indices, rng):
    result = {}
    for a, rows in table[group].items():
        d = collapse(rows)
        d["interval"] = interval(by_draw(rows, lambda r: r["found"]), indices)
        d["restricted_ci"] = interval(
            by_draw(rows, lambda r: 90 if r["first"] is None else r["first"]), indices
        )
        d["conditions"] = {
            w: collapse([r for r in rows if r["config"]["condition"] == w])
            for w in ["clear", "dusk", "haze"]
        }
        d["crowd"] = {
            str(j): collapse([r for r in rows if r["config"]["crowd"] == j])
            for j in range(3)
        }
        d["contrasts"] = {
            k: contrast(rows, table[group][k], indices, rng)
            for k in ["grid", a.split("_")[0], "mcts"]
            if k != a
        }
        result[a] = d
    return result


def ai_summary(pos, neg):
    correct = sum(r["found"] for r in pos)
    fp = sum(bool(r["false"]) for r in neg)
    flights = confusion(correct, len(neg) - fp, fp, len(pos) - correct)
    events = [r["events"][0] for r in pos]
    visible = [e for e in events if e["physical"] is not None]
    delays = [e["alert"] - e["physical"] for e in visible if e["alert"] is not None]
    met = sum(0 <= d <= 30 for d in delays)
    nfalse = sum(r["false"] for r in neg)
    minutes = sum(r["elapsed"] for r in neg) / 60
    return dict(
        flights=flights,
        visible=len(visible),
        within30=met,
        within30_visible=ratio(met, len(visible)),
        within30_all=ratio(met, len(events)),
        mean_visibility_to_alert=avg(delays),
        normal_false=nfalse,
        normal_minutes=minutes,
        normal_false_per_min=ratio(nfalse, minutes),
        mean_recognition=avg(
            e["confirmed"] - e["physical"]
            for e in visible
            if e["confirmed"] is not None
        ),
        mean_delivery=avg(
            e["alert"] - e["confirmed"] for e in events if e["alert"] is not None
        ),
        emergency_false=sum(r["false"] for r in pos),
        categories={
            k: collapse([r for r in pos if r["config"]["target"] == k])
            for k in LABELS
            if k != "normal"
        },
    )


def analyze(folder, out, pilot):
    p, lock = validate()
    rng = np.random.default_rng(5009)
    indices = rng.integers(0, 20, (2000, 5, 20))
    table = defaultdict(lambda: defaultdict(list))
    total = 0
    out.mkdir(exist_ok=True, parents=True)
    with (
        gzip.open(out / "trials.jsonl.gz", "xt") as log,
        (out / "flights.csv").open("x") as csvfile,
    ):
        writer = csv.writer(csvfile)
        writer.writerow(
            "key group mode strategy layout seed weather crowd target total found first_s timeout physical_s crop_s sufficient_s predicted_s confirmed_s delivered_s false_alerts meters coverage repeat wall_ms".split()
        )
        for key, group, c, a in design(p):
            with gzip.open(locate(folder, key)) as f:
                line = f.read()
                row = json.loads(line)
            assert (
                row["lock"] == lock
                and row["key"] == key
                and row["config"] == c.model_dump(mode="json")
                and row["algorithm"] == a
                and row["group"] == group
            )
            assert (
                row["total"] == c.count
                and row["found"] + sum(e["miss"] for e in row["events"]) == row["total"]
            )
            assert row["first"] is None or row["first"] <= 90
            table[group][a].append(row)
            log.write(line.decode() + "\n")
            e = (row["events"] or [{}])[0]
            writer.writerow(
                [
                    key,
                    group,
                    row["mode"],
                    a,
                    c.layout,
                    c.seed,
                    c.condition,
                    c.crowd,
                    c.target,
                    c.count,
                    row["found"],
                    row["first"],
                    row["timeout"],
                    *[
                        e.get(k)
                        for k in (
                            "physical",
                            "crop",
                            "sufficient",
                            "predicted",
                            "confirmed",
                            "alert",
                        )
                    ],
                    row["false"],
                    row["meters"],
                    row["coverage"],
                    row["repeat"],
                    row["wall_ms"],
                ]
            )
            total += 1
    assert total == 6300
    for group in ("uniform", "transfer", "hazard"):
        for variants in zip(*table[group].values(), strict=True):
            first = variants[0]
            assert all(
                r["config"] == first["config"]
                and r["samples"][0]["position"] == first["samples"][0]["position"]
                and r["events"][0]["cell"] == first["events"][0]["cell"]
                for r in variants
            )
    for a in ALGORITHMS:
        for x, y, z in zip(
            table["uniform"][a], table["transfer"][a], table["negative"][a], strict=True
        ):
            routes = [
                [(s["position"], s["yaw"], s["t"]) for s in row["samples"]]
                for row in (x, y, z)
            ]
            assert routes[0] == routes[1] == routes[2]
    pos = sum(table["hazard"].values(), [])
    neg = sum(table["ordinary"].values(), [])
    result = dict(
        total=total,
        lock=lock,
        uniform=cohort(table, "uniform", indices, rng),
        transfer=cohort(table, "transfer", indices, rng),
        hazard=cohort(table, "hazard", indices, rng),
        ai=ai_summary(pos, neg),
        frame=frame_stats(pos + neg),
        controls=sum(map(len, table["negative"].values())),
    )
    result["ai_by_algorithm"] = {
        a: ai_summary(table["hazard"][a], table["ordinary"][a]) for a in ALGORITHMS[:3]
    }
    groups = defaultdict(list)
    with pilot.open() as f:
        for line in f:
            row = json.loads(line)
            if row["config"]["layout"] != 302:
                continue
            q = row["policy"]
            groups[
                (q["hit"], q["false"], q["iterations"], q["depth"], row["algorithm"])
            ].append(row)
    result["sensitivity"] = [
        dict(
            setting=k,
            n=len(v),
            found=sum(r["found"] for r in v),
            total=sum(r["total"] for r in v),
            coverage=mean(r["coverage"] for r in v),
            planning_ms=mean(r["planning_ms"] for r in v),
        )
        for k, v in groups.items()
    ]
    save(out / "stats.json", result)
    for group in ("uniform", "transfer", "hazard"):
        for k, v in result[group].items():
            print(group, k, v["found"], v["rmst"], v["coverage"], v["interval"])
    print(result["ai"]["flights"], result["frame"]["matrix"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for name in ("folder", "out", "pilot"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    analyze(args.folder, args.out, args.pilot)
