"""Check all demo samples against an independent decode and the verified CPU graph."""

from fractions import Fraction
from unittest import TestCase
from unittest.mock import patch
import av
from PIL import Image
from flight_lab import study
from flight_lab.core import ROOT, BUILD, LABELS, read, digest, model
from flight_lab.media import source


class Replay(TestCase):
    def test_source_to_all_138_samples(self):
        count = 0
        for key in LABELS:
            trace = read(BUILD / key / "trace.json")
            self.assertEqual(trace["model"]["sha256"], model().info["sha256"])
            with av.open(str(source(key))) as video:
                rows = iter(trace["samples"])
                for frame in video.decode(video=0):
                    t = frame.pts * frame.time_base
                    if t.denominator != 1:
                        continue
                    with self.subTest(clip=key, time=float(t)):
                        row = next(rows)
                        self.assertEqual(t, Fraction(row["frame"], 24))
                        self.assertEqual(row["capture_s"], float(t))
                        self.assertEqual(row["available_s"], float(t) + 0.25)
                        rgb = frame.to_image().convert("RGB")
                        resized = rgb.resize((398, 224), Image.Resampling.BILINEAR)
                        expected = resized.crop((87, 0, 311, 224))
                        with Image.open(
                            BUILD / key / f"{row['frame']}.png"
                        ) as exported:
                            self.assertEqual(exported.tobytes(), expected.tobytes())
                        self.assertEqual(
                            digest(expected.tobytes()), row["crop_rgb_sha256"]
                        )
                        result = model().predict(rgb)
                        self.assertEqual(list(row["scores"]), LABELS)
                        self.assertEqual(result["scores"], row["scores"])
                        self.assertEqual(
                            max(result["scores"], key=result["scores"].get),
                            row["winner"],
                        )
                        count += 1
                self.assertIsNone(next(rows, None))
        self.assertEqual(count, 138)

    def test_full_grading_path_uses_demo_fixtures_only(self):
        demos = read(ROOT / "protocols" / "library.json")
        chosen = [
            d | {"label": d["id"]}
            for d in demos
            if d["id"] in {"normal", "flooded_areas"}
        ]
        identity = "fixture"
        submission = study.Submission(
            protocol_sha256=identity, annotation_source=study.HUMAN,
            reviewed_blind=True,
            annotations={
                c["id"]: dict(
                    original=[] if c["id"] == "normal" else [[0, 647]],
                    crop=[] if c["id"] == "normal" else [[6, 647]],
                )
                for c in chosen
            },
        )

        def demo_file(key, study_flag):
            self.assertIn(key, {"normal", "flooded_areas"})
            return source(key, False)

        with (
            patch.object(study, "frozen", return_value=({"clips": chosen}, identity)),
            patch.object(study, "source", side_effect=demo_file),
        ):
            result = study.evaluate(submission)
        summary = result["results"]
        self.assertEqual(summary["flood_flights"], 1)
        self.assertEqual(summary["normal_minutes"], 22 / 60)
        self.assertEqual(summary["normal_false_alerts"], 0)
        flight = next(f for f in summary["flights"] if f["label"] == "flooded_areas")
        self.assertEqual(
            [
                flight[k]
                for k in (
                    "A",
                    "B",
                    "C",
                    "crop_delay_s",
                    "confirmation_delay_s",
                    "total_delay_s",
                )
            ],
            [0, 0.25, 1.25, 0.25, 1, 1.25],
        )
