"""Render and clean checkout build. Fail closed if any reviewed bytes change."""

import json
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


REPO = "Ishan-M2011/safety_drone_model"
API = f"https://api.github.com/repos/{REPO}"
ACCESS_HELP = (
    f"Check the fine-grained token's Repository access includes {REPO} "
    "(the private asset repository). Set Contents to Read-only. "
    "Save the token as AIDER_ASSET_TOKEN in Render Environment, then rebuild."
)


class AssetError(RuntimeError):
    """A safe build error. Never include headers, response bodies or signed URLs."""


def asset_token():
    value = os.environ.get("AIDER_ASSET_TOKEN", "").strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1].strip()
    parts = value.split(maxsplit=1)
    if len(parts) == 2 and parts[0].lower() in {"bearer", "token"}:
        value = parts[1].strip()
    if not value:
        raise AssetError("Missing AIDER_ASSET_TOKEN. " + ACCESS_HELP)
    if not value.isascii() or not value.isprintable() or " " in value or "=" in value:
        raise AssetError(
            "Invalid AIDER_ASSET_TOKEN format. Paste only the GitHub token value."
        )
    return value


def github_request(endpoint, token, binary=False):
    request = urllib.request.Request(
        API + endpoint,
        headers={
            "Accept": "application/octet-stream"
            if binary
            else "application/vnd.github+json",
            "User-Agent": "AIDER-Flight-Lab-build",
        },
    )
    request.add_unredirected_header("Authorization", "Bearer " + token)
    return request


def release_asset(opener, token, name, expected_hash):
    """Recover an asset re-uploaded under a new ID, without relaxing the hash pin."""
    tag = read(ROOT / "protocols" / "assets.json")["release_tag"]
    try:
        with opener.open(
            github_request(f"/releases/tags/{tag}", token), timeout=30
        ) as response:
            release = json.load(response)
    except HTTPError as exc:
        if exc.code != 404:
            raise
        exc.close()
        # Metadata access accompanies a fine-grained token's selected repositories.
        try:
            with opener.open(github_request("", token), timeout=30):
                pass
        except HTTPError as repo_error:
            if repo_error.code != 404:
                raise
            repo_error.close()
            raise AssetError(
                f"GitHub 404. This Render build cannot see {REPO}. " + ACCESS_HELP
            ) from None
        raise AssetError(
            f"GitHub 404. The repository is visible, but the release {tag} is unavailable. "
            "Check the release tag and Contents read access."
        ) from None
    for asset in release.get("assets", []):
        if asset["name"] == name and asset["state"] == "uploaded":
            if asset.get("digest") and asset["digest"] != "sha256:" + expected_hash:
                raise AssetError(
                    f"Release checksum changed for {name}. Refusing the replacement."
                )
            return int(asset["id"])
    raise AssetError(f"Release {tag} is readable but is missing {name}.")


def download_asset(lock, name, file):
    token = asset_token()
    opener = urllib.request.build_opener(
        SafeRedirect(),
        urllib.request.HTTPSHandler(
            context=ssl.create_default_context(cafile=certifi.where())
        ),
    )
    asset_id = int(lock["asset_id"])
    print(f"Fetching {name} from {REPO}", flush=True)

    def fetch(ident):
        request = github_request(f"/releases/assets/{ident}", token, binary=True)
        with opener.open(request, timeout=180) as response, file.open("wb") as out:
            shutil.copyfileobj(response, out)
            expected = response.headers.get("Content-Length")
            if expected and out.tell() != int(expected):
                raise ConnectionError("Incomplete release download")

    for attempt in range(3):
        try:
            try:
                fetch(asset_id)
            except HTTPError as error:
                if error.code != 404:
                    raise
                error.close()
                asset_id = release_asset(opener, token, name, lock["sha256"])
                fetch(asset_id)
            return
        except HTTPError as error:
            error.close()
            if error.code == 401:
                raise AssetError(
                    "GitHub rejected AIDER_ASSET_TOKEN (401). Replace the invalid or expired token and rebuild."
                ) from None
            if (
                error.code == 403
                and error.headers
                and error.headers.get("X-RateLimit-Remaining") == "0"
            ):
                raise AssetError(
                    "GitHub API rate limit reached. Rebuild after the limit resets."
                ) from None
            if error.code in (403, 404):
                raise AssetError(
                    f"GitHub could not serve {name} (HTTP {error.code}). " + ACCESS_HELP
                ) from None
            if error.code not in (408, 429, 500, 502, 503, 504):
                raise AssetError(
                    f"GitHub returned HTTP {error.code} while downloading {name}."
                ) from None
        except (URLError, ConnectionError, TimeoutError, IncompleteRead):
            pass
        if attempt == 2:
            raise AssetError(
                f"Could not download {name} after three attempts. Check connectivity and retry."
            )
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
            download_asset(lock, "study-results.json", file)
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
            download_asset(lock, "flight-lab-v1.zip", file)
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


def install_research():
    """Only accept the published bundle or an equivalent fully checked local copy."""
    lock = read(ROOT / "protocols" / "research-assets.json")
    target = ASSETS / "research"

    def ready():
        return all(
            (target / name).is_file() and sha256_file(target / name) == sha
            for name, sha in lock["files"].items()
        )

    if ready():
        return
    sibling = (
        Path(os.environ["AIDER_BUNDLE"]).parent / lock["name"]
        if "AIDER_BUNDLE" in os.environ
        else ASSETS / lock["name"]
    )
    with tempfile.TemporaryDirectory() as directory:
        override = os.getenv("AIDER_RESEARCH_BUNDLE")
        if override or sibling.is_file():
            file = Path(override) if override else sibling
        else:
            file = Path(directory) / lock["name"]
            download_asset(lock, lock["name"], file)
        if sha256_file(file) != lock["sha256"]:
            raise ValueError("Incorrect research bundle checksum")
        with zipfile.ZipFile(file) as z:
            if sorted(z.namelist()) != sorted(lock["files"]):
                raise ValueError("Unexpected research bundle")
            for name, sha in lock["files"].items():
                path = (target / name).resolve()
                if not path.is_relative_to(target.resolve()):
                    raise ValueError("Unexpected research path")
                if path.is_file():
                    if sha256_file(path) == sha:
                        continue
                    raise ValueError(
                        "Different local research record at "
                        + name
                        + ". Keep the original and use a clean asset directory."
                    )
                path.parent.mkdir(exist_ok=True, parents=True)
                with (
                    z.open(name) as inp,
                    tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out,
                ):
                    shutil.copyfileobj(inp, out)
                temp = Path(out.name)
                if sha256_file(temp) != sha:
                    raise ValueError("Incorrect received research record")
                temp.replace(path)
    if not ready():
        raise ValueError("Missing research files")


def build():
    install()
    install_research()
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
            research=digest((ROOT / "protocols" / "research-assets.json").read_bytes()),
            assets=digest((ROOT / "protocols" / "assets.json").read_bytes()),
        ),
    )
    print("Flight Lab ready")


if __name__ == "__main__":
    try:
        build()
    except AssetError as error:
        raise SystemExit(f"Asset setup failed. {error}") from None
