"""Geographic and policy contracts. Fixture probabilities exercise decisions only."""

from hashlib import sha256
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from flight_lab import aerial
from flight_lab.aerial_assets import CATALOG, DIRECTORY, ROOT, decode
from flight_lab.aerial_camera import FULL
from tools.install_aerial import install


SITE = "houston-harvey"
CROP = [0.22, 0, 0.78, 1]
AVAILABLE = all(s["available"] for s in aerial.scenes())


class Contract(unittest.TestCase):
    def test_catalog(self):
        self.assertEqual(len(aerial.scenes()), 10)
        for s in CATALOG.values():
            self.assertTrue(s["credit"])
            self.assertTrue(s["rights_source"].startswith("https://"))
            x, y, r, b = s["bbox"]
            self.assertAlmostEqual(
                (r - x) / s["width_px"], s["projected_pixel_spacing_m"]
            )
            self.assertAlmostEqual(r - x, b - y)
            size = s["images"][0]["width_px"]
            offsets = {(i["x_offset_px"], i["y_offset_px"]) for i in s["images"]}
            expected = set(range(0, s["width_px"], size))
            self.assertEqual(offsets, {(x, y) for x in expected for y in expected})
            self.assertEqual(len(offsets), len(s["images"]))
        with self.assertRaises(ValueError):
            aerial.map_image("../bad")

    def search(self, strategy="grid", **opts):
        # Geometry, timing and decision tests must also run before assets are installed.
        with patch.object(aerial, "map_image", return_value=None):
            return aerial.Search(SITE, strategy, 42, opts)

    def test_units_and_clock(self):
        s = self.search(sample_s=12, delay_s=0.5, budget_s=15)
        first = s.observation()
        p = first["footprint"]
        self.assertAlmostEqual(
            (p[1][0] - p[0][0]) * s.scene["width_m"], 200 * math.tan(math.pi / 5)
        )
        self.assertAlmostEqual(first["longitude"], -95.61, delta=0.01)
        self.assertAlmostEqual(first["latitude"], 29.76, delta=0.01)
        evaluated = s.advance({"normal": 0.4}, CROP, observation_time_s=1)
        self.assertEqual(evaluated["position"], first["position"])
        self.assertEqual(evaluated["delivered_s"], 1.5)
        self.assertEqual(s.elapsed_s, 13)
        self.assertEqual(s.observation(), evaluated["next_observation"])
        p = evaluated["planned_path"]
        self.assertGreater(len(p), 2)
        self.assertAlmostEqual(
            s.distance_m,
            sum(math.dist(a, b) for a, b in zip(p, p[1:])) * s.scene["width_m"],
        )
        final = s.advance({"normal": 0.9}, CROP)
        self.assertTrue(final["done"])
        self.assertLessEqual(final["delivered_s"], 15)
        self.assertIsNone(s.observation())
        self.assertEqual(final["path"], p)
        self.assertRaises(RuntimeError, s.observe)
        self.assertRaises(RuntimeError, s.advance, {"normal": 0.5}, CROP)
        json.dumps(final, allow_nan=False)

    def test_crop_union_and_updates(self):
        normal = self.search().advance({"normal": 0.99}, CROP)
        risk = self.search().advance(
            {"normal": 0.01}, CROP, input_boxes=[CROP, FULL, FULL]
        )
        blind = self.search().advance(None, CROP)
        self.assertTrue(0 < normal["ai_coverage"] < normal["coverage"])
        self.assertEqual(risk["coverage"], risk["ai_coverage"])
        self.assertEqual(len(risk["ai_footprints"]), 2)
        self.assertTrue(np.all(np.array(normal["ai_grid"]) <= normal["coverage_grid"]))
        self.assertLess(np.min(normal["heatmap"]), 0.05)
        self.assertGreater(np.max(risk["heatmap"]), 0.05)
        self.assertGreater(risk["step_gain_bits"], 0)
        self.assertEqual(blind["ai_coverage"], 0)
        self.assertEqual(blind["step_gain_bits"], 0)
        self.assertTrue(np.all(np.array(blind["heatmap"]) == 0.05))
        self.assertEqual(blind["position"], normal["position"])

    def test_strategies_are_paired_and_observation_driven(self):
        def sequence(mode, q):
            s = self.search(mode)
            self.assertFalse(hasattr(s.policy, "scene"))
            poses = []
            for _ in range(5):
                row = s.advance({"normal": q}, CROP)
                poses.append(tuple(row["position"]))
                self.assertFalse(row["done"])
                self.assertIn("A*", row["decision"])
            self.assertEqual(len(poses), len(set(poses)))
            return poses

        starts = set()
        for mode in ("grid", "bayes", "mcts"):
            a = sequence(mode, 0.01)
            b = sequence(mode, 0.99)
            starts.add(a[0])
            self.assertEqual(a, sequence(mode, 0.01))
            self.assertEqual(a == b, mode == "grid")
        self.assertEqual(len(starts), 1)

    def test_calibration(self):
        base = self.search()
        nominal = base.state()
        upper = self.search(tilt_deg=20).state()["footprint"]
        self.assertGreater(upper[1][0] - upper[0][0], upper[2][0] - upper[3][0])
        shifted = self.search(offset_m=1).state()
        self.assertEqual(nominal["position"], shifted["position"])
        self.assertAlmostEqual(
            (nominal["footprint"][0][1] - shifted["footprint"][0][1])
            * base.scene["width_m"],
            1,
        )
        self.assertEqual(self.search(uncertainty_m=1).camera.altitude, 100)
        self.assertNotEqual(
            self.search(uncertainty_m=1, sensor_range_m=120).camera.altitude, 100
        )
        self.assertLess(
            base.advance({"normal": 0.5}, CROP)["next_observation"]["elapsed_s"],
            self.search(speed_mps=2).advance({"normal": 0.5}, CROP)["next_observation"][
                "elapsed_s"
            ],
        )

    def test_reject_invalid_data_without_moving(self):
        for cfg in (
            {"fov_deg": 110, "tilt_deg": 55},
            {"resolution": 250.5},
            {"speed_mps": math.nan},
            {"budget_s": 3, "delay_s": 5},
        ):
            with self.assertRaises(ValueError):
                self.search(**cfg)
        s = self.search()
        for scores, crop in [
            ({"normal": math.inf}, CROP),
            ({}, CROP),
            ({"normal": 0.5}, [0, 1, 0, 2]),
        ]:
            self.assertRaises(ValueError, s.advance, scores, crop)
        self.assertEqual(s.step, 0)
        self.assertEqual(s.elapsed_s, 0)


