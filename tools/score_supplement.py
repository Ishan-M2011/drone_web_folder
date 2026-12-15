"""Score both new locked sources on the two fixed methods. Never overwrite run evidence."""

import argparse
from datetime import datetime, timezone
from statistics import median

from flight_lab.assessment import aggregate, assess, references
from flight_lab.core import ROOT, BUILD, ONNX, read, save
from flight_lab.model import sha256_file
from flight_lab.observations import Observer
from flight_lab.recordings import Flight, catalog


def run(name):
    if not name.replace("-", "").isalnum():
        raise ValueError("Invalid evidence folder")
    path = ROOT / "exports/local" / name
    lock = read(ROOT / "protocols/visibility.json")
    ids = ["ill-river", "austin"]
    refs = references()
    records = {f["id"]: f for f in catalog()}
    for key in ids:
        if key not in refs or refs[key]["lock"] != lock["review_sha256"]:
            raise ValueError(
                "Both registered sources and their locked marks are required"
            )
    private_lock = path.parent / "blind-frames/marks.json"
    if private_lock.exists() and sha256_file(private_lock) != lock["review_sha256"]:
        raise ValueError("Review receipt mismatch")
    path.mkdir(exist_ok=False, parents=True)
    evidence = dict(
        model=ONNX,
        annotation_source=lock["annotation_source"],
        review_sha256=lock["review_sha256"],
        protocol_sha256=sha256_file(ROOT / "research/live-protocol.md"),
        start=datetime.now(timezone.utc).isoformat(),
        hz=1,
        threshold=0.75,
        confirmations=2,
        delay_s=0.25,
        methods={},
    )
    for mode in ("center", "multi"):
        latencies, flights = [], []
        for key in ids:
            record = records[key]
            observer = Observer(mode, 0.75, 2)
            rows = []
            with Flight(key, 1) as flight:
                for frame, time_s, index in flight:
                    row = observer.inspect(frame, time_s, limit=record["duration_s"])[0]
                    assert time_s == refs[key]["pts"][index]
                    rows.append(dict(**row, frame=index))
                    latencies.append(row["inference_ms"])
            score = assess(record, rows)
            flights.append(dict(id=key, source_sha256=record["sha256"], **score))
            save(
                path / f"{mode}-{key}.json",
                dict(record=record, observations=rows, score=score),
            )
        summary = aggregate(flights)
        summary.update(median_ms=median(latencies), samples=len(latencies))
        evidence["methods"][mode] = dict(summary=summary, flights=flights)
        print(mode, summary, flights[0]["events"])
    evidence["end"] = datetime.now(timezone.utc).isoformat()
    save(path / "summary.json", evidence)
    for file in path.glob("*.json"):
        file.chmod(0o444)
    (path / "SHA256SUMS").write_text(
        "".join(f"{sha256_file(p)}  {p.name}\n" for p in sorted(path.glob("*.json")))
    )
    save(BUILD / "new-pilot.json", evidence)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--name",
        default=datetime.now(timezone.utc).strftime("supplement-%Y%m%dT%H%M%S"),
    )
    run(parser.parse_args().name)
