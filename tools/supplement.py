"""Build a versioned supplemental data archive. Source and assets are separate."""

import argparse
from pathlib import Path
import zipfile
import gzip
from PIL import Image
from flight_lab.core import ROOT, ASSETS, digest, read, save
from flight_lab.model import sha256_file

DATA = ASSETS / "research"


def verify(folder):
    patrol = read(folder / "patrol.json")
    receipt = read(ROOT / "protocols" / "patrol-lock.json")
    assert (
        patrol["receipt"] == receipt
        and sha256_file(folder / "blind-lock.json") == receipt["sha256"]
    )
    assert patrol["scoring_started_utc"] > receipt["locked_utc"]
    assert read(folder / "stats.json")["lock"] == sha256_file(
        ROOT / "protocols" / "evaluation.json"
    )
    assert read(folder / "stats.json")["total"] == 6300
    for k, r in patrol["flights"].items():
        if not k.startswith("P"):
            continue
        spec = r["spec"]
        assert sha256_file(folder / spec["file"]) == spec["sha256"]
        assert sha256_file(folder / spec["pts_file"]) == spec["pts_sha256"]
        for s in r["samples"]:
            with Image.open(folder / "crops" / k / (str(s["frame"]) + ".png")) as crop:
                assert digest(crop.tobytes()) == s["crop_rgb_sha256"]


def package(dest):
    verify(DATA)
    with zipfile.ZipFile(dest, "x") as z:
        files = {}
        for file in sorted(DATA.rglob("*")):
            if not file.is_file() or file.name == ".DS_Store":
                continue
            key = file.relative_to(DATA).as_posix()
            ext = file.suffix
            if file.is_symlink() or ext not in (
                ".json",
                ".jsonl",
                ".csv",
                ".gz",
                ".jpg",
                ".png",
                ".mp4",
            ):
                raise ValueError(key)
            if ext in (".json", ".jsonl", ".csv", ".gz"):
                with gzip.open(file) if ext == ".gz" else file.open("rb") as f:
                    for line in f:
                        if any(
                            v in line
                            for v in (b"/Users/", b"ghp_", b"github_pat_", b"Bearer ")
                        ):
                            raise ValueError(key)
            files[key] = sha256_file(file)
            z.write(
                file,
                key,
                compress_type=zipfile.ZIP_DEFLATED
                if ext in (".json", ".csv", ".jsonl")
                else zipfile.ZIP_STORED,
            )
    # Pin a compact content manifest including exact crop and recording identities.
    save(
        dest.with_suffix(".json"),
        dict(name=dest.name, sha256=sha256_file(dest), files=files),
    )
    print(len(files), sha256_file(dest), dest.stat().st_size)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("dest", type=Path)
    package(p.parse_args().dest)
