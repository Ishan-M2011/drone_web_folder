"""Operator-only. Freeze licensed excerpts with every presentation timestamp checked."""

from datetime import datetime, timezone
from flight_lab.core import ROOT, MODEL, TIME_RULE, LABELS, read, save, digest
from flight_lab.media import describe, source
from flight_lab.study import FROZEN
import argparse


def specs(study):
    items = []
    for key in ["a", "b"] if study else LABELS:
        path = source(key, study)
        item = read(path.with_suffix(".json"))
        required = [
            "title",
            "location",
            "date",
            "author",
            "source",
            "license",
            "license_url",
            "description",
            "acquisition",
            "original_sha256",
        ]
        if study:
            required += ["event", "flight", "independence", "label"]
        if key != item["id"] or any(not item.get(k) for k in required):
            raise ValueError(f"Incomplete evidence for {key}")
        item.update(describe(path))
        items.append(item)
    return items


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("task", choices=("library", "study"))
    args = ap.parse_args()
    library = ROOT / "protocols" / "library.json"
    if args.task == "library":
        if FROZEN.exists():
            raise SystemExit("Library is frozen for this study")
        save(library, specs(False))
    else:
        if FROZEN.exists():
            raise SystemExit("Existing freeze preserved")
        clips = specs(True)
        assert {i["label"] for i in clips} == {"normal", "flooded_areas"}
        assert len({x["original_sha256"] for x in read(library) + clips}) == 7
        save(
            FROZEN,
            dict(
                version="1.0",
                locked_utc=datetime.now(timezone.utc).isoformat(),
                timing=TIME_RULE,
                model=MODEL,
                protocol=(ROOT / "protocols" / "scoring.md").read_text(),
                demo_manifest_sha256=digest(library.read_bytes()),
                clips=clips,
            ),
        )
        print("Frozen", digest(FROZEN.read_bytes()))
