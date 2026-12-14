"""Acceptance checks from c668701, with build assets required instead of optional."""

import copy
import unittest

from flight_lab.core import ASSETS
from flight_lab.engine import Flight, flight_parameters
from flight_lab.model import Classifier
from flight_lab.navigation import Navigation, Timing
from flight_lab.packs import Pack
from flight_lab.planners import Adaptive
from flight_lab.settings import BASE, RunSpec


def signature(flight):
    return [
        {k: v for k, v in e.items() if k not in {"inference_ms", "planning_ms"}}
        for e in flight.data["events"]
    ]


def probabilities(q):
    return dict(
        normal=1 - q, flooded_areas=q, fire=0.0, collapsed_building=0.0, traffic_incident=0.0
    )


class NavigationChecks(unittest.TestCase):
    def setUp(self):
        cells = frozenset((x, y) for x in range(3) for y in range(3))
        self.nav = Navigation(cells, 14.0, 66.0, 1.5, 18.0, 55.0, (0, 0, 0), (0, 90, 180, 270))
        self.timing = Timing(5, 2, 3, 90, 1, 0.25)

    def test_shared_astar_avoids_obstacle(self):
        from dataclasses import replace

        blocked = replace(self.nav, cells=self.nav.cells - {(1, 1)})
        path = blocked.path((0, 1), (2, 1))
        self.assertEqual(len(path), 4)
        self.assertNotIn((1, 1), [p for p, h in path])
        for d in (1.0, 14.0, 100.0):
            end = sum(self.timing.segments(d)[1:])
            self.assertAlmostEqual(self.timing.distance_at(d, end), d)
            self.assertLess(self.timing.distance_at(d, end / 2), d)

    def test_same_pose_different_evidence_changes_destination(self):
        for method in ("greedy", "mcts"):
            planners = [Adaptive(self.nav, self.timing, method, 42, 64, 3) for _ in range(2)]
            for planner, q in zip(planners, (0.01, 0.99)):
                planner.observe((0, 0), 0, probabilities(q))
            moves = [p.choose((0, 0), 0, 80)[0][-1][0] for p in planners]
            self.assertNotEqual(moves[0], moves[1], (method, moves))

    def test_energy_requires_measurements(self):
        profile = copy.deepcopy(BASE)
        camera = dict(hfov_deg=66, width=384, height=256, offset_m=(0, 0, 0))
        for k, value in dict(
            voltage_v=14.8, current_a=10, reserve_pct=20, capacity_mah=2200
        ).items():
            profile["fields"][k] = dict(value=value, source="estimated")
        self.assertIsNone(flight_parameters(profile, camera)[1])
        for k in ("voltage_v", "current_a"):
            profile["fields"][k]["source"] = "measured"
        self.assertAlmostEqual(flight_parameters(profile, camera)[1]["usable_s"], 633.6)


class SampleChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pack = Pack(ASSETS / "pack")

    def test_pose_lookup_and_missing_frame(self):
        cfg = RunSpec(pack=self.pack.id, variant="v1")
        files = [self.pack.view(cfg.variant, (1, 1), h, 18, 55)[1] for h in (0, 90)]
        self.assertNotEqual(files[0].read_bytes(), files[1].read_bytes())
        with self.assertRaisesRegex(ValueError, "Missing camera view"):
            self.pack.view("v1", (1, 1), 45, 18, 55)

    def test_zero_alert_timeout_and_delay(self):
        class AlwaysNormal:
            def predict(self, rgb):
                return dict(scores=probabilities(0.0), inference_ms=0.0)

        for variant, outcome in (("v1", "timeout"), ("v2", "normal_complete")):
            cfg = RunSpec(pack=self.pack.id, variant=variant, budget_s=12)
            f = Flight("grid", cfg, BASE, self.pack, AlwaysNormal())
            list(f.events)
            self.assertEqual(f.m["status"], outcome)
            self.assertEqual(f.m["false_alerts"], 0)
            self.assertIsNone(f.m["first_correct_s"])
            for event in f.data["events"]:
                if event["kind"] == "observation":
                    self.assertAlmostEqual(event["t"] - event["capture_t"], 0.25)
        short = Flight(
            "greedy", cfg.model_copy(update={"budget_s": 0.1}), BASE, self.pack, AlwaysNormal()
        )
        list(short.events)
        self.assertEqual(short.m["delivered"], 0)
        self.assertAlmostEqual(short.m["elapsed_s"], 0.1)

    def test_missing_view_invalidates_observation(self):
        pack = copy.copy(self.pack)
        pack.index = self.pack.index.copy()
        pack.index.pop(("v1", 0, 0, 0, 18, 55))
        f = Flight("grid", RunSpec(pack=pack.id, variant="v1", budget_s=0.1), BASE, pack, None)
        list(f.events)
        self.assertEqual((f.m["status"], f.m["invalid_views"], f.m["delivered"]), ("invalid", 1, 0))

    def test_alert_requires_visibility_confirmation_and_episode(self):
        cfg = RunSpec(pack=self.pack.id, variant="v1", budget_s=1)
        f = Flight("grid", cfg, BASE, self.pack, None)
        s = probabilities(0.9)
        self.assertIsNone(f.score_alert(s, True, "a", 0))
        alert = f.score_alert(s, False, "b", 0)
        self.assertFalse(alert["correct"])
        self.assertIsNone(f.score_alert(s, True, "c", 0))
        f.score_alert(probabilities(0.0), False, "d", 0)
        f.score_alert(s, True, "e", 0)
        self.assertTrue(f.score_alert(s, True, "f", 0)["correct"])

    def test_real_fixed_grid_then_adaptive_repeatability(self):
        model = Classifier(ASSETS / "emergency_verified.onnx")
        for strategy in ("grid", "greedy", "mcts"):
            cfg = RunSpec(pack=self.pack.id, variant="v1", budget_s=22, strategy=strategy)
            flights = [Flight(strategy, cfg, BASE, self.pack, model) for _ in range(2)]
            for f in flights:
                list(f.events)
                self.assertGreaterEqual(f.m["delivered"], 2)
                self.assertEqual(f.m["invalid_views"], 0)
            self.assertEqual(signature(flights[0]), signature(flights[1]))


if __name__ == "__main__":
    unittest.main()
