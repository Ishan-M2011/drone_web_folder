"""Reproduce the browser service with local bundles or the existing Render settings."""

import argparse
from pathlib import Path
from . import build, install_aerial, install_recordings, install_people
from flight_lab.recordings import catalog
from flight_lab.core import ASSETS
import os


def prepare(offline=False, media=None, detectors=None, download_extras=False):
    if offline:
        required = ("AIDER_BUNDLE", "AIDER_RESEARCH_BUNDLE", "AIDER_STUDY_RESULTS")
        if any(not os.getenv(k) or not Path(os.environ[k]).is_file() for k in required):
            raise ValueError(
                "Offline builds need both local bundles and the locked study JSON"
            )
        if download_extras:
            raise ValueError("Cannot download in offline mode")
    build.build()
    aerial = (media / "aerial") if media else install_aerial.INTAKE
    print(
        "Verified orthophotos", install_aerial.install(intake=aerial, offline=offline)
    )
    if media or download_extras:
        for key in install_recordings.ADDITIONS:
            install_recordings.install(
                key,
                media / "recordings" if media else install_recordings.INTAKE,
                download_extras,
            )
    if detectors:
        install_people.install(list(install_people.SOURCES), detectors)
    flights = catalog()
    for f in flights:
        if not f["available"] and (
            f["group"] not in ("commons", "government")
            or (ASSETS / "recordings" / f["filename"]).exists()
        ):
            raise ValueError(f"Recording verification failed for {f['id']}")
    print("Verified flights", sum(f["available"] for f in flights))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Require the three explicit local archive paths and local maps",
    )
    parser.add_argument(
        "--media",
        type=Path,
        help="A prepared assets directory with aerial/ and recordings/",
    )
    parser.add_argument(
        "--detectors", type=Path, help="Optional private detector package with receipts"
    )
    parser.add_argument(
        "--download-extras",
        action="store_true",
        help="Use the seven pinned public sources. Requires compatible FFmpeg.",
    )
    try:
        prepare(**vars(parser.parse_args()))
    except (OSError, ValueError, build.AssetError) as exc:
        raise SystemExit(f"Site setup failed. {exc}") from None


if __name__ == "__main__":
    main()
