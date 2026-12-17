"""Private recording imports, timestamps, bytes, labels and authorization boundaries."""

import asyncio
from contextlib import closing
from fractions import Fraction
import io
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import av
from fastapi import HTTPException, Request
import numpy as np

from flight_lab import imports
from flight_lab.model import sha256_file
from tools import import_library


def variable_video(path):
    """An encoded 4-frame VFR clip with a 100 ms clock offset and a long gap."""
    unit = Fraction(1, 1000)
    with av.open(path, "w") as mux:
        stream = mux.add_stream(
            "libx264",
            rate=25,
            options={"preset": "ultrafast", "crf": "0", "threads": "1"},
        )
        stream.cctx.width, stream.cctx.height = 96, 64
        stream.cctx.pix_fmt = "yuv420p"
        stream.time_base = stream.cctx.time_base = unit
        for value, t in zip((30, 60, 120, 200), (100, 145, 333, 7964), strict=True):
            pixels = np.full((64, 96, 3), value, dtype=np.uint8)
            frame = av.VideoFrame.from_ndarray(pixels, format="rgb24")
            frame.pts, frame.time_base = t, unit
            for packet in stream.encode(frame):
                mux.mux(packet)
        for packet in stream.encode():
            mux.mux(packet)


def post(body, name="video.mp4", host="127.0.0.1:9000", peer="127.0.0.1", origin=None):
    headers = [(b"host", host.encode())]
    if origin:
        headers.append((b"origin", origin.encode()))

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    request = Request(
        {
            "type": "http",
            "scheme": "http",
            "path": "/api/live/upload",
            "method": "POST",
            "headers": headers,
            "client": (peer, 1337),
        },
        receive=receive,
    )
    return asyncio.run(imports.upload(request, name))


