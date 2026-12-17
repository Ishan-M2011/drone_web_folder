"""Exercise annotation masks, event assignment, blinded export and archived scoring."""

import csv
import gzip
import io
import json
import unittest
from unittest.mock import patch

from flight_lab import measures as m
from flight_lab.core import ROOT
from flight_lab.recordings import catalog
from tools.verify_gen3_metrics import verify


FLOOD, FIRE, COLLAPSE, TRAFFIC = m.TASKS
RECORD = dict(id="U01", sha256="verified", group="imported", duration_s=60.0)
PILOT = ROOT / "exports/local/route-pilot"


def ref(*events, **extras):
    return dict(
        dict(
            annotation_source="test review",
            lock="sealed",
            sha256="verified",
            events=list(events),
            scope=list(m.TASKS),
            reviewed_intervals=[[0.0, 60.0]],
        ),
        **extras,
    )


def event(label, spans, ident="1", uncertain=(), crop=None):
    return dict(
        label=label,
        id=ident,
        clear=spans,
        uncertain=list(uncertain),
        crop=crop,
        confidence=0.93,
    )


def sample(t, positives=(), alerts=(), **extra):
    scores = {k: 0.99 if k in positives else 0.01 for k in m.TASKS}
    return dict(
        dict(
            time_s=t,
            frame=int(t * 24),
            mode="letterbox",
            scores=scores,
            positive=list(positives),
            alerts=[
                dict(label=k, confidence=scores[k], confirmed_s=t, delivered_s=t + 0.25)
                for k in alerts
            ],
            review_flags=[],
            inference_ms=5.0,
            processing_ms=10.0,
        ),
        **extra,
    )


