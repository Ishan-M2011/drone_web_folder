"""AIDER + LADI parity checks against stored checksums and sealed research outputs."""

import base64
import csv
import io
import gzip
import json
import os
from pathlib import Path
from statistics import median, mean
from unittest import TestCase, skipUnless
from unittest.mock import patch

from PIL import Image

from flight_lab import previous as hybrid
from flight_lab.core import ROOT, LABELS
from flight_lab.generations import Pipeline, registry
from flight_lab.observations import checksum
from flight_lab.recordings import Flight, catalog

G2 = ROOT / "exports/gen2/historical"
V1 = ROOT / "exports/mnv3/delivery/website"


def _reference(path):
    with path.open() as src:
        yield from csv.DictReader(src)


class FrozenRules(TestCase):
    def step(self, a, t, top="fire", p=0.75, flood=0.0, limit=200, shot=0):
        scores = {k: p if k == top else 0.0 for k in LABELS}
        scores[hybrid.FLOOD] = flood
        return a._step(top, scores, t, 0.25, limit, shot)

    def test_cutoffs_and_parallel_confirmation(self):
        a = hybrid.Adapter()
        self.assertFalse(self.step(a, 0, p=0.74, flood=0.9699)[1])
        self.assertFalse(self.step(a, 1, flood=0.97)[2])
        winner, status, fires = self.step(a, 2, p=0.55, flood=0.97)
        self.assertEqual(winner, hybrid.FLOOD)
        self.assertEqual(status["fire"]["threshold"], 0.55)
        self.assertEqual([r["label"] for r in fires], [hybrid.FLOOD, "fire"])
        self.assertTrue(all(r["delivered_s"] == 2.25 for r in fires))
        self.assertEqual(self.step(a, 3, top=hybrid.FLOOD, flood=0.9)[0], "normal")

    def test_cooldown_does_not_queue_a_later_alert(self):
        a = hybrid.Adapter()
        hits = []
        for t in range(40):
            _, _, fires = self.step(a, t, p=0.0 if t in (2, 3, 34, 35) else 0.9)
            hits.extend(r["confirmed_s"] for r in fires)
        self.assertEqual(hits, [1, 37])
        b = hybrid.Adapter(route=True)
        hits = []
        for t in range(7):
            hits.extend(
                r["confirmed_s"]
                for r in self.step(b, t, p=0.0 if t in (2, 3) else 0.9)[2]
            )
        self.assertEqual(hits, [1, 5])

    def test_cut_gap_and_end(self):
        a = hybrid.Adapter()
        self.step(a, 0)
        self.assertFalse(self.step(a, 1, shot=1)[2])
        self.assertFalse(self.step(a, 3, shot=1)[2])
        self.assertIsNone(self.step(a, 4, shot=1, limit=4.24)[2][0]["delivered_s"])
        b = hybrid.Adapter(route=True)
        self.step(b, 0)
        self.assertEqual(self.step(b, 7)[2][0]["delivered_s"], 7.25)

    def test_invalid_model_stops_before_parsing(self):
        with patch.object(hybrid, "sha256_file", return_value="altered"):
            with self.assertRaisesRegex(ValueError, "integrity"):
                hybrid._BiT(Path("ignored"))

    def test_native_frame_crop(self):
        for size in [(1024, 577), (577, 1024), (300, 300)]:
            im = Image.new("RGB", size)
            rgb, box = hybrid._crop(im)
            self.assertEqual(rgb.size, (448, 448))
            self.assertEqual(hybrid._low(im).size, size)
            self.assertTrue(all(0 <= x <= 1 for x in box))


