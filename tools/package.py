"""Package only explicitly named, licensed runtime assets. No credentials or checkpoints."""

from pathlib import Path
import zipfile, sys
from flight_lab.core import ASSETS, ARCHIVES, LABELS, pack, model, save
from flight_lab.model import sha256_file


def package(dest):
    model()
    p = pack()
    files = [
        ASSETS / "emergency_verified.onnx",
        *p.files.values(),
        *[p.path / x for x in ("pack.json", "map.jpg", "views.json", "evaluator.json")],
    ]
    files += [ASSETS / "baseline" / f"{name}.json" for name in ARCHIVES.values()]
    files += [ASSETS / "video" / f"{i}.mp4" for i in LABELS]
    files += [ASSETS / "study" / f"{i}.mp4" for i in ("a", "b")]
    with zipfile.ZipFile(dest, "x", compression=zipfile.ZIP_STORED) as z:
        for f in sorted(files):
            info = zipfile.ZipInfo(f.relative_to(ASSETS).as_posix())
            info.external_attr = 0o600 << 16
            z.writestr(info, f.read_bytes())
    save(
        dest.with_suffix(".json"),
        dict(
            sha256=sha256_file(dest),
            files={
                f.relative_to(ASSETS).as_posix(): sha256_file(f) for f in sorted(files)
            },
        ),
    )


if __name__ == "__main__":
    package(Path(sys.argv[1]))
