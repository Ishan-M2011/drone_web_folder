"""Immutable per-trial records. Run single-process, resume only under identical source."""

from pathlib import Path
from itertools import product
import argparse, json, gzip, os
from flight_lab.trial import execute, ALGORITHMS
from flight_lab.geometry import Setup
from flight_lab.core import digest, ROOT, ASSETS, ONNX, read
from flight_lab.model import sha256_file

LOCK = ROOT / "protocols" / "evaluation.json"
SOURCES = [
    "flight_lab/" + s + ".py"
    for s in (
        "core",
        "model",
        "engine",
        "navigation",
        "geometry",
        "policy",
        "world",
        "trial",
        "render",
    )
] + ["tools/batch.py", "research/evaluation.md", "requirements.txt"]


def identity():
    return dict(
        files={s: sha256_file(ROOT / s) for s in SOURCES},
        seattle=sha256_file(ASSETS / "research" / "seattle.json"),
        onnx=ONNX,
        layouts=["urban", "forest", "park", "beach", "highway"],
        conditions=["clear", "haze", "dusk"],
        paired_draws=20,
        base_seed=93811,
        layout_base=8260,
    )


def design(p):
    for group in ("uniform", "transfer", "negative", "hazard", "ordinary"):
        ai = group in ("hazard", "ordinary")
        for i, terrain in enumerate(p["layouts"]):
            for j in range(p["paired_draws"]):
                for w in p["conditions"]:
                    cfg = Setup(
                        terrain=terrain,
                        n=20,
                        layout=p["layout_base"] + i,
                        condition=w,
                        seed=p["base_seed"] + i * 100 + j + (1000 if ai else 0),
                        count=int(group not in ("negative", "ordinary")),
                        crowd=j % 3,
                        target=[
                            "fire",
                            "flooded_areas",
                            "traffic_incident",
                            "collapsed_building",
                        ][j % 4]
                        if ai
                        else "person",
                    )
                    for a in ALGORITHMS[:3] if ai else ALGORITHMS:
                        yield f"{group}-{i}-{j:02}-{w}-{a}", group, cfg, a


def validate(lock=LOCK):
    p = identity()
    if read(lock) != p:
        raise RuntimeError("Protocol change requires a different version and output")
    return p, sha256_file(lock)


def locate(out, key):
    return out / key.split("-")[0] / (key + ".json.gz")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.freeze:
        with LOCK.open("x") as f:
            json.dump(identity(), f, sort_keys=True, indent=2)
        print(sha256_file(LOCK))
        return
    p, sha = validate()
    print("Campaign", sha, flush=True)
    counter = 0
    cache = {}
    last = None
    for key, group, cfg, a in design(p):
        target = locate(args.out, key)
        counter += 1
        if counter % 150 == 1:
            print(counter, key, flush=True)
        if target.is_file():
            with gzip.open(target) as f:
                row = json.load(f)
            if not (
                row["lock"] == sha
                and row["key"] == key
                and row["config"] == cfg.model_dump(mode="json")
                and row["algorithm"] == a
                and row["group"] == group
            ):
                raise ValueError(key)
            continue
        if args.verify:
            raise ValueError("Missing " + key)
        if last != (cfg.layout, cfg.crowd):
            cache = {}
            last = cfg.layout, cfg.crowd
        row = execute(
            cfg,
            a,
            "ai" if group in ("hazard", "ordinary") else "search",
            transfer=group == "transfer",
            detail=False,
            cache=cache,
        )
        row.update(group=group, key=key, lock=sha)
        data = gzip.compress(
            json.dumps(row, allow_nan=False, separators=(",", ":")).encode(),
            compresslevel=4,
            mtime=0,
        )
        target.parent.mkdir(exist_ok=True, parents=True)
        tmp = target.with_suffix("." + str(os.getpid()) + ".tmp")
        tmp.write_bytes(data)
        os.link(tmp, target)
        tmp.unlink()
    print("Complete", counter)


if __name__ == "__main__":
    main()