class MeasuredFlight(unittest.TestCase):
    def test_duplicate_unknown_expired_and_missed(self):
        review = ref(
            event(FLOOD, [[0.3, 4], [8, 12]], crop=[[3, 4]]),
            event(FIRE, [[0, 5]], "2", [[5, 10]]),
            event(TRAFFIC, [[58, 60]], "3"),
        )
        rows = [
            sample(0, [FLOOD], [FLOOD]),
            sample(0.5, [FLOOD, FIRE]),
            sample(2, [FLOOD], [FLOOD]),
            sample(8, [FLOOD, FIRE], [FLOOD, FIRE]),
            sample(59.9, [TRAFFIC], [TRAFFIC]),
        ]
        report = m.summarize(RECORD, rows, review)
        self.assertEqual(
            [a["status"] for a in report["alerts"]],
            ["false", "correct", "duplicate", "unknown", "expired"],
        )
        flood, fire, traffic = report["events"]
        self.assertEqual(flood["first_source_s"], 0.3)
        self.assertEqual(flood["first_center_s"], 3)
        self.assertEqual(flood["first_input_s"], 0.3)
        self.assertEqual(flood["first_input_sample_s"], 0.5)
        self.assertEqual(flood["prediction_s"], 0.5)
        self.assertEqual(flood["confirmed_s"], 2)
        self.assertEqual(flood["delivery_s"], 2.25)
        self.assertAlmostEqual(flood["delay_s"], 1.95)
        self.assertEqual(traffic["confirmed_s"], 59.9)
        self.assertIsNone(traffic["delivery_s"])
        self.assertEqual(fire["status"], "miss")
        stats = report["totals"]
        self.assertEqual(stats["precision"], 1 / 3)
        self.assertEqual(stats["lower_precision"], 1 / 4)
        self.assertEqual(stats["upper_precision"], 2 / 4)
        self.assertEqual(stats["recall"], 1 / 3)
        self.assertEqual(stats["within_30s"], 1)
        self.assertEqual(stats["timely_fraction"], 1 / 3)
        self.assertEqual(stats["misses"], 2)
        self.assertEqual(stats["delivered"], 4)
        self.assertEqual(report["performance"]["fps"], 100)
        self.assertEqual(report["performance"]["first_confirmation_s"], 0)
        self.assertEqual(report["performance"]["first_delivery_s"], 0.25)
        self.assertIsNone(stats["macro_f1"])

    def test_separate_frame_cutoffs_and_confirmation(self):
        review = ref(*(event(k, [[j, j + 1]], str(j)) for j, k in enumerate(m.TASKS)))
        rows = [
            sample(0, [FLOOD, FIRE]),
            sample(1, [FIRE]),
            sample(2, [], [COLLAPSE]),
            sample(3, [TRAFFIC]),
        ]
        report = m.summarize(RECORD, rows, review)
        collapse = report["events"][2]
        self.assertEqual(collapse["delivery_s"], 2.25)
        self.assertIsNone(collapse["prediction_s"])
        fire = report["per_category"][FIRE]
        self.assertEqual((fire["tp"], fire["tn"], fire["fp"], fire["fn"]), (1, 2, 1, 0))
        self.assertEqual(fire["false_positive_rate"], 1 / 3)
        self.assertEqual(fire["frame_f1"], 2 / 3)
        self.assertEqual(fire["average_precision"], 0.5)
        self.assertEqual(report["totals"]["positive_categories"], 4)
        self.assertAlmostEqual(report["totals"]["macro_f1"], (1 + 2 / 3 + 0 + 1) / 4)

    def test_suppression_rearm_and_inclusive_30s(self):
        incident_a = event(FLOOD, [[0, 1], [28, 30]])
        incident_b = event(FLOOD, [[30, 59]], "2")
        rows = [
            sample(0),
            sample(29.75, [FLOOD], [FLOOD]),
            sample(31, [FLOOD], [FLOOD]),
        ]
        r = m.summarize(RECORD, rows, ref(incident_a, incident_b))
        self.assertEqual(r["totals"]["within_30s"], 2)
        self.assertEqual(r["totals"]["duplicates"], 0)
        self.assertEqual([x["event_id"] for x in r["alerts"]], ["1", "2"])
        self.assertEqual(r["events"][0]["delay_s"], 30.0)
        self.assertEqual(r["events"][1]["delay_s"], 1.25)

    def test_coverage_clipped_at_known_boundaries_and_source_end(self):
        review = ref(normal=[[0, 0.3], [3, 5], [59, 60]], reviewed_intervals=None)
        rows = [
            sample(0, [FLOOD, FIRE], [FIRE]),
            sample(0.3, [FLOOD], [FLOOD]),
            sample(3),
            sample(59.25),
        ]
        report = m.summarize(RECORD, rows, review)
        t = report["totals"]
        self.assertAlmostEqual(t["normal_s"], 0.3 + 1.05 + 0.75)
        self.assertEqual(t["normal_false"], 1)
        self.assertAlmostEqual(t["false_per_normal_hour"], 3600 / (0.3 + 1.05 + 0.75))
        self.assertEqual(t["false_positive_rate"], 2 / 12)
        self.assertEqual(report["alerts"][1]["status"], "unknown")
        partial = m.summarize(RECORD, [sample(0), sample(3)], review)
        self.assertAlmostEqual(partial["totals"]["normal_s"], 0.3 + 1.05)

    def test_partial_scope_never_turns_into_normal_flight_credit(self):
        review = ref(event(FLOOD, [[0, 1]], uncertain=[[1, 2]]), scope=[FLOOD])
        rows = [
            sample(0),
            sample(1, [FLOOD], [FLOOD]),
            sample(2, [FIRE, FLOOD], [FIRE, FLOOD]),
        ]
        result = m.summarize(RECORD, rows, review)
        self.assertIsNone(result["totals"]["false_per_normal_hour"])
        self.assertIsNone(result["totals"]["normal_s"])
        self.assertIsNone(result["per_category"][FIRE]["precision"])
        self.assertAlmostEqual(
            result["per_category"][FLOOD]["false_per_negative_hour"], 3600 / 1.05
        )
        self.assertEqual(
            [a["status"] for a in result["alerts"]],
            ["unknown", "out of scope", "false"],
        )

    def test_failure_is_retained_and_cannot_supply_true_negatives(self):
        rows = [
            dict(frame=0, time_s=0, error="decoder failed"),
            sample(1, review_flags=[COLLAPSE]),
        ]
        report = m.summarize(RECORD, rows, ref(event(FIRE, [[0, 1]])))
        self.assertEqual(report["totals"]["misses"], 1)
        self.assertEqual(report["totals"]["review_flags"], 1)
        self.assertEqual(report["totals"]["delivered"], 0)
        self.assertEqual(report["performance"]["unanswered"], 1)
        self.assertEqual(report["per_category"][FIRE]["tn"], 1)
        self.assertEqual(report["per_category"][FIRE]["fn"], 0)
        self.assertEqual(report["per_category"][FIRE]["unanswered_labels"], 1)
        self.assertEqual(
            m.summarize(RECORD, [], ref(event(FIRE, [[1, 2]])))["totals"]["misses"], 1
        )

    def test_no_labels_no_invented_truth(self):
        result = m.summarize(RECORD, [sample(0, [FLOOD], [FLOOD])])
        self.assertFalse(result["reviewed"])
        self.assertEqual(result["alerts"][0]["status"], "unknown")
        self.assertEqual(result["totals"]["delivered"], 1)
        for field in (
            "events",
            "misses",
            "hits",
            "within_30s",
            "recall",
            "recognition",
            "precision",
            "accuracy",
            "macro_f1",
            "normal_s",
            "false_alerts",
            "lower_precision",
            "upper_precision",
        ):
            self.assertIsNone(result["totals"][field])
        with self.assertRaisesRegex(ValueError, "different media"):
            m.summarize(RECORD, [sample(0)], ref(sha256="other"))
        for timestamps in [[1, 1], [2, 1], [-1], [61], [float("nan")]]:
            with self.assertRaisesRegex(ValueError, "presentation timestamps"):
                m.summarize(
                    RECORD,
                    [sample(v) for v in timestamps if v == v]
                    or [dict(sample(0), time_s=float("nan"))],
                    ref(),
                )

    def test_first_visibility_restricted_to_an_exactly_reviewed_view(self):
        reference = ref(event(FIRE, [[0.1, 4]], crop=[[2.5, 4]]))
        rows = [sample(0, mode="center"), sample(3, mode="center")]
        e = m.summarize(RECORD, rows, reference)["events"][0]
        self.assertEqual(e["first_input_s"], 2.5)
        self.assertEqual(e["first_input_sample_s"], 3)
        for mode, model in (("center", "ladi"), ("region", "aider")):
            r = m.summarize(RECORD, [sample(0, mode=mode, model_id=model)], reference)
            self.assertIsNone(r["events"][0]["first_input_s"])
        self.assertIsNone(
            m.summarize(RECORD, rows, ref(event(FIRE, [[0, 3]])))["events"][0][
                "first_input_s"
            ]
        )

    def test_blind_and_full_csv_are_separate_and_safe_for_spreadsheets(self):
        rows = [sample(0, [FIRE], [FIRE]), dict(time_s=1, error="=HYPERLINK()")]
        source = ref(event(FIRE, [[0, 0.8]], ident="secret case"))
        trial = dict(
            record=RECORD,
            models={
                "gen3": dict(rows=rows, summary=None),
                "aider": dict(rows=[], error="stopped", status="failed"),
            },
        )
        with patch.object(
            m, "locked_reference", side_effect=AssertionError("review accessed")
        ):
            anonymous = m.csv_export(trial)
        self.assertNotIn("secret case", anonymous)
        self.assertNotIn("review_sha256", anonymous)
        self.assertIn("'=HYPERLINK()", anonymous)
        trial["models"]["gen3"]["summary"] = m.summarize(RECORD, rows, source)
        output = list(csv.DictReader(io.StringIO(m.csv_export(trial))))
        self.assertEqual(
            [r["section"] for r in output],
            ["summary"]
            + ["category"] * 4
            + ["event", "alert", "observation", "observation", "run"],
        )
        self.assertEqual(output[-1]["run_error"], "stopped")
        self.assertEqual(output[0]["annotation_source"], source["annotation_source"])
        self.assertEqual(output[5]["event_id"], "secret case")
        self.assertEqual(output[5]["delivery_s"], "0.25")
        self.assertEqual(output[7]["score_fire"], "0.99")
        self.assertEqual(output[7]["positive"], '["fire"]')

    @unittest.skipUnless(
        (ROOT / "assets/research/blind-lock.json").is_file(),
        "Private review unavailable",
    )
    def test_original_locked_marks_preserve_other_and_real_crop_times(self):
        media = {r["id"]: r for r in catalog()}
        r = m.summarize(media["P02"], [sample(0)])
        self.assertEqual(r["totals"]["misses"], 2)
        self.assertFalse(r["events"][1]["supported"])
        self.assertEqual(r["events"][1]["category"], "other")
        self.assertEqual(r["events"][2]["status"], "uncertain")
        self.assertEqual(r["totals"]["normal_s"], 0)
        earlier = m.summarize(media["study-b"], [sample(0, mode="center")])
        self.assertEqual(earlier["events"][0]["first_source_s"], 15.0)
        self.assertEqual(earlier["events"][0]["first_input_s"], 19.0)

    @unittest.skipUnless(
        (PILOT / "collected.json").is_file(), "Local route receipts absent"
    )
    def test_only_matching_houston_pixels_are_reviewed(self):
        record = dict(id="houston-harvey", duration_s=90.0, group="map", sha256="study")
        with gzip.open(PILOT / "houston-harvey-45-grid.json.gz") as f:
            rows = [dict(r["measurement"], geo=r["geo"]) for r in json.load(f)]
        report = m.summarize(record, rows)
        self.assertEqual(report["reviewed_samples"], len(rows))
        self.assertEqual(report["events"][0]["first_source_s"], 0)
        self.assertAlmostEqual(report["events"][0]["first_input_s"], 9.35850215)
        self.assertEqual(
            report["performance"]["distance_m"], rows[-1]["geo"]["distance_m"]
        )
        self.assertEqual(
            report["performance"]["search_time_s"], rows[-1]["geo"]["delivered_s"]
        )
        self.assertIsNone(report["totals"]["false_per_normal_hour"])
        changed = [dict(r, raw=[dict(input_sha256="different")]) for r in rows]
        self.assertIsNone(m.summarize(record, changed)["events"][0]["first_input_s"])
        for bad in [
            dict(source_sha256="different"),
            dict(size=[540, 960]),
            dict(geo=dict(scene_id="another")),
        ]:
            self.assertFalse(m.summarize(record, [dict(rows[0], **bad)])["reviewed"])
        reduced = [
            dict(rows[0], mode="letterbox"),
            dict(rows[1], source_sha256="different", mode="letterbox"),
        ]
        result = m.summarize(record, reduced)
        self.assertEqual(result["reviewed_samples"], 1)
        self.assertEqual(result["events"][0]["first_input_s"], 0)
        self.assertEqual(result["alerts"][0]["status"], "unknown")
        self.assertEqual(result["totals"]["misses"], 1)

    @unittest.skipUnless(
        (ROOT / "exports/gen3/tests/fresh-decisions.npz").is_file(),
        "Private Gen3 study unavailable",
    )
    def test_locked_aggregate_metrics_on_full_strict_uav_panel(self):
        diagnostics = verify()
        self.assertEqual(diagnostics["samples"], 23843)
        self.assertEqual(diagnostics["detected"], 14)
        self.assertEqual(diagnostics["within30"], 12)
        self.assertEqual(diagnostics["precision"], 15 / 73)
        self.assertAlmostEqual(diagnostics["rate_normal"], 28 / 4.041888771800658)
        self.assertAlmostEqual(diagnostics["macro_f1"], 0.258278609)
