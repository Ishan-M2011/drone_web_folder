"""Verify a local flight manifest, then append private records one recording at a time."""

import argparse
import ipaddress
import socket
import ssl
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, build_opener

import av
import certifi
import sqlite3
from pydantic import ValidationError

from flight_lab import imports


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _authorize(address, allowed_hosts):
    u = urlsplit(address)
    if (
        u.scheme != "https"
        or not u.hostname
        or u.hostname not in allowed_hosts
        or u.port not in (443, None)
        or u.username is not None
        or u.password is not None
        or u.fragment
    ):
        raise ValueError(
            "Remote file needs a direct HTTPS URL and an exact --allow-host"
        )
    ext = Path(u.path).suffix.lower()
    if ext not in imports.FORMATS:
        raise ValueError("URL path needs a supported video extension")
    addresses = socket.getaddrinfo(u.hostname, 443, type=socket.SOCK_STREAM)
    if not addresses or any(
        not ipaddress.ip_address(a[4][0]).is_global for a in addresses
    ):
        raise ValueError("Only public media hosts are allowed")
    return ext


def _download(entry, allowed_hosts):
    """This code is CLI-only. No redirects, cookies, token forwarding or ambient proxies."""
    ext = _authorize(entry.url, allowed_hosts)
    local = imports._prepare() / (entry.sha256 + ext)
    if local.exists():
        return imports.register(entry, local)
    opener = build_opener(
        ProxyHandler({}),
        NoRedirect(),
        HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())),
    )
    limit = min(imports.MAX_FILE, imports.MAX_LIBRARY - imports._allocated())
    with tempfile.NamedTemporaryFile(dir=imports.LIBRARY, suffix=ext) as tmp:
        with opener.open(entry.url, timeout=30) as res:
            if res.status != 200:
                raise ValueError("Remote media response was incomplete")
            while data := res.read(256 * 1024):
                if tmp.tell() + len(data) > limit:
                    raise ValueError(
                        "Remote recording exceeds library storage or 128 MiB per-file limit"
                    )
                tmp.write(data)
        tmp.flush()
        return imports.register(entry, Path(tmp.name), store=True)


def install(path, allowed_hosts=()):
    path = imports._inside(path)
    manifest = imports.Manifest.model_validate_json(path.read_bytes())
    ids = set()
    splits = {}
    for e in manifest.recordings:
        if e.recording_id in ids:
            raise ValueError("Duplicate recording_id")
        ids.add(e.recording_id)
        if e.split != "unassigned" and splits.setdefault(e.sha256, e.split) != e.split:
            raise ValueError("Do not assign the same source to both splits")
    for entry in manifest.recordings:
        if entry.file:
            row = imports.register(entry, path.parent / entry.file)
        else:
            row = _download(entry, allowed_hosts)
        yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument(
        "--allow-host",
        action="append",
        default=[],
        help="Permit direct, authorized HTTPS downloads from this host, repeat as needed",
    )
    args = parser.parse_args()
    try:
        for row in install(args.manifest, args.allow_host):
            print(
                row["code"], row["recording_id"], row["frames"], "frames", row["sha256"]
            )
    except ValidationError as error:
        # A malformed URL may contain credentials. Report field names and causes only.
        details = error.errors(include_input=False, include_url=False)
        parser.exit(1, "\n".join(f"{e['loc']} {e['msg']}" for e in details) + "\n")
    except (av.FFmpegError, OSError, sqlite3.Error):
        parser.exit(
            1,
            "Cannot open, verify or store this recording. Check access, media and storage.\n",
        )
    except (ValueError, OverflowError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