@unittest.skipUnless(AVAILABLE, "Run python -m tools.install_aerial for image tests.")
class RealPixels(unittest.TestCase):
    def test_exact_assets_and_tile_registration(self):
        for scene in CATALOG.values():
            im = aerial.map_image(scene["id"])
            self.assertEqual(im.size, (scene["width_px"], scene["height_px"]))
            for source in scene["images"]:
                tile = decode((DIRECTORY / source["path"]).read_bytes(), source)
                x, y = source["x_offset_px"], source["y_offset_px"]
                self.assertEqual(
                    tile.tobytes(),
                    im.crop((x, y, x + tile.width, y + tile.height)).tobytes(),
                )
            s = aerial.Search(scene["id"], "grid", 42)
            self.assertTrue(
                all(0 <= c <= 1 for xy in s.observation()["footprint"] for c in xy)
            )

    def test_position_changes_source_view(self):
        def sample(**opts):
            s = aerial.Search(SITE, "grid", 42, opts)
            im = s.observe()
            self.assertEqual(im.mode, "RGB")
            return s, sha256(im.tobytes()).digest()

        s, first = sample()
        self.assertEqual(s.observe().size, (960, 540))
        self.assertEqual(first, sample()[1])
        self.assertNotEqual(first, sample(offset_m=1)[1])
        self.assertNotEqual(first, sample(tilt_deg=15)[1])
        s.advance({"normal": 0.5}, CROP)
        self.assertNotEqual(first, sha256(s.observe().tobytes()).digest())
        self.assertEqual(sample(resolution=640)[0].observe().size, (640, 360))

    def test_installer_is_offline_idempotent_and_fails_closed(self):
        with (
            TemporaryDirectory(dir=ROOT) as root,
            patch("tools.install_aerial.fetch") as get,
        ):
            subset = {"one": CATALOG["dallas-park"]}
            opts = dict(
                intake=DIRECTORY, output=Path(root), offline=True, catalog=subset
            )
            self.assertEqual(install(**opts)["imported"], 1)
            self.assertEqual(install(**opts)["imported"], 0)
            (Path(root) / "dallas-park.jpg").write_bytes(b"corrupt")
            self.assertRaises(ValueError, install, **opts)
            get.assert_not_called()
