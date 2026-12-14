"""Render and clean checkout build. Fail closed if any reviewed bytes change."""

import os, ssl, shutil, tempfile, urllib.request, zipfile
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
            token = os.getenv("AIDER_ASSET_TOKEN")
            if not token:
                raise RuntimeError(
                    "Supply AIDER_ASSET_TOKEN for the private GitHub release or AIDER_BUNDLE for an offline build."
                )
            url = (
                "https://api.github.com/repos/Ishan-M2011/safety_drone_model/releases/assets/"
                + str(int(lock["asset_id"]))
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
            file = Path(tmp) / "assets.zip"
            with opener.open(request, timeout=180) as response, file.open("wb") as out:
                shutil.copyfileobj(response, out)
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
