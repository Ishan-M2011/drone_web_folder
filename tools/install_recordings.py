"""Install additional flights offline, or fetch their pinned renditions."""

import argparse
import os
import re
import shutil
import ssl
import subprocess
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urljoin

import certifi

from flight_lab import recordings
from flight_lab.core import ROOT
from flight_lab.model import sha256_file

INTAKE = ROOT / "exports" / "cloud-intake"
ADDITIONS = {
    key: row for key, row in recordings._RECORDINGS.items() if "download" in row
}


def _check(path, spec):
    if path.stat().st_size != spec["bytes"] or sha256_file(path) != spec["sha256"]:
        raise ValueError(f"Unexpected content in {path.name}")


def _fetch(url, path, limit):
    request = Request(url, headers={"User-Agent": "AiderFlightLab/1.0"})
    context = ssl.create_default_context(cafile=certifi.where())
    with (
        urlopen(request, timeout=60, context=context) as response,
        path.open("xb") as out,
    ):
        if not response.url.startswith("https://"):
            raise ValueError("Insecure redirect")
        while block := response.read(1024 * 1024):
            limit -= len(block)
            if limit < 0:
                raise ValueError("Source larger than expected")
            out.write(block)


def _copy_stream(source, dest, start=0, count=None):
    # The runtime and copying a ready-made clip do not invoke FFmpeg.
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-threads",
        "1",
        "-protocol_whitelist",
        "file",
    ]
    if start:
        cmd.extend(["-ss", str(start)])
    cmd.extend(["-i", str(source)])
    if count:
        cmd.extend(["-frames:v", str(count)])
    cmd.extend(["-map", "0:v:0", "-an", "-c:v", "copy"])
    if dest.suffix == ".webm":
        cmd.extend(["-map_metadata", "-1", "-fflags", "+bitexact"])
    else:
        cmd.extend(["-movflags", "+faststart"])
    subprocess.run(cmd + [str(dest)], check=True)


def _excerpt(row, raw, dest):
    _check(raw, row["download"])
    _copy_stream(raw, dest, row["source_start_s"], row["frames"])


def _download(row, dest):
    spec = row["download"]
    if spec["sha256"] == row["sha256"]:
        _fetch(spec["url"], dest, spec["bytes"])
        return
    raw = dest.parent / ("source" + dest.suffix)
    if "playlist_sha256" in spec:
        # The Key Bridge release uses a static VOD variant. Keep FFmpeg offline
        # and resolve only the pinned playlist's relative transport segments.
        playlist = dest.parent / "source.m3u8"
        _fetch(spec["url"], playlist, 65536)
        if sha256_file(playlist) != spec["playlist_sha256"]:
            raise ValueError("The reviewed HLS playlist has changed")
        for name in playlist.read_text().splitlines():
            if not name or name.startswith("#"):
                continue
            if not re.fullmatch(r"[A-Za-z0-9_-]+\.ts", name):
                raise ValueError("Unexpected HLS segment")
            _fetch(urljoin(spec["url"], name), dest.parent / name, 16 * 1024 * 1024)
        _copy_stream(playlist, raw)
    else:
        _fetch(spec["url"], raw, spec["bytes"])
    _excerpt(row, raw, dest)


def install(id, source=INTAKE, download=False):
    """Verify before publication. Never replace existing files or archived clips."""
    row = ADDITIONS[id]
    try:
        return recordings.path_for(id)
    except FileNotFoundError:
        pass
    target = recordings.ASSETS / "recordings"
    if target.is_symlink():
        raise ValueError("Refusing to write through a symlink")
    target.mkdir(exist_ok=True, parents=True)
    name = row["filename"]
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        staged = Path(tmp) / name
        folders = (source, source / "government", source / "work", source / "footage")

        def find(filename):
            return next(
                (d / filename for d in folders if (d / filename).is_file()), None
            )

        original = row["download"].get("original_filename")
        if local := find(name):
            shutil.copyfile(local, staged)
        elif original and (raw := find(original)):
            _excerpt(row, raw, staged)
        elif download:
            _download(row, staged)
        else:
            raise FileNotFoundError(
                f"Missing offline file {name}. Supply --source or --download."
            )
        _check(staged, row)
        os.link(staged, target / name)
    return recordings.path_for(id)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, default=INTAKE, help="Offline directory or intake root"
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="Fetch missing additions from public sources",
    )
    parser.add_argument(
        "--only", choices=sorted(ADDITIONS), action="append", help="Install a subset"
    )
    parser.add_argument(
        "--check", action="store_true", help="Verify installed media without writing"
    )
    options = parser.parse_args()
    selected = options.only or (recordings._RECORDINGS if options.check else ADDITIONS)
    failures = []
    for id in selected:
        try:
            path = (
                recordings.path_for(id)
                if options.check
                else install(id, options.source, options.download)
            )
            print(f"{id}  {path.name}  OK")
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            failures.append(f"{id}  {error}")
    if failures:
        parser.exit(1, "\n".join(failures) + "\n")


if __name__ == "__main__":
    main()
