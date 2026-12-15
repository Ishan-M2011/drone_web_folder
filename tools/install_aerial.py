"""Install the ten aerial scenes from the local intake or the original HTTPS sources."""

import argparse
from functools import lru_cache
import ssl
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from urllib.request import urlopen

if __package__ in ("", None):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flight_lab.aerial_assets import CATALOG, DIRECTORY, ROOT, decode

INTAKE = ROOT / "exports" / "cloud-intake" / "geo"
HOSTS = {"imagery.nationalmap.gov", "stormscdn.ngs.noaa.gov"}


@lru_cache(maxsize=1)
def tls():
    context = ssl.create_default_context()
    if not context.get_ca_certs() and not ssl.get_default_verify_paths().capath:
        # The macOS framework build may ship without a system CA path.
        # Fall back to the same CA bundle pinned for the recordings installer.
        import certifi

        context.load_verify_locations(cafile=certifi.where())
    return context


def fetch(source):
    url = source["source_url"]
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in HOSTS:
        raise ValueError("Unexpected aerial source URL.")
    with urlopen(url, timeout=45, context=tls()) as response:
        return response.read(source["bytes"] + 1)


def install(*, intake=INTAKE, output=DIRECTORY, offline=False, catalog=CATALOG):
    count = imported = downloaded = 0
    for scene in catalog.values():
        for source in scene["images"]:
            name = Path(source["path"])
            target = output / name
            count += 1
            if target.is_file():
                decode(target.read_bytes(), source)
                continue
            local = intake / name
            if local.is_file():
                data = local.read_bytes()
                imported += 1
            elif offline:
                raise FileNotFoundError(f"No intake copy for {name}.")
            else:
                data = fetch(source)
                downloaded += 1
            # A newer mosaic at the same URL must never silently replace the pinned view.
            decode(data, source)
            target.parent.mkdir(exist_ok=True, parents=True)
            with NamedTemporaryFile(dir=target.parent, delete=False) as stream:
                temp = Path(stream.name)
                stream.write(data)
            try:
                temp.replace(target)
            finally:
                temp.unlink(missing_ok=True)
    return dict(
        scenes=len(catalog), verified=count, imported=imported, downloaded=downloaded
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--offline", action="store_true", help="Never request the public URLs."
    )
    parser.add_argument("--intake", type=Path, default=INTAKE)
    print(install(**vars(parser.parse_args())))
