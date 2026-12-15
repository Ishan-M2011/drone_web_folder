"""Playback, independent clocks and media integrity. No network or model calls."""

import hashlib
import shutil
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

import av
from PIL import Image

from flight_lab import recordings
from tools import install_recordings


class Frame:
    time_base = Fraction(1, 1000)

    def __init__(self, pts):
        self.pts = pts

    def to_image(self, threads):
        assert threads == 1
        return Image.new("RGB", (1, 1))


class Timing(unittest.TestCase):
    def test_offset_vfr_and_gap(self):
        frames = map(Frame, [125, 126, 1124, 1130, 2119, 2125, 4261, 4410])
        samples = recordings._samples(frames, Fraction(1))
        self.assertEqual(
            [(t, i) for _, t, i in samples],
            [(0.0, 0), (1.005, 3), (2.0, 5), (4.136, 6)],
        )

    def test_fractional_rates_have_no_accumulated_drift(self):
        frames = [Frame(i * 1001) for i in range(101)]
        for frame in frames:
            frame.time_base = Fraction(1, 30000)
        rows = list(recordings._samples(frames, Fraction(5, 2)))
        self.assertEqual([row[2] for row in rows], list(range(0, 101, 12)))
        self.assertEqual(rows[-1][1], 3.2032)

    def test_invalid_clocks_fail_closed(self):
        for bad in ([0, None], [1, 1], [1, 0]):
            with self.assertRaises(ValueError):
                list(recordings._samples(map(Frame, bad), Fraction(1)))
        for hz in (0, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                recordings.Flight("austin", hz)
        with self.assertRaises(ValueError):
            recordings.preview("austin", -1)


class Inventory(unittest.TestCase):
    def test_only_approved_flights(self):
        rows = recordings.catalog()
        self.assertEqual(len(rows), 18)
        self.assertEqual(len({r["sha256"] for r in rows}), 18)
        items = {r["id"]: r for r in rows}
        self.assertEqual(
            set(items),
            {
                "P01",
                "P02",
                "P03",
                "P04",
                "normal",
                "fire",
                "traffic_incident",
                "collapsed_building",
                "flooded_areas",
                "study-a",
                "study-b",
                "lake-charles",
                "orange-county",
                "key-bridge",
                "pine-island",
                "kilauea-rescue",
                "austin",
                "ill-river",
            },
        )
        self.assertEqual(items["study-b"]["flight_group"], items["P03"]["flight_group"])
        self.assertEqual(items["austin"]["mime_type"], "video/webm")
        for row in rows:
            for key in (
                "credit",
                "license",
                "license_url",
                "source",
                "location",
                "date",
                "changes",
                "limitations",
                "width",
                "height",
                "duration_s",
            ):
                self.assertTrue(row[key])
            self.assertNotIn("download", row)
        for unknown in ("uscg", "lasar", "sf", "ill", "../P01", "/P02", "P04.mp4"):
            with self.assertRaises(KeyError):
                recordings.path_for(unknown)

    def test_offline_copy_is_atomic_idempotent_and_pinned(self):
        with tempfile.TemporaryDirectory(dir=recordings.ROOT) as temp:
            root = Path(temp)
            payload = b"fixture"
            source = root / "austin.webm"
            source.write_bytes(payload)
            expected = {
                "sha256": hashlib.sha256(payload).hexdigest(),
                "bytes": len(payload),
            }
            with (
                patch.object(recordings, "ASSETS", root / "assets"),
                patch.dict(recordings._RECORDINGS["austin"], expected),
                patch.object(install_recordings, "_fetch", side_effect=AssertionError),
            ):
                dest = install_recordings.install("austin", root)
                self.assertEqual(dest.read_bytes(), payload)
                source.unlink()
                self.assertEqual(install_recordings.install("austin", root), dest)
                dest.write_bytes(b"changed")  # Same length with a different digest.
                with self.assertRaises(ValueError):
                    recordings.path_for("austin")
                with self.assertRaises(ValueError):
                    install_recordings.install("austin", root)
                self.assertEqual(dest.read_bytes(), b"changed")
                dest.unlink()
                source.write_bytes(b"damaged")
                with self.assertRaises(ValueError):
                    install_recordings.install("austin", root)
                self.assertEqual(list(dest.parent.iterdir()), [])
                source.unlink()
                with self.assertRaises(FileNotFoundError):
                    install_recordings.install("austin", root)

    def test_missing_and_unsafe_assets(self):
        with tempfile.TemporaryDirectory(dir=recordings.ROOT) as temp:
            base = Path(temp)
            with patch.object(recordings, "ASSETS", base / "assets"):
                self.assertFalse(any(row["available"] for row in recordings.catalog()))
                recordings.ASSETS.mkdir()
                (recordings.ASSETS / "recordings").symlink_to(
                    base, target_is_directory=True
                )
                with self.assertRaises(ValueError):
                    recordings.path_for("austin")


class Playback(unittest.TestCase):
    def available(self, id):
        try:
            recordings.path_for(id)
        except FileNotFoundError:
            self.skipTest("Offline media unavailable")

    def test_mp4_partial_second_and_preview_roundtrip(self):
        self.available("key-bridge")
        with recordings.Flight("key-bridge", 2) as flight:
            sampled = list(flight)
            self.assertEqual(len(sampled), 20)
            self.assertEqual(sampled[0][1:], (0.0, 0))
            image, t, i = sampled[-1]
            self.assertEqual(i, 285)
            self.assertAlmostEqual(t, 9.5095)
            self.assertEqual(image.mode, "RGB")
            self.assertEqual(recordings.preview("key-bridge", t)[1:], (t, i))
            self.assertEqual(
                recordings.preview("key-bridge", 9.843167)[1:], (9.8098, 294)
            )
            with self.assertRaises(StopIteration):
                flight.next()
        flight.close()

    def test_webm_uses_decoder_pts_and_separate_clocks(self):
        self.available("austin")
        with recordings.Flight("austin", 1) as flight:
            self.assertEqual(flight.next()[1:], (0.0, 0))
            self.assertEqual(flight.next()[1:], (1.001, 30))
        self.assertEqual(recordings.preview("austin", 52.519)[1:], (52.486, 1573))
        with recordings.Flight("austin", 1) as other:
            self.assertEqual(other.next()[1:], (0.0, 0))

    def test_silent_vp9_packet_identity_and_pts(self):
        self.available("ill-river")
        row = install_recordings.ADDITIONS["ill-river"]
        path = recordings.path_for("ill-river")
        with av.open(str(path)) as movie:
            self.assertEqual(len(movie.streams), 1)
            stream = movie.streams.video[0]
            stream.cctx.thread_count = 1
            self.assertEqual(stream.cctx.name, "vp9")
            self.assertEqual(stream.time_base, Fraction(1, 1000))
            self.assertEqual(
                [frame.pts for frame in movie.decode(stream)], list(range(0, 17960, 40))
            )
        source = install_recordings.INTAKE / "work" / "ill.webm"
        if not source.exists():
            self.skipTest("Original WebM unavailable for packet comparison")

        def packets(filename):
            with av.open(str(filename)) as video:
                return [
                    (p.pts, hashlib.sha256(bytes(p)).digest(), p.is_keyframe)
                    for p in video.demux(video.streams.video[0])
                    if p.pts is not None
                ]

        original = packets(source)[
            row["source_start_frame"] : row["source_end_frame_exclusive"]
        ]
        self.assertTrue(original[0][2])
        self.assertEqual(len(original), 449)
        self.assertEqual(
            packets(path), [(t - 66124, digest, key) for t, digest, key in original]
        )

    def test_original_webm_remux_matches_pin(self):
        source = install_recordings.INTAKE / "work" / "ill.webm"
        if not source.exists() or not shutil.which("ffmpeg"):
            self.skipTest("Needs the original WebM and FFmpeg")
        with (
            tempfile.TemporaryDirectory(dir=recordings.ROOT) as tmp,
            patch.object(recordings, "ASSETS", Path(tmp)),
            patch.object(install_recordings, "_fetch", side_effect=AssertionError),
        ):
            path = install_recordings.install("ill-river")
            self.assertEqual(path.stat().st_size, 2794470)
            self.assertEqual(path, recordings.path_for("ill-river"))