@skipUnless(
    any(s["id"] == "ladi" and s["available"] for s in registry())
    and (G2 / "baseline-raw.csv").is_file(),
    "Private LADI weights or archived measurements unavailable",
)
class ReferenceComparison(TestCase):
    def test_live_cpu(self):
        adapter = Pipeline("ladi")
        self.addCleanup(adapter.close)
        expected = [
            r for r in _reference(G2 / "baseline-raw.csv") if r["record"] == "P03"
        ]
        with Flight("P03", 1) as video:
            for idx in range(2):
                im, t, _ = next(video)
                data = adapter.inspect(im, t, limit=30)
                row = data["measurement"]
                self.assertFalse(data["overlays"])
                self.assertIsNone(data["aux"])
                self.assertEqual(row["model_id"], "ladi")
                inputs = []
                for uri in data["inputs"]:
                    with Image.open(
                        io.BytesIO(base64.b64decode(uri.split(",", 1)[1]))
                    ) as source:
                        inputs.append(source.copy())
                self.assertEqual(row["source_sha256"], expected[idx]["sha256"])
                self.assertEqual([i.size for i in inputs], [(224, 224), (448, 448)])
                self.assertEqual(
                    [r["input_sha256"] for r in row["raw"]],
                    [checksum(i) for i in inputs],
                )
                self.assertAlmostEqual(
                    row["scores"][hybrid.FLOOD],
                    float(expected[idx]["flooding_any"]),
                    delta=1e-4,
                )
                self.assertEqual(len(row["raw"][1]["scores"]), 12)
                self.assertEqual(row["positive"], [hybrid.FLOOD])
                self.assertGreater(row["inference_ms"], 0.0)
            self.assertEqual(row["alerts"][0]["delivered_s"], 1.25)

    @skipUnless(hybrid.available(), "CPU PyTorch required on interpreter path")
    @skipUnless(
        os.getenv("AIDER_LADI_PARITY") == "1",
        "Set AIDER_LADI_PARITY=1 for 1102-frame replay",
    )
    def test_all_recordings(self):
        raw = {
            (r["record"], int(r["index"])): r
            for r in _reference(G2 / "baseline-raw.csv")
            if r["source"] == "recording"
        }
        ref = {
            (r["recording"], int(r["frame"])): r
            for r in _reference(V1 / "recording_frames.csv")
            if r["model"] == "aider_ladi"
        }
        alerts = [
            r
            for r in _reference(V1 / "recording_alerts.csv")
            if r["model"] == "aider_ladi"
        ]
        self.assertEqual(len(ref), 1102)
        self.assertEqual(ref.keys(), raw.keys())
        total = 0
        elapsed = []
        worst = [0.0, 0.0]
        for record in catalog():
            key = record["id"]
            expected = [r for r in alerts if r["recording"] == key]
            actual = []
            adapter = hybrid.Adapter()
            with Flight(key, 1) as frames:
                for im, t, i in frames:
                    row, _, _ = adapter.inspect(im, t, limit=record["duration_s"])
                    orig = raw.pop((key, i))
                    known = ref.pop((key, i))
                    self.assertEqual(row["source_sha256"], orig["sha256"])
                    self.assertEqual(known["sha256"], orig["sha256"])
                    self.assertEqual(t, float(known["time_s"]))
                    worst[0] = max(
                        worst[0],
                        max(
                            abs(float(orig["low_" + k]) - row["raw"][0]["scores"][k])
                            for k in LABELS
                        ),
                    )
                    worst[1] = max(
                        worst[1],
                        abs(float(orig["flooding_any"]) - row["scores"][hybrid.FLOOD]),
                    )
                    self.assertEqual(row["winner"], known["winner"])
                    for label, task in zip(
                        hybrid.TARGETS,
                        ["flood", "fire", "collapse", "traffic"],
                        strict=True,
                    ):
                        self.assertEqual(
                            label in row["positive"], bool(int(known["pred_" + task]))
                        )
                    elapsed.append(row["processing_ms"])
                    actual.extend(row["alerts"])
            self.assertEqual(len(expected), len(actual))
            for old, new in zip(expected, actual, strict=True):
                self.assertEqual(new["label"], old["label"])
                self.assertEqual(new["id"], int(old["id"]))
                for field in ("first_s", "confirmed_s", "delivered_s"):
                    self.assertEqual(
                        new[field], float(old[field]) if old[field] else None
                    )
                self.assertAlmostEqual(
                    new["confidence"], float(old["confidence"]), delta=1e-4
                )
            total += len(actual)
            print(
                "Checked",
                key,
                "cumulative samples",
                len(elapsed),
                "max errors",
                worst,
                flush=True,
            )
        self.assertFalse(raw or ref)
        self.assertEqual(total, len(alerts))
        self.assertLessEqual(max(worst), 1e-4)
        print(
            "Alerts",
            total,
            "median processing ms",
            median(elapsed),
            "mean ms",
            mean(elapsed),
            flush=True,
        )


