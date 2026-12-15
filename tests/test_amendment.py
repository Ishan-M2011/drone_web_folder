"""Exercise review integrity and uncertainty on synthetic data only."""

from unittest import TestCase
from unittest.mock import patch
from datetime import datetime, timezone
from pydantic import ValidationError
from flight_lab import study
from flight_lab.core import digest


class AmendmentTests(TestCase):
    def setUp(self):
        self.spec = dict(
            locked_utc="2020-01-01T00:00:00Z",
            clips=[
                dict(
                    id="x",
                    label="flooded_areas",
                    frames=72,
                    sha256="d" * 64,
                    duration_s=3,
                )
            ],
        )
        self.review = study.Submission(
            protocol_sha256="test",
            annotation_source=study.AI,
            reviewed_blind=True,
            annotations={"x": dict(original=[[12, 71]], crop=[])},
            seal=dict(
                locked_utc=datetime.now(timezone.utc),
                amendment_sha256=digest(study.AMENDMENT.read_bytes()),
                evidence={
                    "x": {
                        mode: dict(
                            sequence=mode,
                            source_sha256="d" * 64,
                            decoded_rgb_sha256="a" * 64,
                            frames_reviewed=72,
                            native_checks="Synthetic fixture",
                            rationale="Fixture only",
                            uncertain=[[0, 11]] if mode == "original" else [[0, 71]],
                            uncertainty_reason="Ambiguous reflection",
                        )
                        for mode in ("original", "crop")
                    }
                },
            ),
        )

    def test_missing_reviewer_type_or_incomplete_evidence(self):
        payload = self.review.model_dump()
        del payload["annotation_source"]
        with self.assertRaises(ValidationError):
            study.Submission(**payload)
        for attr, value in (
            ("frames_reviewed", 71),
            ("uncertainty_reason", ""),
            ("source_sha256", "e" * 64),
            ("uncertain", [(2, 12)]),
        ):
            altered = self.review.model_copy(deep=True)
            setattr(altered.seal.evidence["x"]["original"], attr, value)
            with self.assertRaises(ValueError):
                study.validate(altered, self.spec, "test")

    def test_changed_annotation_rejected_before_inference(self):
        before = digest(study.canonical(self.review))
        self.review.annotations["x"].original = [(13, 71)]
        with (
            patch.object(study, "frozen", return_value=(self.spec, "test")),
            patch.object(study, "analyze") as predictor,
        ):
            with self.assertRaises(ValueError):
                study.evaluate(self.review, before)
            predictor.assert_not_called()

    def test_ambiguous_crop_never_counted_as_absent(self):
        study.validate(self.review, self.spec, "test")
        result = study.grade(
            self.spec,
            self.review,
            [
                dict(
                    samples=[
                        dict(
                            frame=8,
                            capture_s=8 / 24,
                            alert=dict(
                                label="flooded_areas", delivered_s=8 / 24 + 0.25
                            ),
                        )
                    ]
                )
            ],
        )
        self.assertEqual(result["misses"], 1)
        self.assertEqual(result["never_in_crop_misses"], 0)
        self.assertEqual(result["visible_crop_misses"], 0)
        self.assertEqual(result["uncertain_crop_misses"], 1)
        self.assertEqual(result["flights"][0]["crop_status"], "uncertain")
        self.assertIsNone(result["flights"][0]["B"])
        self.assertIsNone(result["flights"][0]["C"])
        self.assertEqual(result["annotation_source"], study.AI)