class PrivateImports(unittest.TestCase):
    def setUp(self):
        parent = imports.ROOT / "exports/integration"
        parent.mkdir(exist_ok=True, parents=True)
        temp = TemporaryDirectory(dir=parent)
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.enterContext(patch.object(imports, "LIBRARY", self.folder / "private"))
        self.enterContext(patch.dict(os.environ, {"RENDER": ""}))
        self.video = self.folder / "review.mp4"
        variable_video(self.video)
        self.entry = dict(
            recording_id="test-flight",
            file=self.video.name,
            sha256=sha256_file(self.video),
            source="Private test",
            credit="Test runner",
            license="Private",
            split="development",
            rotation=90,
            cuts=[1.5],
            review={
                "annotation_source": "Test fixture",
                "scope": ["fire", "flooded_areas"],
                "events": [
                    dict(
                        id="e1",
                        label="fire",
                        clear=[[0.045, 0.233]],
                        crop=[],
                        confidence=0.75,
                    ),
                    dict(
                        id="e2",
                        label="flooded_areas",
                        clear=[[0.1, 0.3]],
                        uncertain=[[0.3, 1.5]],
                    ),
                ],
                "normal": [[1.5, 2.5]],
            },
        )

    def submit(self, *entries, hosts=()):
        file = self.folder / "manifest.json"
        file.write_text(json.dumps(dict(version=1, recordings=entries or [self.entry])))
        return list(import_library.install(file, hosts))

    def test_manifest_native_clock_preview_and_separate_labels(self):
        row = self.submit()[0]
        code = row["code"]
        self.assertEqual(self.submit(), [row])
        self.assertEqual(imports.path_for(code), self.video)
        self.assertEqual(imports.catalog(), [row])
        self.assertNotIn("review", row)
        self.assertNotIn("events", row)
        self.assertNotIn(self.video.name, json.dumps(row))
        self.assertEqual((row["width"], row["height"], row["frames"]), (64, 96, 4))
        self.assertEqual(row["duration_s"], 7.904)
        self.assertEqual(row["cuts"], [1.5])
        self.assertFalse(row["browser_playable"])
        self.assertEqual(imports.preview(code, 0.044)[1:], (0, 0))
        still, t, i = imports.preview(code, 0.233)
        self.assertEqual((still.size, t, i), ((64, 96), 0.233, 2))
        self.assertAlmostEqual(still.getpixel((10, 10))[0], 120, delta=4)
        self.assertEqual(imports.preview(code, 7.904)[1:], (7.864, 3))
        data = imports.reference(code)
        self.assertEqual(data["events"][0]["confidence"], 0.75)
        self.assertEqual(data["events"][0]["crop"], [])
        self.assertIsNone(data["events"][1]["crop"])
        self.assertEqual(data["normal"], [[1.5, 2.5]])
        self.assertEqual(len(data["lock"]), 64)

    def test_immutable_media_split_and_review(self):
        row = self.submit()[0]
        with self.assertRaises(ValueError):
            self.submit(dict(self.entry, credit="Changed"))
        with self.assertRaises(ValueError):
            self.submit(dict(self.entry, recording_id="dup", split="locked-test"))
        self.assertEqual(imports.catalog(), [row])
        with closing(sqlite3.connect(imports._database())) as db, db:
            db.execute("UPDATE records SET review='{}'")
        with self.assertRaises(ValueError):
            imports.reference(row["id"])
        self.video.write_bytes(b"rewritten")
        self.assertFalse(imports.catalog()[0]["available"])
        with self.assertRaises(ValueError):
            imports.path_for(row["id"])

    def test_invalid_intervals_and_malformed_entries(self):
        review = self.entry["review"]
        bad_reviews = [
            dict(review, normal=[[0, 1]]),
            dict(review, normal=[[3, 2]]),
            dict(review, reviewed_intervals=[[5, 7]]),
            dict(review, normal=[[3, 9]]),
            dict(review, scope=["other"]),
            dict(review, events=review["events"] * 2),
            dict(review, events=[dict(review["events"][0], confidence=1.1)]),
            dict(
                review, events=[dict(review["events"][0], clear=[[0.2, 0.3], [0, 0.1]])]
            ),
        ]
        for bad in bad_reviews:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.submit(dict(self.entry, review=bad))
        for attrs in (
            dict(sha256="0" * 64),
            dict(cuts=[1, 0.3]),
            dict(cuts=[8]),
            dict(split="holdout"),
            dict(license_url="javascript:void(0)"),
            dict(url="https://example.org/also.mp4"),
            dict(extra=True),
        ):
            with self.subTest(attrs=attrs), self.assertRaises(ValueError):
                self.submit(dict(self.entry, **attrs))
        with self.assertRaises(ValueError):
            self.submit(self.entry, self.entry)
        with self.assertRaises(ValueError):
            imports._inside(imports.ROOT.parent / "unauthorized.mp4")
        with self.assertRaises(KeyError):
            imports.path_for("../normal")
        self.assertEqual(imports.catalog(), [])

    def test_unreviewed_upload_never_gets_negative_labels(self):
        body = self.video.read_bytes()
        upload = post(body, "../../sensitive-name.MP4", origin="http://127.0.0.1:9000")
        self.assertEqual(upload, post(body))
        self.assertNotIn("sensitive-name", json.dumps(upload))
        self.assertEqual(imports.path_for(upload["code"]).read_bytes(), body)
        self.assertIsNone(imports.reference(upload["code"]))
        with patch.dict(os.environ, {"RENDER": "true"}):
            self.assertEqual(imports.catalog(), [])
            with self.assertRaises(HTTPException):
                post(body)
        for status_code, kwargs in [
            (403, dict(peer="10.1.2.3")),
            (403, dict(host="other")),
            (403, dict(origin="https://untrusted.example")),
            (415, dict(name="wrong.csv")),
        ]:
            with self.subTest(kwargs=kwargs), self.assertRaises(HTTPException) as err:
                post(body, **kwargs)
            self.assertEqual(err.exception.status_code, status_code)
        with (
            patch.object(imports, "MAX_FILE", 1),
            self.assertRaises(HTTPException) as err,
        ):
            post(body)
        self.assertEqual(err.exception.status_code, 413)
        for bad in (b"", b"#EXTM3U"):
            with self.assertRaises(HTTPException) as err:
                post(bad)
            self.assertEqual(err.exception.status_code, 422)
        self.assertEqual(len(imports.catalog()), 1)

    def test_pinned_remote_authorization(self):
        body = self.video.read_bytes()
        remote = dict(
            self.entry,
            file=None,
            url="https://media.example/video.mp4?transient=parameter",
        )
        hosts = ["media.example"]
        with self.assertRaises(ValueError):
            self.submit(remote)
        for url in (
            "http://media.example/z.mp4",
            "https://name@media.example/z.mp4",
            "https://media.example:8080/z.mp4",
        ):
            with self.assertRaises(ValueError):
                self.submit(dict(remote, url=url), hosts=hosts)
        with patch(
            "socket.getaddrinfo", return_value=[(0, 0, 0, 0, ("127.0.0.1", 443))]
        ):
            with self.assertRaises(ValueError):
                self.submit(remote, hosts=hosts)
        with (
            patch("socket.getaddrinfo", return_value=[(0, 0, 0, 0, ("1.1.1.1", 443))]),
            patch.object(import_library, "build_opener") as factory,
        ):
            opener = factory.return_value
            for ok in (False, True):
                response = io.BytesIO(body if ok else b"wrong digest")
                response.status = 200
                opener.open.return_value = response
                if ok:
                    row = self.submit(remote, hosts=hosts)[0]
                else:
                    with self.assertRaises(ValueError):
                        self.submit(remote, hosts=hosts)
            self.assertEqual(imports.path_for(row["id"]).read_bytes(), body)
            self.assertNotIn("transient", json.dumps(row))
            self.assertEqual(self.submit(remote, hosts=hosts), [row])
            self.assertEqual(opener.open.call_count, 2)

    def test_sample_manifest_locked_intervals(self):
        sample = imports.ROOT / "protocols/import-example.json"
        entries = imports.Manifest.model_validate_json(sample.read_bytes()).recordings
        if not all((sample.parent / e.file).is_file() for e in entries):
            self.skipTest("Optional sample media missing")
        river, control = list(import_library.install(sample))
        self.assertEqual(river["split"], "locked-test")
        self.assertEqual(imports.reference(control["id"])["normal"], [[0, 52.519]])
        self.assertEqual(
            imports.reference(river["id"])["events"][0]["clear"], [[0, 8.84]]
        )
        self.assertEqual(imports.preview(river["id"], 8.72)[1:], (8.72, 218))
        self.assertEqual(imports.preview(control["id"], 52.52)[1:], (52.486, 1573))