@skipUnless(
    (G2 / "baseline-raw.csv").is_file() and (V1 / "route_alerts.csv").is_file(),
    "Optional archived map controls unavailable",
)
class HistoricalRoutes(TestCase):
    @skipUnless(hybrid.available(), "CPU PyTorch required on interpreter path")
    @skipUnless(
        os.getenv("AIDER_LADI_MAP_PARITY") == "1",
        "Set AIDER_LADI_MAP_PARITY=1 for actual model calls on 1,031 registered poses",
    )
    def test_cpu_map_pixels(self):
        from tools.route_review import PILOT, Camera, pixels, pilot

        sites = {s["id"]: s for s in pilot.scenes()}
        state = {}
        worst = [0.0, 0.0]
        elapsed = []

        def check(adapter, r, idx, reference):
            key = r["route"]
            if state.get("key") != key:
                with gzip.open(PILOT / (key + ".json.gz"), "rt") as f:
                    rows = json.load(f)
                geo = rows[0]["geo"]
                state.update(
                    key=key,
                    rows=rows,
                    camera=Camera(sites[r["scene"]], geo["calibration"], geo["seed"]),
                    mosaic=pilot.map_image(r["scene"]),
                )
            row = state["rows"][idx]
            im = pixels(state["camera"], state["mosaic"], row)["camera"]
            t = row["measurement"]["time_s"]
            self.assertEqual(t, float(r["time_s"]))
            measurement = adapter.inspect(im, t, limit=90.0)[0]
            self.assertEqual(measurement["source_sha256"], reference["sha256"])
            elapsed.append(measurement["processing_ms"])
            worst[0] = max(
                worst[0],
                max(
                    abs(
                        float(reference["low_" + k])
                        - measurement["raw"][0]["scores"][k]
                    )
                    for k in LABELS
                ),
            )
            worst[1] = max(
                worst[1],
                abs(
                    float(reference["flooding_any"])
                    - measurement["scores"][hybrid.FLOOD]
                ),
            )
            if len(elapsed) % 150 == 0:
                print("Rebuilt poses", len(elapsed), "max error", worst, flush=True)
            return measurement["winner"], measurement["alerts"]

        self._replay(check)
        self.assertEqual(len(elapsed), 1031)
        self.assertLessEqual(max(worst), 1e-4)
        print(
            "Pose review",
            "max error",
            worst,
            "median ms",
            median(elapsed),
            "mean ms",
            mean(elapsed),
            flush=True,
        )

    def test_thresholds_and_timing_on_archived_map_scores(self):
        """Regression of temporal logic only, replaying the two frozen model outputs."""
        self._replay(None)

    def _replay(self, check):
        views = {
            (r["record"], int(r["index"])): r
            for r in _reference(G2 / "baseline-raw.csv")
            if r["source"] == "route"
        }
        reference = {
            (r["route"], int(r["id"])): r
            for r in _reference(V1 / "route_alerts.csv")
            if r["model"] == "aider_ladi" and r["endpoint"] == "camera"
        }
        self.assertEqual(len(views), 1031)
        self.assertEqual(len(reference), 31)
        adapters = {}
        for r in _reference(V1 / "route_frames.csv"):
            if r["model"] != "aider_ladi":
                continue
            route = r["route"]
            if route not in adapters:
                adapters[route] = hybrid.Adapter(route=True)
            idx = int(r["id"].rsplit("-", 1)[-1])
            raw = views.pop((route, idx))
            self.assertEqual(raw["sha256"], r["sha256"])
            if check is not None:
                winner, alerts = check(adapters[route], r, idx, raw)
            else:
                low = {k: float(raw["low_" + k]) for k in LABELS}
                scores = dict(low, flooded_areas=float(raw["flooding_any"]))
                winner, _, alerts = adapters[route]._step(
                    max(low, key=low.get), scores, float(r["time_s"]), 0.25, 90.0, 0
                )
            for task, k in zip(
                ("flood", "fire", "collapse", "traffic"), hybrid.TARGETS, strict=True
            ):
                self.assertEqual(int(r["pred_" + task]), int(winner == k))
            for alert in alerts:
                expected = reference.pop((route, alert["id"]))
                self.assertEqual(alert["label"], expected["label"])
                for field in ("first_s", "confirmed_s", "delivered_s", "confidence"):
                    self.assertAlmostEqual(
                        alert[field],
                        float(expected[field]),
                        delta=1e-4 if field == "confidence" else 0.0,
                    )
        self.assertEqual(len(adapters), 90)
        self.assertFalse(views or reference)
