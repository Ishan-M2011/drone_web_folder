"""Exercise the live path with the real checkpoint, cameras and post-flight scoring."""

from unittest import TestCase
from unittest.mock import patch
from datetime import datetime
from base64 import b64decode
from io import BytesIO
from PIL import Image
from fastapi import HTTPException
from pydantic import ValidationError
from flight_lab import live, recordings
from flight_lab.core import ONNX, LABELS, model
from flight_lab.observations import Confirmation, Observer, checksum, Tracks
from flight_lab.assessment import assess, references


def view(label, box=(0, 0, 1, 1)):
    return dict(box=box, scores={k: float(k == label) for k in LABELS})


class LiveChecks(TestCase):
    def new(self, **opts):
        key = live.start(live.Settings(**opts))["session"]
        self.addCleanup(live.close, key)
        return key

    def test_two_classes_then_suppression_and_rearm(self):
        c = Confirmation()
        views = [view("fire", (0, 0, 0.5, 1)), view("flooded_areas", (0.5, 0, 1, 1))]

        def run(v, t):
            return c.update(v, t, 0.25, 7)[1]

        self.assertFalse(run(views, 0))
        fires = run(views, 1)
        self.assertEqual([e["label"] for e in fires], ["fire", "flooded_areas"])
        self.assertEqual(fires[1]["delivered_s"], 1.25)
        self.assertFalse(run(views, 2))
        self.assertFalse(run([view("normal")], 3))
        self.assertFalse(run([view("normal")], 4))
        self.assertFalse(run(views, 5))
        self.assertEqual(len(run(views, 6)), 2)

    def test_late_alert_and_no_disjoint_confirmation(self):
        c = Confirmation()
        a, b = view("fire", (0, 0, 0.4, 1)), view("fire", (0.6, 0, 1, 1))
        self.assertFalse(c.update([a], 0, 0.25, 2)[1])
        self.assertFalse(c.update([b], 1, 0.25, 2)[1])
        self.assertIsNone(c.update([b], 2, 0.25, 2)[1][0]["delivered_s"])

    def test_box_tracking(self):
        t = Tracks()
        a = dict(xyxy=[30, 40, 100, 150], confidence=0.9)
        self.assertEqual(t.assign([a])[0]["track"], 1)
        self.assertEqual(t.assign([a])[0]["track"], 1)
        t.assign([])
        self.assertEqual(t.assign([a])[0]["track"], 2)

    def test_verify_fresh_calls_even_on_replay(self):
        m = model()
        with (
            patch.object(m, "predict", wraps=m.predict) as calls,
            patch.object(live, "assess", side_effect=AssertionError("early join")),
        ):
            rows = []
            for n in range(2):
                key = self.new(source="F01")
                for i in range(2):
                    x = live.step(key, i)
                    self.assertNotIn("review", x)
                    r = x["measurement"]
                    im = Image.open(BytesIO(b64decode(x["inputs"][0].split(",")[1])))
                    self.assertEqual(im.size, (224, 224))
                    self.assertEqual(checksum(im), r["raw"][0]["input_sha256"])
                    self.assertEqual(
                        checksum(Image.open(BytesIO(live.image(key, i).body))),
                        r["source_sha256"],
                    )
                    self.assertEqual(ONNX, r["sha256"])
                    self.assertTrue(datetime.fromisoformat(r["utc"]).tzinfo)
                    self.assertGreater(r["inference_ms"], 0)
                    self.assertAlmostEqual(sum(r["scores"].values()), 1, places=5)
                    rows.append(r)
            self.assertEqual(calls.call_count, 4)
            self.assertEqual(rows[0]["scores"], rows[2]["scores"])
            self.assertNotEqual(rows[0]["utc"], rows[2]["utc"])
            self.assertNotEqual(rows[0]["scores"], rows[1]["scores"])
            self.assertNotEqual(rows[0]["source_sha256"], rows[1]["source_sha256"])

    def test_last_frame_scoring_and_isolation(self):
        key = self.new(source="F15", hz=0.5)
        for i in range(11):
            x = live.step(key, i)
            self.assertEqual(x["measurement"]["time_s"], 2 * i)
            self.assertNotIn("review", x)
        self.assertEqual(live.step(key, 11)["review"]["normal_seconds"], 22)
        with self.assertRaises(HTTPException):
            live.step(key, 4)
        live.close(key)
        with self.assertRaises(HTTPException):
            live.step(key, 11)

    def test_no_ground_truth_input(self):
        for bad in [
            dict(label="fire"),
            dict(hidden_target=(1, 0)),
            dict(calibration={"target": "x"}),
            dict(hz=60),
        ]:
            with self.assertRaises(ValidationError):
                live.Settings(**bad)
        with self.assertRaises(HTTPException):
            self.new(source="../app.py")
        im = recordings.preview("normal", 0)[0]
        baseline = Observer().inspect(im, 0)[0]
        with patch(
            "flight_lab.assessment.references",
            return_value={"normal": {"events": [view("fire")]}},
        ):
            actual = Observer().inspect(im, 0)[0]
        self.assertEqual(baseline["scores"], actual["scores"])

    def test_unreviewed_is_never_a_negative(self):
        self.assertFalse(assess(dict(id="unknown"), [])["reviewed"])
        self.assertTrue(references()["P02"]["events"])
        r = live.media("F01")
        self.assertIsNone(
            assess(
                r, [dict(frame=0, mode="center", winner="normal", alerts=[], time_s=0)]
            )["normal_false_per_minute"]
        )

    def test_mapped_pixels_follow_position(self):
        if not any(
            s["id"] == "houston-harvey" and s["available"]
            for s in live.catalog()["scenes"]
        ):
            self.skipTest("Optional orthomosaics unavailable")
        for strategy in ("bayes", "mcts", "grid"):
            key = self.new(mode="map", source="houston-harvey", strategy=strategy)
            frames = [live.step(key, i) for i in range(3)]
            for a, b in zip(frames, frames[1:]):
                self.assertEqual(
                    a["geo"]["next_observation"]["position"], b["geo"]["position"]
                )
                self.assertNotEqual(
                    a["measurement"]["source_sha256"], b["measurement"]["source_sha256"]
                )
                self.assertGreater(b["geo"]["distance_m"], a["geo"]["distance_m"])
                self.assertLessEqual(b["geo"]["ai_coverage"], b["geo"]["coverage"])

    def test_native_pts_and_uncertain_visibility(self):
        refs = references()
        if "ill-river" not in refs or "austin" not in refs:
            self.skipTest("Supplemental media not installed")
        ref = refs["ill-river"]
        record = live.media("F18")
        rows = [
            dict(
                frame=i, time_s=ref["pts"][i], mode="center", winner="normal", alerts=[]
            )
            for i in (0, 220, 221, 348, 349)
        ]
        score = assess(record, rows)
        self.assertEqual(score["annotation_source"], "blinded AI visual review")
        self.assertEqual(score["misses"], 1)
        self.assertEqual(score["normal_seconds"], 4.0)
        self.assertEqual(score["samples"], dict(tn=1, fn=2, fp=0, tp=0, uncertain=2))
        self.assertEqual(score["events"][0]["last_center_s"], 8.72)
        self.assertEqual(score["events"][0]["last_source_s"], 8.8)
        self.assertEqual(refs["austin"]["pts"][-1], 52.486)
        self.assertFalse(refs["austin"]["events"])
        with self.assertRaises(ValueError):
            assess(dict(record, sha256="changed"), rows)

    def test_offline_build_stops_before_download(self):
        from tools import build_site

        with (
            patch.dict("os.environ", {}, clear=True),
            patch.object(build_site.build, "build") as setup,
        ):
            with self.assertRaises(ValueError):
                build_site.prepare(offline=True)
            setup.assert_not_called()
