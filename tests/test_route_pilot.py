"""Route score contracts. Fixtures are geometry checks only, never study evidence."""

from collections import defaultdict
import gzip
import json
import unittest
from unittest.mock import patch

from PIL import Image

from tools import route_pilot as rp
from tools import route_review as rr


LABEL = "flooded_areas"
REGIONS = [{"category": LABEL, "box": [0.4, 0.4, 0.6, 0.6]}]
PILOT = rp.LOCAL / "route-pilot"
AVAILABLE = (
    (PILOT / "collected.json").is_file()
    and rp.REVIEW.is_file()
    and rp.KEY.is_file()
    and all(s["available"] for s in rp.scenes())
)


def rectangle(a, b):
    return [[a, 0], [b, 0], [b, 1], [a, 1]]


def observation(t, camera, crop, winner="normal", alert=False):
    return {
        "geo": {"footprint": rectangle(*camera), "ai_footprint": rectangle(*crop)},
        "measurement": {
            "time_s": t,
            "winner": winner,
            "alerts": [{"label": winner, "delivered_s": t + 0.25}] if alert else [],
        },
    }


class RouteScores(unittest.TestCase):
    def test_boundary_conventions(self):
        box = REGIONS[0]["box"]
        self.assertTrue(rp.visible(rectangle(0, 0.5), box))
        self.assertFalse(rp.visible(rectangle(0, 0.45), box))
        self.assertTrue(rp.visible(rectangle(0, 0.45), box, partial=True))
        self.assertFalse(rp.visible(rectangle(0, 0.4), box, partial=True))
        with self.assertRaisesRegex(ValueError, "Oblique"):
            rp.visible([[0, 0], [1, 0.1], [1, 1], [0, 1]], box)

    def test_visibility_prediction_confirmation_delivery_have_separate_clocks(self):
        rows = [
            observation(0, (0, 0.45), (0, 0.2), LABEL, True),
            observation(3, (0, 0.6), (0.1, 0.45)),
            observation(5, (0, 0.7), (0.2, 0.55)),
            observation(7, (0, 0.8), (0.2, 0.59), LABEL),
            observation(9, (0, 0.9), (0.2, 0.65), LABEL, True),
            observation(11, (0, 1), (0.2, 0.66), LABEL, True),
        ]
        score = rp.opportunity(rows, REGIONS, LABEL)
        self.assertEqual(
            [
                score[key]
                for key in (
                    "first_camera_overlap_s",
                    "first_camera_s",
                    "first_input_overlap_s",
                    "first_input_s",
                    "prediction_s",
                    "confirmed_s",
                    "delivery_s",
                    "delay_s",
                )
            ],
            [0, 3, 3, 5, 7, 9, 9.25, 6.25],
        )
        self.assertEqual((score["camera_samples"], score["input_samples"]), (5, 4))
        self.assertTrue(score["consecutive_inputs"])
        self.assertFalse(score["missed"])

    def test_keep_route_and_recognition_misses(self):
        rows = [
            observation(0, (0, 0.4), (0, 0.2), LABEL, True),
            observation(2, (0, 1), (0.1, 0.9), "fire", True),
            observation(4, (0, 0.4), (0, 0.2)),
            observation(6, (0, 1), (0.1, 0.9), LABEL),
        ]
        for tail in (1, 4):
            result = rp.opportunity(rows[:tail], REGIONS, LABEL)
            self.assertTrue(result["missed"])
            self.assertFalse(result["consecutive_inputs"])
            self.assertIsNone(result["delivery_s"])
            self.assertIsNone(result["delay_s"])
        self.assertIsNone(rp.opportunity(rows[:1], REGIONS, LABEL)["first_camera_s"])

    def test_camera_must_contain_input_opportunity(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            rp.opportunity([observation(0, (0, 0.4), (0.4, 0.6))], REGIONS, LABEL)

    def test_paired_averages_over_acquisition_areas(self):
        rows = []
        for scene, diff in (
            ("dallas", 1),
            ("houston-test", 2),
            ("fort-myers-east", 3),
            ("fort-myers-west", 5),
        ):
            for seed in rp.SEEDS:
                for method in ("grid", "bayes"):
                    rows.append(
                        dict(
                            scene=scene,
                            seed=seed,
                            strategy=method,
                            distance_m=seed + (diff if method == "bayes" else 0),
                        )
                    )
        stat = rp.paired(rows, "bayes", "grid", "distance_m")
        self.assertEqual(
            stat["by_area"], {"Dallas area": 1, "Houston": 2, "Fort Myers": 4}
        )
        self.assertAlmostEqual(stat["delta"], 7 / 3)
        self.assertEqual(stat["exact_two_sided_p"], 0.25)
        self.assertEqual(stat, rp.paired(rows[::-1], "bayes", "grid", "distance_m"))
        self.assertLess(stat["ci95"][0], stat["delta"])
        self.assertGreater(stat["ci95"][1], stat["delta"])


@unittest.skipUnless(AVAILABLE, "Requires local sealed route and blinded map evidence.")
class SealedEvidence(unittest.TestCase):
    def test_changed_receipt_or_key_fails_closed(self):
        with (
            patch.object(rp, "ORIGINAL_SHA", "bad"),
            self.assertRaisesRegex(ValueError, "receipt"),
        ):
            rp.seal(PILOT)
        with (
            patch.object(rp, "KEY_HASH", "bad"),
            self.assertRaisesRegex(ValueError, "lock"),
        ):
            rp.locked_review()

    def test_rescore_without_running_the_planner_or_model(self):
        with (
            patch.object(rp, "Observer", side_effect=AssertionError),
            patch.object(rp, "Search", side_effect=AssertionError),
        ):
            report = rp.score(PILOT)
        self.assertEqual(report["observations"], 1031)
        self.assertEqual(len(report["runs"]), 90)
        groups = defaultdict(set)
        for run in report["runs"]:
            groups[run["scene"], run["seed"]].add(tuple(map(tuple, run["path"])))
            self.assertEqual(len(run["capture_s"]), len(run["poses"]))
        self.assertEqual(len(groups), 30)
        self.assertEqual(set(map(len, groups.values())), {3})
        stats = report["strategies"].values()
        self.assertEqual(sum(s["camera_opportunities"] for s in stats), 0)
        self.assertEqual(sum(s["camera_overlap"] for s in stats), 1)
        self.assertEqual(sum(s["input_overlap"] for s in stats), 0)
        self.assertEqual(sum(s["missed"] for s in stats), 9)
        self.assertEqual(sum(s["unmatched_alerts"] for s in stats), 26)
        self.assertEqual(sum(s["control_alerts"] for s in stats), 2)
        self.assertEqual(len(report["paired"]), 12)

    def test_corrupt_deliveries_fail_validation(self):
        with gzip.open(PILOT / rp.trial_name(rp.FIRST, 42, "grid"), "rt") as stream:
            rows = json.load(stream)
        rows[0]["geo"]["delivered_s"] += 0.1
        span = next(s["width_m"] for s in rp.scenes() if s["id"] == rp.FIRST)
        with self.assertRaisesRegex(ValueError, "invalid observation"):
            rp.verify_rows(rows, rp.FIRST, 42, "grid", span)

    @unittest.skipUnless(
        rr.KEY.is_file() and rr.REVIEW.is_dir(),
        "Requires anonymous local sequence review.",
    )
    def test_anonymous_pixels_match_receipts(self):
        key = rp.read(rr.KEY)
        idx = rp.read(rr.REVIEW / "index.json")
        self.assertEqual(set(idx), set(key["sequences"]))
        self.assertEqual(len(idx), 18)
        self.assertEqual(sum(map(len, idx.values())), 220)
        for code, record in key["sequences"].items():
            self.assertTrue(code.isdigit())
            with gzip.open(PILOT / record["trial"], "rt") as stream:
                measurements = [r["measurement"] for r in json.load(stream)]
            self.assertEqual(idx[code], [m["time_s"] for m in measurements])
            for i, m in enumerate(measurements, 1):
                sha = (
                    m["source_sha256"]
                    if record["channel"] == "camera"
                    else m["raw"][0]["input_sha256"]
                )
                with Image.open(rr.REVIEW / code / f"{i:02}.png") as image:
                    self.assertEqual(rr.checksum(image), sha)


class SecondaryEndpoint(unittest.TestCase):
    def test_first_delivered_on_jointly_clear_views_and_no_duplicate_credit(self):
        rows = [
            observation(t, (0, 1), (0.2, 0.8), LABEL, alert)
            for t, alert in [
                (0, True),
                (1, True),
                (2, True),
                (3, False),
                (4, True),
                (7, True),
            ]
        ]
        rows[0]["geo"].update(seed=42, strategy="grid")
        result = rr.analyze(
            rows,
            ["none", "uncertain", "visible", "visible", "visible", "visible"],
            ["none", "visible", "none", "visible", "visible", "visible"],
        )
        self.assertEqual(result["first_camera_s"], 2)
        self.assertEqual(result["first_input_s"], 1)
        self.assertEqual(result["last_camera_s"], 7)
        self.assertEqual(result["last_input_s"], 7)
        self.assertEqual(result["prediction_s"], 3)
        self.assertEqual(result["confirmed_s"], 4)
        self.assertEqual(result["delivery_s"], 4.25)
        self.assertEqual(result["delay_s"], 2.25)
        self.assertTrue(result["joint_consecutive"])
        stats = rr.aggregate([result])
        self.assertEqual(stats["correct"], 1)
        self.assertEqual(stats["within_30s"], 1)
        self.assertEqual(stats["unmatched_alerts"], 1)
        self.assertEqual(stats["uncertain_alerts"], 2)
        self.assertEqual(stats["duplicate_alerts"], 1)

    def test_keep_ambiguous_routes_and_misses(self):
        row = observation(0, (0, 1), (0.2, 0.8))
        row["geo"].update(seed=42, strategy="grid")
        examples = [
            ("visible", "none"),
            ("visible", "visible"),
            ("uncertain", "uncertain"),
            ("none", "visible"),
            ("none", "none"),
        ]
        runs = [rr.analyze([row], [cam], [inp]) for cam, inp in examples]
        stats = rr.aggregate(runs)
        self.assertEqual(stats["missed"], 2)
        self.assertEqual(stats["uncertain"], 2)
        self.assertEqual(stats["no_clear_flood"], 1)
        self.assertEqual(stats["joint_opportunities"], 1)
        self.assertEqual(stats["within_30s"], 0)
        self.assertIsNone(stats["median_delay_s"])
        with self.assertRaises(ValueError):
            rr.analyze([row], ["visible"], [])

    def test_delivery_time_controls_threshold(self):
        runs = []
        for t in (29.75, 29.76):
            rows = [
                observation(0, (0, 1), (0.2, 0.8), LABEL),
                observation(t, (0, 1), (0.2, 0.8), LABEL, True),
            ]
            rows[0]["geo"].update(seed=42, strategy="grid")
            runs.append(rr.analyze(rows, ["visible"] * 2, ["visible"] * 2))
        stats = rr.aggregate(runs)
        self.assertEqual(stats["correct"], 2)
        self.assertEqual(stats["within_30s"], 1)

    def test_missing_lock_prevents_join(self):
        with (
            patch.object(rr, "MARKS_HASH", None),
            patch.object(rp, "seal", side_effect=AssertionError),
        ):
            with self.assertRaisesRegex(ValueError, "lock"):
                rr.score()


class ArchivedAnnotations(unittest.TestCase):
    def test_bundled_mark_locks_and_timeline_mismatch(self):
        archive = rp.archive()
        self.assertEqual(rp.record_hash(archive["maps"]), rp.REVIEW_HASH)
        self.assertEqual(rp.record_hash(archive["map_key"]), rp.KEY_HASH)
        self.assertEqual(rp.record_hash(archive["sequences"]), rr.MARKS_HASH)
        self.assertEqual(len(rr.locked_sequences(archived=True)), 9)
        with self.assertRaisesRegex(ValueError, "New review"):
            rr.verify_timeline(
                [[0, "changed"]], next(iter(archive["timeline_sha256"].values()))
            )
        with (
            patch.object(rp, "ANNOTATIONS_HASH", "bad"),
            self.assertRaisesRegex(ValueError, "changed"),
        ):
            rp.archive()

    @unittest.skipUnless(
        AVAILABLE and rr.MARKS.is_file() and rr.KEY.is_file(),
        "Requires the sealed local evidence.",
    )
    def test_reproduce_with_only_annotations_and_capture_logs(self):
        direct = rr.score()
        maps = rp.locked_review()
        with (
            patch.object(rr, "REVIEW", None),
            patch.object(rr, "MARKS", None),
            patch.object(rr, "KEY", None),
            patch.object(rp, "REVIEW", None),
            patch.object(rp, "KEY", None),
        ):
            self.assertEqual(maps, rp.locked_review(archived=True))
            self.assertEqual(direct, rr.score(archived=True))
        self.assertEqual(direct["observations"], 110)
        totals = direct["total"]
        self.assertEqual(
            (totals["camera_opportunities"], totals["input_opportunities"]), (7, 7)
        )
        self.assertEqual(
            (totals["correct"], totals["missed"], totals["within_30s"]), (4, 3, 3)
        )
        self.assertEqual(
            (
                totals["duplicate_alerts"],
                totals["uncertain_alerts"],
                totals["unmatched_alerts"],
            ),
            (2, 3, 0),
        )
        self.assertEqual(sum(v["disagree"] for v in direct["repeats"].values()), 0)
