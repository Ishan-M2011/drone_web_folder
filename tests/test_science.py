"""Check the scientific contract with synthetic video clocks and real Maple views.

No study footage, annotations or study predictions are read by this suite.
"""

from contextlib import nullcontext
from fractions import Fraction
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
from pydantic import ValidationError

from flight_lab import media, routes, study
from flight_lab.core import BUILD, LABELS, NORTH, ONNX, PIN, digest, pack
from flight_lab.engine import advance_streak


FLOOD = "flooded_areas"
IDENTITY = "b" * 64  # Synthetic protocol only.


def scores(label=FLOOD, confidence=0.75):
    values = dict.fromkeys(LABELS, 0.0)
    values[label] = confidence
    values["normal" if label != "normal" else FLOOD] = 1 - confidence
    return values


def synthetic_video(count, predictions):
    """Use the real sampler and alert code, replacing file I/O and inference."""
    pixels = Image.new("RGB", (224, 224))
    frames = (
        SimpleNamespace(
            pts=50 * i, time_base=Fraction(1, 1200), to_image=pixels.copy
        )
        for i in range(count)
    )
    container = SimpleNamespace(decode=lambda video: frames)
    predictions = iter(predictions)

    def predict(image):
        # Deliberately larger than the configured delay to test clock separation.
        return dict(input=image, scores=next(predictions), inference_ms=920.0)

    classifier = SimpleNamespace(predict=predict, info={})
    with (
        patch.object(media.av, "open", return_value=nullcontext(container)),
        patch.object(media, "model", return_value=classifier),
        patch.object(media, "sha256_file", return_value="synthetic"),
    ):
        return media.analyze(
            "synthetic", dict(sha256="synthetic", frames=count, duration_s=count / 24)
        )


class TimingChecks(unittest.TestCase):
    def test_threshold_class_change_and_resets(self):
        self.assertEqual(advance_streak(None, 0, scores()), (FLOOD, 1, False))
        self.assertEqual(advance_streak(FLOOD, 1, scores()), (FLOOD, 2, True))
        self.assertEqual(advance_streak(FLOOD, 2, scores()), (FLOOD, 3, False))
        self.assertEqual(
            advance_streak(FLOOD, 1, scores("fire")), ("fire", 1, False)
        )
        for invalid in (None, {}, scores("normal"), scores(FLOOD, 0.74999)):
            with self.subTest(invalid=invalid):
                self.assertEqual(advance_streak(FLOOD, 1, invalid), (None, 0, False))

    def test_one_alert_per_episode_on_delivery(self):
        trace = synthetic_video(
            6 * 24, [scores(label) for label in (FLOOD, FLOOD, FLOOD, "normal", FLOOD, FLOOD)]
        )
        samples = trace["samples"]
        self.assertEqual([s["frame"] for s in samples], [0, 24, 48, 72, 96, 120])
        self.assertEqual([s["streak"] for s in samples], [1, 2, 3, 0, 1, 2])
        for second, sample in enumerate(samples):
            self.assertEqual(sample["capture_s"], second)
            self.assertEqual(sample["pts"] * Fraction(sample["time_base"]), second)
            self.assertEqual(sample["available_s"], second + 0.25)
            self.assertEqual(sample["forward_ms"], 920)
        self.assertEqual(
            [(a["capture_s"], a["delivered_s"]) for a in trace["alerts"]],
            [(1, 1.25), (5, 5.25)],
        )

    def test_end_boundary_and_fresh_streak_on_every_clip(self):
        for frame_count, delivered in ((29, False), (30, True), (29, False)):
            with self.subTest(frame_count=frame_count):
                trace = synthetic_video(frame_count, [scores(), scores()])
                first, last = trace["samples"]
                self.assertEqual(first["streak"], 1)
                self.assertIsNone(first["alert"])
                self.assertEqual(last["delivered"], delivered)
                self.assertEqual(last["available_s"], 1.25 if delivered else None)
                self.assertEqual(len(trace["alerts"]), int(delivered))


def clip(name, label=FLOOD, seconds=15):
    return dict(id=name, label=label, duration_s=seconds, frames=seconds * 24)


def review(**annotations):
    return study.Submission(
        protocol_sha256=IDENTITY, reviewed_blind=True, annotation_source=study.HUMAN, annotations=annotations
    )


def episodes(*alerts):
    """Synthetic confirmed episodes, specified by confirming capture and label."""
    return dict(
        samples=[
            dict(
                frame=t * 24,
                capture_s=t,
                alert=dict(label=label, capture_s=t, delivered_s=t + 0.25),
            )
            for t, label in alerts
        ]
    )


