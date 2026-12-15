"""Synthetic contracts. No dependence on outcome direction."""

import unittest
from flight_lab.geometry import camera, Setup, Calibration
from flight_lab.world import generate, at, prior
from flight_lab.policy import Planner, Policy
from flight_lab.render import render
from flight_lab.model import _rgb_input
from flight_lab.core import digest
from flight_lab.trial import execute, ALGORITHMS


def path(row):
    return [(e["position"], e["yaw"], e["t"]) for e in row["samples"]]


class Contracts(unittest.TestCase):
    def test_blind(self):
        for a in ALGORITHMS:
            c = Setup(n=10, seed=412)
            r = execute(c, a)
            self.assertEqual(
                path(r), path(execute(c.model_copy(update={"count": 0}), a))
            )
            self.assertEqual(
                path(r),
                path(execute(c.model_copy(update={"count": 4}), a, transfer=True)),
            )
            self.assertTrue(
                all(abs(s["p_none"] + sum(s["heat"]) - 1) < 1e-6 for s in r["samples"])
            )
            self.assertTrue(
                all(s["crop_area"] <= s["coverage"] <= 1 for s in r["samples"])
            )
            self.assertTrue(
                all(
                    abs(x[0][0] - y[0][0]) + abs(x[0][1] - y[0][1]) <= 1 and y[2] > x[2]
                    for x, y in zip(path(r), path(r)[1:])
                )
            )

    def test_pose(self):
        c = Setup(n=10, seed=909)
        cam = camera(c, (4, 4), 90)
        for cropped in (True, False):
            for i, (a, b) in enumerate(cam.polygon(cropped)):
                x, y, _ = cam.project(a * 9, b * 9)
                self.assertAlmostEqual(
                    x,
                    ([cam.left, cam.right] if cropped else [0, cam.width])[i in [1, 2]],
                )
                self.assertAlmostEqual(y, cam.height if i < 2 else 0)
        _, events = generate(c)
        self.assertEqual(
            len(
                {
                    digest(render(c, events, (4, 4), a, 0).tobytes())
                    for a in [0, 90, 180, 270]
                }
            ),
            4,
        )

    def test_calibration(self):
        prof = Calibration(
            readings={
                k: {"value": v, "source": "estimated"}
                for k, v in dict(
                    delay=1.5,
                    hfov=60,
                    up=0.2,
                    forward=0.3,
                    mass=1100,
                    force=1.65,
                    bias=-0.1,
                    sigma=0.1,
                    range_limit=8,
                ).items()
            }
        )
        c = Setup(camera=prof)
        self.assertEqual(prof.clearance(18), None)
        self.assertAlmostEqual(prof.clearance(6), 5.7)
        self.assertAlmostEqual(prof.acceleration(), 1.5)
        self.assertNotEqual(
            c.nav().polygon((0, 0), 0), Setup().nav().polygon((0, 0), 0)
        )
        self.assertNotEqual(path(execute(c, "grid")), path(execute(Setup(), "grid")))

    def test_image_hash(self):
        c = Setup(n=10, target="mixed", count=4, budget=15)
        r = execute(c, "grid", "ai")
        _, events = generate(c)
        self.assertEqual(r["found"] + sum(e["miss"] for e in r["events"]), 4)
        for s in r["samples"]:
            im = render(c, events, s["position"], s["yaw"], s["t"])
            self.assertEqual(s["input_hash"], digest(_rgb_input(im)[0].tobytes()))

    def test_misses(self):
        for n in (10, 20, 30):
            c = Setup(n=n, start=(0, 0, 180), locations=((n - 1, n - 1),), budget=15)
            r = execute(c, "grid")
            self.assertTrue(r["timeout"])
            self.assertIsNone(r["first"])
            self.assertIsNone(r["events"][0]["sufficient"])
