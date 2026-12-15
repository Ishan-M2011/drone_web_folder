"""Recompute all 72 predictions and all four comparisons. Export signed-source provenance."""

import argparse
from pathlib import Path
from PIL import Image
from flight_lab.core import pack, model, ARCHIVES, read, save, BUILD, ONNX
from flight_lab.routes import archive, compare, prepare
from flight_lab.model import sha256_file, PARITY_TOLERANCE
import platform


def verify(validation=None):
    p = pack()
    m = model()
    truth = read(p.path / "evaluator.json")
    scores = {}
    assert len(p.files) == len(set(sha256_file(f) for f in p.files.values())) == 72
    for i, path in p.files.items():
        with Image.open(path) as im:
            scores[i] = m.predict(im)["scores"]
        assert max(scores[i], key=scores[i].get) == "normal"
    pairs = []
    for key, row in p.index.items():
        if key[0] != "v1" or not truth["visible"][row["id"]]:
            continue
        ctrl = p.index[("v2", *key[1:])]
        a, b = [scores[r["id"]]["flooded_areas"] for r in (row, ctrl)]
        pairs.append(dict(view=row["id"], control=ctrl["id"], flood=a, wet=b))
    assert len(pairs) == 20 and sum(r["flood"] > r["wet"] for r in pairs) == 9
    errors = []
    matched = 0
    traces = []
    for (heading, variant), name in ARCHIVES.items():
        old = archive(heading, variant)
        new = compare(heading, variant)
        cfg = old["config"]
        assert cfg["model_info"]["sha256"] == ONNX and cfg["pack_digest"] == p.digest
        assert (
            cfg["heading"],
            cfg["variant"],
            cfg["budget_s"],
            cfg["seed"],
            cfg["confidence"],
            cfg["confirmations"],
        ) == (heading, variant, 90, 42, 0.75, 2)
        assert len(old["flights"]) == len(new["flights"]) == 3
        for f, g in zip(old["flights"], new["flights"], strict=True):
            assert f["strategy"] == g["strategy"]
            flood = variant == "v1"
            first = (
                (0 if heading == 0 else 12.8 if f["strategy"] == "greedy" else 5.9)
                if flood
                else None
            )
            for flight in (f, g):
                r = flight["metrics"]
                assert (
                    r["first_visible_s"] == first
                    and r["elapsed_s"] == 90
                    and r["first_correct_s"] is None
                )
                assert (
                    r["timeout"] == r["miss"] == flood
                    and not r["invalid_views"]
                    and not r["false_alerts"]
                )
                assert not any(e.get("alert") for e in flight["events"])
            obs = lambda a: [e for e in a["events"] if e["kind"] == "observation"]
            for a, b in zip(obs(f), obs(g), strict=True):
                assert (
                    a["frame_id"] == b["frame_id"]
                    and a["t"] == b["t"]
                    and a["capture_t"] == b["capture_t"]
                )
                assert a["visible"] == truth["visible"][a["frame_id"]]
                assert (
                    a["winner"] == b["winner"] == "normal"
                    and not a["streak"]
                    and not b["streak"]
                )
                emax = max(
                    abs(a["scores"][k] - s)
                    for sc in (scores[a["frame_id"]], b["scores"])
                    for k, s in sc.items()
                )
                errors.append(emax)
                matched += int(emax == 0)
                if heading == 180 and flood and a["capture_t"] == first:
                    if f["strategy"] == "greedy":
                        assert (
                            a["frame_id"] == "dd0e41d6817d3f54d72e" and a["t"] == 13.05
                        )
                        assert (
                            round(a["original_pct"], 1) == 28.9
                            and round(a["crop_pct"], 1) == 43.3
                        )
                        assert (
                            round(100 * a["scores"]["normal"], 4) == 99.5285
                            and round(100 * a["scores"]["flooded_areas"], 5) == 0.01124
                        )
                    else:
                        assert (
                            round(a["original_pct"], 1) == 12.7
                            and round(a["crop_pct"], 1) == 1.7
                        )
                        assert round(100 * a["scores"]["flooded_areas"], 5) == 0.00240
        save(BUILD / "verification" / f"{name}.json", new)
        traces.append(
            dict(
                id=name,
                origin=old["source_commit"],
                heading=heading,
                scenario=variant,
                flights=[
                    dict(strategy=f["strategy"], **f["metrics"]) for f in old["flights"]
                ],
            )
        )
    assert len(errors) == 191 and max(errors) <= PARITY_TOLERANCE
    report = dict(
        views=72,
        all_normal=True,
        observations=len(errors),
        exact_vectors=matched,
        within_tolerance=sum(e <= PARITY_TOLERANCE for e in errors),
        tolerance=PARITY_TOLERANCE,
        # The assertions above require normal and no confirmation on each replay.
        matching_top_classes=len(errors),
        matching_alert_decisions=len(errors),
        runtime=dict(
            machine=platform.machine(),
            system=platform.system(),
            versions=m.info["versions"],
        ),
        model_sha256=m.info["sha256"],
        pack_digest=p.digest,
        crop_sha256={
            i: read(BUILD / "coverage.json")[i]["crop_rgb_sha256"] for i in scores
        },
        max_abs_delta=max(errors),
        visible_pairs=len(pairs),
        flood_score_increased=9,
        comparisons=traces,
        matched_controls=pairs,
        per_view=scores,
    )
    if validation:
        assert (
            sha256_file(validation)
            == "a87e937b5da16d3cdcc8611e6db30c2637cf5be1f98f3d760f44e4e4e1c743be"
        )
        with Image.open(validation) as im:
            val = m.predict(im)["scores"]
        assert round(val["flooded_areas"] * 100, 4) == 98.7088
        report["historical_validation"] = val
    print(
        "Baseline",
        {
            k: v
            for k, v in report.items()
            if k not in ("per_view", "matched_controls", "comparisons", "crop_sha256")
        },
        flush=True,
    )
    save(BUILD / "verification" / "baseline.json", report)
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--validation", type=Path)
    args = ap.parse_args()
    prepare()
    verify(args.validation)