class BlindScoringChecks(unittest.TestCase):
    def test_invalid_reviews_stop_before_any_inference(self):
        spec = dict(clips=[clip("a"), clip("b", "normal")])
        empty = dict(original=[], crop=[])
        valid = review(a=empty, b=empty)
        invalid = [
            review(a=empty),
            review(a=empty, b=empty, other=empty),
            valid.model_copy(update={"reviewed_blind": False}),
            valid.model_copy(update={"protocol_sha256": "c" * 64}),
        ]
        for intervals in (
            [(-1, 4)], [(1, 360)], [(5, 4)], [(0, 3), (3, 4)], [(8, 9), (1, 2)]
        ):
            for field in ("original", "crop"):
                invalid.append(review(a={**empty, field: intervals}, b=empty))
        with (
            patch.object(study, "frozen", return_value=(spec, IDENTITY)),
            patch.object(study, "source") as source,
            patch.object(study, "analyze") as analyze,
        ):
            for submission in invalid:
                with self.subTest(submission=submission), self.assertRaises(ValueError):
                    study.evaluate(submission)
            source.assert_not_called()
            analyze.assert_not_called()

    def test_missing_channel_and_noninteger_marks_are_invalid(self):
        for marks in (
            dict(original=[]),
            dict(crop=[]),
            dict(original=[(False, 3)], crop=[]),
            dict(original=[], crop=[(0.5, 3)]),
        ):
            with self.subTest(marks=marks), self.assertRaises(ValidationError):
                review(a=marks)

    def test_grade_uses_capture_for_visibility_and_delivery_for_c(self):
        spec = dict(clips=[clip("a")])
        # First alert arrives after A but was captured before A. Frame 168 falls
        # in a visibility gap. Frames 240 and 312 are both inclusive endpoints.
        submission = review(
            a=dict(original=[(27, 96), (240, 312)], crop=[(252, 359)])
        )
        study.validate(submission, spec, IDENTITY)
        trace = episodes((1, FLOOD), (4, "fire"), (7, FLOOD), (10, FLOOD), (13, FLOOD))
        result = study.grade(spec, submission, [trace])
        first, wrong, gap, start, end = trace["alerts"]
        self.assertTrue(first["early"])
        self.assertTrue(wrong["wrong_class"] and wrong["source_visible"])
        self.assertFalse(gap["source_visible"] or gap["early"])
        self.assertTrue(start["correct"] and end["correct"])
        self.assertEqual(result["correctly_alerted_flights"], 1)
        self.assertEqual(result["correct_alerts"], 2)
        self.assertEqual(result["confirmed_alerts"], 5)
        row = result["flights"][0]
        self.assertEqual(row["false_alerts"], 3)
        self.assertEqual((row["A"], row["B"], row["C"]), (1.125, 10.5, 10.25))
        self.assertEqual(row["crop_delay_s"], 9.375)
        self.assertEqual(row["confirmation_delay_s"], -0.25)
        self.assertEqual(row["total_delay_s"], 9.125)
        self.assertIsNone(result["normal_false_alerts_per_minute"])

    def test_zero_detections_keep_misses_and_pool_all_normal_minutes(self):
        spec = dict(
            clips=[
                clip("unseen"), clip("crop_first"), clip("outside"),
                clip("short", "normal"), clip("long", "normal", 75),
            ]
        )
        empty = dict(original=[], crop=[])
        submission = review(
            unseen=empty,
            crop_first=dict(original=[(48, 48)], crop=[(0, 47)]),
            outside=dict(original=[(0, 359)], crop=[]),
            short=empty,
            long=empty,
        )
        study.validate(submission, spec, IDENTITY)
        result = study.grade(
            spec,
            submission,
            [episodes(), episodes(), episodes(), episodes((1, FLOOD), (4, "fire")), episodes()],
        )
        self.assertEqual(result["evaluated_flights"], 5)
        self.assertEqual(result["flood_flights"], 3)
        self.assertEqual(result["correctly_alerted_flights"], 0)
        self.assertEqual(result["misses"], 3)
        self.assertEqual(result["never_in_crop_misses"], 2)
        self.assertEqual(result["visible_crop_misses"], 1)
        self.assertEqual(result["normal_minutes"], 1.5)
        self.assertEqual(result["normal_false_alerts"], 2)
        self.assertAlmostEqual(result["normal_false_alerts_per_minute"], 2 / 1.5)
        unseen, reversed_marks, outside, short, long = result["flights"]
        for row in result["flights"]:
            self.assertIsNone(row["C"])
            self.assertIsNone(row["confirmation_delay_s"])
            self.assertIsNone(row["total_delay_s"])
        self.assertIsNone(unseen["A"])
        self.assertIsNone(unseen["crop_delay_s"])
        self.assertEqual(reversed_marks["crop_delay_s"], -2)
        self.assertEqual(outside["A"], 0)
        self.assertIsNone(outside["B"])
        self.assertFalse(short["miss"] or long["miss"])

    def test_correct_alert_can_precede_any_crop_visibility(self):
        spec = dict(clips=[clip("a")])
        submission = review(a=dict(original=[(0, 359)], crop=[]))
        result = study.grade(spec, submission, [episodes((1, FLOOD))])
        row = result["flights"][0]
        self.assertEqual(row["C"], 1.25)
        self.assertEqual(row["total_delay_s"], 1.25)
        self.assertIsNone(row["confirmation_delay_s"])
        self.assertEqual(result["never_in_crop"], 1)
        self.assertEqual(result["never_in_crop_misses"], 0)


