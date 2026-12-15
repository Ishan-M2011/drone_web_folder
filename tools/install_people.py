"""Verify and install only the private ONNX files already staged by the operator."""

import argparse
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from flight_lab import people

ASSEMBLY = people.ROOT / "exports" / "cloud-intake" / "assembly"
SOURCES = {
    "e00": "01-start/models/land-e00.onnx",
    "land": "03-models/models/land/person_dynamic_fp32.onnx",
    "water": "03-models/models/water/person_dynamic_fp32.onnx",
    "encoder": "03-models/models/aeriform-early/frame_encoder.onnx",
    "temporal": "03-models/models/aeriform-early/temporal_head.onnx",
}


def _read(path):
    return json.loads(path.read_bytes())


def _verify(root, key):
    src = root / SOURCES[key]
    package = root / SOURCES[key].split("/")[0]
    receipt = (
        package / "models" / ("ONNX.json" if key == "e00" else "ADDITIONAL_ONNX.json")
    )
    info = _read(receipt)[src.relative_to(package).as_posix()]
    data = src.read_bytes()
    if info["sha256"] != people.HASHES[key] or info.get(
        "bytes", info.get("size_bytes")
    ) != len(data):
        raise ValueError(f"{key} package receipt mismatch.")
    if key in ("land", "water"):
        for name in ("dynamic_export_parity.json", "dynamic_pipeline_parity.json"):
            parity = _read(src.with_name(name))
            if (
                parity["checkpoint_sha256"] != people.DETECTORS[key]["source_sha256"]
                or parity["onnx_sha256"] != info["sha256"]
                or not parity["results"]
            ):
                raise ValueError(f"{key} export receipt mismatch.")
    if key in ("encoder", "temporal"):
        meta = _read(src.with_name("metadata.json"))
        if (
            meta["labels"] != list(people.ACTIONS)
            or meta["task"] != "single"
            or meta["frames_per_clip"] != 8
            or meta["frame"]
            != {"format": "RGB NCHW float32 in [0,1]", "height": 112, "width": 112}
        ):
            raise ValueError("Aeriform label order or preprocessing mismatch.")
    people.verified_session(key, data)
    return data


def install(keys, source=None):
    """Check every requested artifact before replacing any installed file."""
    files = {key: _verify(source or ASSEMBLY, key) for key in keys}
    folder = people.DIRECTORY
    if not folder.resolve().is_relative_to(people.ROOT):
        raise ValueError("Detector assets must stay inside this checkout.")
    folder.mkdir(parents=True, exist_ok=True)
    for key, data in files.items():
        destination = folder / f"{key}.onnx"
        with NamedTemporaryFile(dir=folder, delete=False) as stream:
            temp = Path(stream.name)
            try:
                stream.write(data)
                stream.flush()
                temp.replace(destination)
            finally:
                temp.unlink(missing_ok=True)
        license_note = people.DETECTORS.get(key, {}).get("license", people.PRIVATE)
        print(key, people.HASHES[key], license_note)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "models",
        nargs="*",
        metavar="MODEL",
        help="e00, land, water, or aeriform (default all)",
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=ASSEMBLY,
        help="Private directory containing the verified package and receipts",
    )
    args = parser.parse_args()
    keys = []
    for model in args.models or [*people.DETECTORS, "aeriform"]:
        if model == "aeriform":
            keys.extend(("encoder", "temporal"))
        elif model in people.DETECTORS:
            keys.append(model)
        else:
            parser.error(f"unknown model {model}")
    install(keys, args.source)


if __name__ == "__main__":
    main()
