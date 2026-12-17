"""Read-only receipt, archive and installed binary audit. No extraction or unpickling."""

import csv
import hashlib
import json
import re
from zipfile import ZipFile

from flight_lab.generations import ROOT, G, LOCK, verified, check_files, recipe


RECEIPT = "53532302d82c983da858313fad84d70543122f259ab661c807053292c0d6e79b"


def audit():
    delivery = G / "delivery"
    receipt = verified(delivery / "Delivery receipt.txt", RECEIPT).read_text()
    files = re.findall(r"^([a-f0-9]{64})  (.+)$", receipt, re.MULTILINE)
    if len(files) != 5:
        raise ValueError("Expected five delivered files")
    for sha, name in files:
        verified(delivery / name, sha)
    check_files(LOCK["files"])
    if recipe()["selected"] != "region":
        raise ValueError("Selected system changed")
    for name in ("decision.json", "system-lock.json"):
        if LOCK["files"]["exports/gen3/" + name] not in receipt:
            raise ValueError("Wrong study locks")
    names = {v["path"]: v["sha256"] for v in LOCK["graphs"].values()}
    with (G / "receipts/models.csv").open() as f:
        rows = list(csv.DictReader(f))
    if {v["key"] for v in rows} != {
        "scene",
        "shared",
        "flood",
        "fire",
        "damage",
        "road",
    } or len(rows) != 6:
        raise ValueError("Incomplete model receipt")
    parity = {}
    for row in rows:
        if names[row["graph"]] != row["onnx_sha256"]:
            raise ValueError(row["graph"])
        names[row["checkpoint"]] = row["torch_sha256"]
        parity[row["key"]] = int(row["parity_checks"])
    for path, sha in names.items():
        verified(ROOT / path, sha)
    archives = {}
    for name in ("Research kit.zip", "Evidence tables.zip"):
        with ZipFile(delivery / name) as z:
            bad = z.testzip()
            if bad is not None:
                raise ValueError(f"Damaged member {bad}")
            archives[name] = len(z.infolist())
            if name == "Research kit.zip":
                # The prior MobileNetV3 ONNX is installed separately.
                matches = {
                    k: v for k, v in names.items() if not k.startswith("exports/mnv3/")
                }
                for key, sha in json.loads((G / "decision.json").read_bytes())[
                    "code"
                ].items():
                    verified(ROOT / "research/gen3" / key, sha)
                    matches[
                        (ROOT / "research/gen3" / key)
                        .resolve()
                        .relative_to(ROOT)
                        .as_posix()
                    ] = sha
                for key, sha in matches.items():
                    with z.open(key) as source:
                        if hashlib.file_digest(source, "sha256").hexdigest() != sha:
                            raise ValueError(
                                f"Installed copy differs from the kit for {key}"
                            )
    return dict(
        delivered_files=len(files),
        archive_members=archives,
        graphs=len(LOCK["graphs"]),
        checkpoints=len(rows),
        archived_export_checks=parity,
        kit_matches=len(matches),
    )


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
