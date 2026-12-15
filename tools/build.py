"""Render and clean checkout build. Fail closed if any reviewed bytes change."""

import os
import ssl
import shutil
import tempfile
import urllib.request
from urllib.error import HTTPError, URLError
from http.client import IncompleteRead
from time import sleep
import zipfile
from pathlib import Path
import certifi
from flight_lab.core import ASSETS, ROOT, BUILD, read, model, pack, save, digest
from flight_lab.model import sha256_file
from flight_lab.media import describe, source, prepare_demos
from flight_lab.study import frozen
from flight_lab.routes import prepare
from tools.baseline import verify


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise ValueError("Insecure download redirect")
        redirect = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirect:
            redirect.remove_header("Authorization")
        return redirect


def download_asset(asset_id, file):
    token = os.getenv("AIDER_ASSET_TOKEN")
    if not token:
        raise RuntimeError(
            "Supply AIDER_ASSET_TOKEN for the private GitHub release or supply both offline release files."
        )
    url = (
        "https://api.github.com/repos/Ishan-M2011/safety_drone_model/releases/assets/"
        + str(int(asset_id))
    )
    request = urllib.request.Request(
        url, headers={"Accept": "application/octet-stream"}
    )
    request.add_unredirected_header("Authorization", "Bearer " + token)
    opener = urllib.request.build_opener(
        SafeRedirect(),
        urllib.request.HTTPSHandler(
            context=ssl.create_default_context(cafile=certifi.where())
        ),
    )
    for attempt in range(3):
        try:
            with opener.open(request, timeout=180) as response, file.open("wb") as out:
                shutil.copyfileobj(response, out)
                expected = response.headers.get("Content-Length")
                if expected and out.tell() != int(expected):
                    raise ConnectionError("Incomplete release download")
            return
        except (URLError, ConnectionError, TimeoutError, IncompleteRead) as error:
            if isinstance(error, HTTPError) and error.code not in (
                408,
                429,
                500,
                502,
                503,
                504,
            ):
                raise
            if attempt == 2:
                raise
            sleep(2**attempt)


def install_results():
    """Fetch a sealed study replay separately, without re-scoring either flight."""
    lock = read(ROOT / "protocols" / "study-result.json")
    target = BUILD / "study-results.json"
    if target.is_file() and sha256_file(target) == lock["sha256"]:
        return
    offline = os.getenv("AIDER_STUDY_RESULTS")
    sibling = (
        Path(os.environ["AIDER_BUNDLE"]).parent
        if "AIDER_BUNDLE" in os.environ
        else ASSETS
    ) / "study-results.json"
    with tempfile.TemporaryDirectory() as tmp:
        if offline or sibling.is_file():
            file = Path(offline) if offline else sibling
        else:
            file = Path(tmp) / "study-results.json"
            download_asset(lock["asset_id"], file)
        if sha256_file(file) != lock["sha256"]:
            raise ValueError("Invalid frozen study result")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, target)


def install():
    lock = read(ROOT / "protocols" / "assets.json")

    def ready():
        return all(
            (ASSETS / k).is_file() and sha256_file(ASSETS / k) == v
            for k, v in lock["files"].items()
        )

    if ready():
        return
    with tempfile.TemporaryDirectory() as tmp:
        if "AIDER_BUNDLE" in os.environ:
            file = Path(os.environ["AIDER_BUNDLE"])
        else:
            file = Path(tmp) / "assets.zip"
            download_asset(lock["asset_id"], file)
        if sha256_file(file) != lock["sha256"]:
            raise ValueError("Bad asset bundle checksum")
        with zipfile.ZipFile(file) as z:
            if sorted(z.namelist()) != sorted(lock["files"]):
                raise ValueError("Unexpected bundle layout")
            for key in lock["files"]:
                path = (ASSETS / key).resolve()
                if not path.is_relative_to(ASSETS):
                    raise ValueError("Unsafe bundle path")
                path.parent.mkdir(parents=True, exist_ok=True)
                with z.open(key) as s, path.open("wb") as o:
                    shutil.copyfileobj(s, o)
    if not ready():
        raise ValueError("Corrupt asset")


def build():
    install()
    install_results()
    model()
    pack()
    protocol, identity = frozen()
    if (
        protocol["demo_manifest_sha256"]
        != digest((ROOT / "protocols" / "library.json").read_bytes())
        or protocol["protocol"] != (ROOT / "protocols" / "scoring.md").read_text()
    ):
        raise ValueError("Protocol or demo selection changed")
    # Decode timing only. No held-out inference is performed by the build.
    for c in protocol["clips"]:
        if any(c[k] != v for k, v in describe(source(c["id"], True)).items()):
            raise ValueError("Incorrect study flight")
    prepare()
    verify()
    prepare_demos()
    save(
        BUILD / "ready.json",
        dict(
            study=identity,
            assets=digest((ROOT / "protocols" / "assets.json").read_bytes()),
        ),
    )
    print("Flight Lab ready")


if __name__ == "__main__":
    build()
