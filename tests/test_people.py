"""Optional detector contracts and local smoke tests on original video frames."""

import json
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from flight_lab import people

RECORDINGS = people.ROOT / "assets" / "recordings"


def installed(*keys):
    return all((people.DIRECTORY / f"{key}.onnx").is_file() for key in keys)


def frames(filename, last=0):
    import av

    with av.open(str(RECORDINGS / filename)) as container:
        stream = container.streams.video[0]
        stream.codec_context.thread_count = 1
        for index, frame in enumerate(container.decode(stream)):
            if index % 4 == 0:
                yield index, frame.to_image().convert("RGB")
            if index >= last:
                break


class DetectorContracts(unittest.TestCase):
    def test_bad_digest_and_absent_detectors(self):
        with self.assertRaisesRegex(ValueError, "checksum"):
            people.verified_session("land", b"wrong graph")
        with patch.object(people, "DIRECTORY", people.ROOT / "tests" / "absent"):
            self.assertEqual(people.available(), [])
            with self.assertRaises(FileNotFoundError):
                people.detect("land", Image.new("RGB", (64, 64)))
        with self.assertRaises(ValueError):
            people.detect("../encoder", Image.new("RGB", (64, 64)))

    def test_letterbox_rect_and_square(self):
        photo = Image.new("RGB", (64, 36), (1, 2, 3))
        for side, rect, height, top in [(96, True, 64, 5), (128, False, 128, 28)]:
            canvas, geometry = people._letterbox(photo, side, rect)
            self.assertEqual(geometry, (side / 64, 0, top))
            self.assertEqual(canvas.size, (side, height))
            self.assertEqual(canvas.getpixel((0, top - 1)), (114, 114, 114))
            self.assertEqual(canvas.getpixel((0, top)), (1, 2, 3))
            tensor = people._batch(canvas)
            self.assertEqual(tensor.shape, (1, 3, height, side))
            self.assertEqual(tensor.dtype, np.float32)
            np.testing.assert_allclose(tensor[0, :, top, 0], np.array([1, 2, 3]) / 255)

    def test_half_pixel_interpolation(self):
        ramp = np.tile(np.array([0, 200], dtype="uint8")[None, :, None], (1, 1, 3))
        result = people._linear(Image.fromarray(ramp), 4, 2)
        self.assertEqual(np.asarray(result)[0, :, 0].tolist(), [0, 50, 150, 200])

    def test_land_coordinate_recovery_and_nms(self):
        image = Image.new("RGB", (480, 270))
        # Exact raw anchors in the 960 x 544 model canvas, two pixels of vertical padding.
        anchors = sum((960 // stride) * (544 // stride) for stride in (8, 16, 32))
        outputs = np.zeros((1, 5, anchors), np.float32)
        outputs[0, :, 0] = [100, 102, 40, 80, 0.11]
        outputs[0, :, 1] = [100, 102, 40, 80, 0.15]
        outputs[0, :, 2] = [600, 202, 40, 80, 0.07]
        with (
            patch.object(people, "_load"),
            patch.object(people, "_run", return_value=(outputs, 7)),
        ):
            result = people.detect("land", image)
        self.assertEqual(len(result["boxes"]), 1)
        self.assertEqual(result["boxes"][0]["xyxy"], [40, 30, 60, 70])
        self.assertEqual(result["inference_ms"], 7)
        self.assertEqual(result["boxes"][0]["label"], "person")
        json.dumps({k: v for k, v in result.items() if k != "input"}, allow_nan=False)

    def test_water_padding_tile_offsets_and_merging(self):
        self.assertEqual(people._starts(1920), [0, 576, 1152])
        self.assertEqual(people._starts(479), [0])
        first = [
            dict(box=[600, 100, 660, 160], confidence=0.6),
            dict(box=[120, 510, 140, 560], confidence=0.9),
        ]
        last = [
            dict(box=[344, 100, 404, 160], confidence=0.8),
            dict(box=[700, 475, 754, 510], confidence=0.7),
        ]
        with (
            patch.object(people, "_load"),
            patch.object(people, "_run", return_value=(None, 1.5)),
            patch.object(people.detector, "decode", side_effect=[first, last]),
        ):
            result = people.detect("water", Image.new("RGB", (1024, 500)))
        self.assertEqual(result["tile_origins"], [[0, 0], [256, 0]])
        self.assertEqual(result["input"].size, (1920, 960))
        self.assertEqual(result["inference_ms"], 3)
        self.assertEqual(
            result["boxes"],
            [
                dict(xyxy=[600, 100, 660, 160], confidence=0.8, label="person"),
                dict(xyxy=[956, 475, 1010, 500], confidence=0.7, label="person"),
            ],
        )

    def test_action_requires_same_track_and_sampling(self):
        rgb = Image.new("RGB", (64, 48))
        track = [(i * 4, "a", rgb, (1, 1, 20, 30)) for i in range(8)]
        for case in [
            track[:1],
            track[::-1],
            track[:-1] + [(28, "b", rgb, (1, 1, 20, 30))],
            track[:-1] + [(28, "a", rgb, (-3, 1, 20, 30))],
        ]:
            with self.assertRaises(ValueError):
                people.classify_track(case)


class PrivateGraphChecks(unittest.TestCase):
    @unittest.skipUnless(
        installed("land", "water", "e00"), "private detector assets absent"
    )
    def test_three_pinned_detectors(self):
        self.assertEqual(
            [entry["id"] for entry in people.available()], ["e00", "land", "water"]
        )

    @unittest.skipUnless(
        installed("land", "e00") and (RECORDINGS / "austin.webm").is_file(),
        "requires local Austin clip and land models",
    )
    def test_austin_land(self):
        _, rgb = next(frames("austin.webm"))
        for key in ("e00", "land"):
            result = people.detect(key, rgb)
            self.assertEqual(result["sha256"], people.HASHES[key])
            self.assertGreater(result["inference_ms"], 0)
            self.assertTrue(result["boxes"])
            for box in result["boxes"]:
                x1, y1, x2, y2 = box["xyxy"]
                self.assertTrue(
                    0 <= x1 < x2 <= rgb.width and 0 <= y1 < y2 <= rgb.height
                )
            if key == "e00":
                self.assertTrue(
                    any(
                        a <= 612 <= c and b <= 445 <= d
                        for a, b, c, d in (box["xyxy"] for box in result["boxes"])
                    )
                )

    @unittest.skipUnless(
        installed("water") and (RECORDINGS / "orange-county-817014.mp4").is_file(),
        "requires local Orange County clip and water graph",
    )
    def test_orange_county_water(self):
        _, rgb = next(frames("orange-county-817014.mp4"))
        result = people.detect("water", rgb)
        self.assertEqual(result["sha256"], people.HASHES["water"])
        self.assertGreater(result["inference_ms"], 0)
        self.assertEqual(result["tile_origins"], [[0, 0], [256, 0]])
        self.assertTrue(all(b["label"] == "person" for b in result["boxes"]))

    @unittest.skipUnless(
        installed("encoder", "temporal") and (RECORDINGS / "austin.webm").is_file(),
        "requires local Austin clip and both action graphs",
    )
    def test_manual_track(self):
        samples = [
            (i, "court", rgb, [580, 390, 644, 506])
            for i, rgb in frames("austin.webm", 28)
        ]
        output = people.classify_track(samples)
        self.assertEqual(tuple(output["scores"]), people.ACTIONS)
        self.assertAlmostEqual(sum(output["scores"].values()), 1.0)
        self.assertEqual(
            output["label"], max(output["scores"], key=output["scores"].get)
        )
        self.assertGreater(output["inference_ms"], 0)