class MapleChecks(unittest.TestCase):
    def test_all_matched_flights_against_saved_routes(self):
        count = 0
        for heading in (0, 180):
            for variant in ("v1", "v2"):
                old = routes.archive(heading, variant)
                self.assertEqual(old["source_commit"], NORTH if heading == 0 else PIN)
                comparison = routes.compare(heading, variant)
                cfg = comparison["config"]
                self.assertEqual(cfg["model_info"]["sha256"], ONNX)
                self.assertEqual((cfg["budget_s"], cfg["seed"]), (90, 42))
                self.assertEqual((cfg["confidence"], cfg["confirmations"]), (0.75, 2))
                self.assertEqual(cfg["timing_settings"]["sample"], 1)
                self.assertEqual(cfg["timing_settings"]["delay"], 0.25)
                flights = {f["strategy"]: f for f in comparison["flights"]}
                self.assertEqual(set(flights), {"grid", "greedy", "mcts"})
                for saved in old["flights"]:
                    method = saved["strategy"]
                    with self.subTest(heading=heading, variant=variant, method=method):
                        actual = flights[method]
                        self.check_metrics(actual["metrics"], variant, heading, method)
                        count += self.check_route(actual, saved, variant)
        self.assertEqual(count, 191)

    def check_metrics(self, metrics, variant, heading, method):
        self.assertEqual(metrics["elapsed_s"], 90)
        self.assertEqual(metrics["invalid_views"], 0)
        self.assertEqual(metrics["false_alerts"], 0)
        self.assertIsNone(metrics["first_correct_s"])
        self.assertEqual(metrics["miss"], variant == "v1")
        self.assertEqual(metrics["timeout"], variant == "v1")
        if variant == "v2":
            self.assertIsNone(metrics["first_visible_s"])
            self.assertIsNone(metrics["first_crop_s"])
        elif heading == 0:
            self.assertEqual(metrics["first_visible_s"], 0)
            self.assertEqual(metrics["first_crop_s"], 10.8 if method == "mcts" else 5.9)
        else:
            first = 12.8 if method == "greedy" else 5.9
            self.assertEqual(metrics["first_visible_s"], first)
            self.assertEqual(metrics["first_crop_s"], first)

    def check_route(self, actual, saved, variant):
        def observations(flight):
            return [e for e in flight["events"] if e["kind"] == "observation"]

        events = observations(actual)
        self.assertEqual(len(events), len(observations(saved)))
        for obs, old in zip(events, observations(saved), strict=True):
            frame, _ = pack().view(variant, (obs["x"], obs["y"]), obs["heading"], 18, 55)
            self.assertEqual(obs["frame_id"], frame)
            self.assertEqual(frame, old["frame_id"])
            self.assertEqual(obs["capture_t"], old["capture_t"])
            self.assertEqual(obs["available_s"], obs["capture_t"] + 0.25)
            self.assertEqual(obs["available_s"], old["t"])
            self.assertEqual(obs["visible"], obs["original_rays"] >= 31)
            self.assertEqual(obs["crop_visible"], obs["crop_hits"] > 0)
            self.assertEqual(obs["winner"], "normal")
            self.assertEqual(obs["streak"], 0)
            self.assertIsNone(obs["alert_delivery_s"])
            self.assertEqual(list(obs["scores"]), LABELS)
            for key in LABELS:
                self.assertAlmostEqual(obs["scores"][key], old["scores"][key], delta=1e-4)
        return len(events)

    def test_bayesian_crop_matches_exact_pixels_and_archived_vector(self):
        saved = routes.archive(180, "v1")
        greedy = next(f for f in saved["flights"] if f["strategy"] == "greedy")
        obs = next(
            e for e in greedy["events"]
            if e["kind"] == "observation" and e["capture_t"] == 12.8
        )
        frame_id = "dd0e41d6817d3f54d72e"
        self.assertEqual(obs["frame_id"], frame_id)
        self.assertEqual(obs["available_s"], 13.05)
        self.assertEqual(obs["winner"], "normal")
        self.assertEqual(advance_streak(FLOOD, 1, obs["scores"]), (None, 0, False))
        self.assertAlmostEqual(obs["original_pct"], 28.9, places=1)
        self.assertAlmostEqual(obs["crop_pct"], 43.3, places=1)
        self.assertAlmostEqual(100 * obs["scores"][FLOOD], 0.01124, places=5)
        self.assertAlmostEqual(100 * obs["scores"]["normal"], 99.5285, places=4)
        with Image.open(pack().files[frame_id]) as source:
            resized = source.convert("RGB").resize((336, 224), Image.Resampling.BILINEAR)
            crop = resized.crop((56, 0, 280, 224))
        self.assertEqual(digest(crop.tobytes()), obs["crop_rgb_sha256"])
        with Image.open(BUILD / "maple" / f"{frame_id}.png") as exported:
            self.assertEqual(exported.size, (224, 224))
            self.assertEqual(exported.tobytes(), crop.tobytes())
