"""Bind independent, anonymous decisions to the frozen footage before scoring."""

from datetime import datetime, timezone
from pathlib import Path
from hashlib import sha256
from PIL import Image
import argparse
from flight_lab.core import read, digest
from flight_lab.study import AI, AMENDMENT, Submission, canonical, frozen, validate


def seal(root, decisions, filename):
    spec, identity = frozen()
    key = read(root / "key.json")
    choices = read(decisions)
    if key["protocol_sha256"] != identity or set(choices) != set(key["views"]):
        raise ValueError("Missing or unmatched sequence")
    evidence, marks = {}, {}
    for seq, view in key["views"].items():
        if len(seq) != 16 or any(c not in "0123456789abcdef" for c in seq):
            raise ValueError("Unexpected anonymous sequence ID")
        info = choices[seq].copy()
        code = view["clip"]
        mode = view["channel"]
        h = sha256()
        for i in range(view["frames"]):
            with Image.open(root / seq / f"{i:04d}.png") as img:
                if img.mode != "RGB" or img.size != (
                    (960, 540) if mode == "original" else (224, 224)
                ):
                    raise ValueError("Unexpected native pixels")
                h.update(img.tobytes())
        if h.hexdigest() != view["decoded_rgb_sha256"]:
            raise ValueError("Review imagery changed")
        if mode in marks.get(code, {}):
            raise ValueError("Duplicate review")
        marks.setdefault(code, {})[mode] = info.pop("intervals")
        evidence.setdefault(code, {})[mode] = dict(
            sequence=seq,
            source_sha256=view["source_sha256"],
            decoded_rgb_sha256=h.hexdigest(),
            **info,
        )
    sub = Submission(
        protocol_sha256=identity,
        annotations=marks,
        reviewed_blind=True,
        annotation_source=AI,
        seal=dict(
            evidence=evidence,
            locked_utc=datetime.now(timezone.utc),
            amendment_sha256=digest(AMENDMENT.read_bytes()),
        ),
    )
    validate(sub, spec, identity)
    payload = canonical(sub)
    filename.parent.mkdir(parents=True, exist_ok=True)
    with filename.open("xb") as f:
        f.write(payload)
    filename.chmod(0o444)
    print(filename, digest(payload), sub.seal.locked_utc.isoformat(), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("decisions", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    seal(args.directory, args.decisions, args.output)
