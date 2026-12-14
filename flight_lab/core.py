"""Shared pinned contracts, independent of any one installation."""

import json, os, hashlib
from pathlib import Path
from functools import lru_cache
from .model import Classifier, sha256_file, PREPROCESS
from .packs import Pack

ROOT = Path(__file__).resolve().parent.parent
ASSETS = Path(os.environ.get("AIDER_ASSETS", ROOT / "assets")).resolve()
BUILD = ROOT / "build"
ONNX = "2c6605dca4efbce148ffa76c7a3346a2ae262697a4e26469ea7d251c6dac7b7b"
CHECKPOINT = "f1dfdb4f35c2a2a7bdcc9ca2c5330a8f7527e268ee2eed4559dbc42aa903dd56"
LABELS = ["collapsed_building", "fire", "flooded_areas", "normal", "traffic_incident"]
PIN = "c668701126559ef97772431f407347f691e778a2"
NORTH = "14155c95aa7bf772dac4d8356405db6c31a4c022"
ARCHIVES = {
    (0, "v1"): "36719d0b1c6242a3",
    (0, "v2"): "ae63e7bf9993419a",
    (180, "v1"): "270173b742454f62",
    (180, "v2"): "2e453027b40443c3",
}
TIME_RULE = dict(sample_s=1, delay_s=0.25, confidence=0.75, confirmations=2)
MODEL = dict(
    sha256=ONNX, source_sha256=CHECKPOINT, labels=LABELS, preprocessing=PREPROCESS
)


def read(path):
    return json.loads(path.read_bytes())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(
        json.dumps(obj, indent=2, allow_nan=False, ensure_ascii=False) + "\n"
    )


@lru_cache
def model():
    path = ASSETS / "emergency_verified.onnx"
    if sha256_file(path) != ONNX:
        raise ValueError("Wrong ONNX artifact")
    c = Classifier(path)
    if (
        any(c.info[k] != v for k, v in MODEL.items())
        or c.info["parity"]["reference_count"] != 10
    ):
        raise ValueError("Wrong classifier identity or parity record")
    return c


@lru_cache
def pack():
    p = Pack(ASSETS / "pack")
    h = hashlib.sha256()
    for f in sorted(p.path.rglob("*")):
        if f.is_file() and f.name != "pack.json":
            h.update(f.relative_to(p.path).as_posix().encode())
            h.update(hashlib.sha256(f.read_bytes()).digest())
    if (
        p.digest != "0c7d350bb965604d4d2fb728e045b98456c266bd309a5029a3196fc90bbe2858"
        or h.hexdigest()
        != "374652ed633e3c813be886b5b08c96532c9d6bd9928facd50cb319d73b9ad22e"
    ):
        raise ValueError("Pack, evaluator or viewpoint bytes changed")
    return p
