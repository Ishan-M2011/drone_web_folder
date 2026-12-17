"""Controlled reruns must keep the same camera samples and reject leaked references."""

from contextlib import closing
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from PIL import Image
from pydantic import ValidationError

from flight_lab import experiments as jobs
from flight_lab import generations, imports, live
from flight_lab.core import ROOT
from tools import import_library


class Comparison(unittest.TestCase):
    def setUp(self):
        parent = ROOT / "exports/integration"
        parent.mkdir(exist_ok=True, parents=True)
        temp = TemporaryDirectory(dir=parent)
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        self.enterContext(patch.object(jobs, "DIRECTORY", folder / "trials"))
        self.enterContext(patch.object(imports, "LIBRARY", folder / "files"))

    def wait(self, job):
        until = time.monotonic() + 60
        while time.monotonic() < until:
            status = jobs.status(job)
            if status["state"] not in jobs._IN_PROGRESS:
                return status
            time.sleep(0.03)
        self.fail("Active experiment exceeded one minute")

    def choose(self, source="F16", models=("g3", "aider"), mode="video"):
        available = {m["id"] for m in generations.registry() if m["available"]}
        if not available.issuperset(models):
            self.skipTest("Private CPU study graphs unavailable")
        if mode == "map" and not any(
            s["id"] == source and s["available"] for s in jobs.aerial_assets.scenes()
        ):
            self.skipTest("Optional aerial scene unavailable")
        return jobs.Plan(
            source=source, mode=mode, models=list(models), calibration={"budget_s": 20}
        )

    def test_blind_video_export_and_replay(self):
        plan = self.choose(models=("g3", "g2", "g1", "aider"))
        with patch.object(
            live, "summary", side_effect=AssertionError("Review loaded before reveal")
        ):
            job = jobs.start(plan)["id"]
            state = self.wait(job)
            self.assertEqual(state["state"], "complete", state)
            self.assertEqual((state["samples"], state["progress"]), (27, 1.0))
            self.assertEqual(jobs.history()[0], state)
            blind = jobs.result(job)
            self.assertFalse(blind["revealed"])
            self.assertNotIn("title", blind["record"])
            self.assertNotIn("id", blind["record"])
            self.assertNotIn("events", blind["record"])
            for model in blind["models"].values():
                self.assertIsNone(model["summary"])
                self.assertNotIn("benchmark", model["info"])
            for i in (0, 11, 26):
                sample = [m["rows"][i] for m in blind["models"].values()]
                self.assertEqual(len({r["source_sha256"] for r in sample}), 1)
                self.assertEqual(len({r["frame"] for r in sample}), 1)
                self.assertEqual({r["time_s"] for r in sample}, {float(i)})
                img = jobs.frame(job, i)
                self.assertEqual(
                    img.headers["X-Source-SHA256"], sample[0]["source_sha256"]
                )
                self.assertEqual(
                    list(Image.open(io.BytesIO(img.body)).size), sample[0]["size"]
                )
            self.assertNotEqual(
                blind["models"]["aider"]["rows"][0]["scores"],
                blind["models"]["g3"]["rows"][0]["scores"],
            )
        png = jobs.frame(job, 2, lossless=True)
        pixels = Image.open(io.BytesIO(png.body))
        self.assertEqual(jobs.checksum(pixels), png.headers["X-Source-SHA256"])
        reviewed = jobs.result(job, reveal=True)
        self.assertTrue(reviewed["revealed"])
        self.assertEqual(
            reviewed["models"]["aider"]["summary"]["events"][0]["delivery_s"], 1.25
        )
        csv_data = jobs.result(job, reveal=True, fmt="csv").body.decode()
        rows = list(csv.DictReader(io.StringIO(csv_data)))
        self.assertEqual(sum(r["section"] == "observation" for r in rows), 108)
        self.assertTrue(
            {"summary", "observation", "category", "alert", "event"}.issubset(
                {r["section"] for r in rows}
            )
        )
        with self.assertRaises(HTTPException):
            jobs.frame(job, 27)
        with self.assertRaises(HTTPException):
            jobs.resume(job)

    def test_matched_geographic_frames(self):
        plan = self.choose("houston-harvey", mode="map")
        job = jobs.start(plan)["id"]
        state = self.wait(job)
        self.assertEqual(state["state"], "complete", state)
        rows = [m["rows"] for m in jobs.result(job, True)["models"].values()]
        self.assertGreaterEqual(len(rows[0]), 2)
        for i, (a, b) in enumerate(zip(*rows, strict=True)):
            self.assertEqual(a["geo"]["position"], b["geo"]["position"])
            self.assertEqual(a["geo"]["strategy"], "grid")
            self.assertEqual(a["source_sha256"], b["source_sha256"])
            self.assertEqual(a["geo"]["distance_m"], b["geo"]["distance_m"])
            self.assertNotIn("heatmap", a["geo"])
            self.assertEqual(
                jobs.frame(job, i).headers["X-Source-SHA256"], a["source_sha256"]
            )
        self.assertNotEqual(rows[0][0]["source_sha256"], rows[0][1]["source_sha256"])

    def test_pause_resume_rebuilds_state_and_preserves_receipts(self):
        plan = self.choose("houston-harvey", mode="map")
        step = jobs._step
        ready, release = Event(), Event()

        def barrier(sessions):
            rows = step(sessions)
            ready.set()
            if not release.wait(10):
                raise TimeoutError
            return rows

        with patch.object(jobs, "_step", barrier):
            job = jobs.start(plan)["id"]
            try:
                self.assertTrue(ready.wait(30))
                with self.assertRaises(HTTPException) as busy:
                    jobs.start(plan)
                self.assertEqual(busy.exception.status_code, 409)
                jobs.pause(job)
            finally:
                release.set()
            self.assertEqual(self.wait(job)["state"], "paused")
        partial = jobs.result(job, True)
        self.assertFalse(partial["revealed"])
        self.assertEqual(partial["status"]["samples"], 1)
        self.assertEqual(jobs.resume(job)["attempt"], 2)
        self.assertEqual(self.wait(job)["state"], "complete")
        self.assertEqual(jobs.result(job, attempt=1), partial)
        prior = partial["models"]["g3"]["rows"][0]
        current = jobs.result(job)["models"]["g3"]["rows"][0]
        self.assertEqual(prior["scores"], current["scores"])
        self.assertNotEqual(prior["utc"], current["utc"])
        # Simulate losing worker ownership after an atomic write.
        with closing(jobs._db()) as db, db:
            run = jobs._run(db, job)
            jobs._persist(db, json.loads(run["status"]), state="running")
        self.assertEqual(jobs.status(job)["state"], "interrupted")
        self.assertEqual(jobs.resume(job)["attempt"], 3)
        self.assertEqual(self.wait(job)["state"], "complete")
        self.assertEqual(jobs.result(job, attempt=2)["status"]["state"], "interrupted")

    def test_unanswered_rows_survive_failure(self):
        plan = self.choose("houston-harvey", mode="map")
        original = generations.Pipeline.inspect

        def fail_second_recognizer(pipeline, *args, **kwargs):
            if pipeline.key == "g3" and pipeline.index == 1:
                raise RuntimeError("private details")
            return original(pipeline, *args, **kwargs)

        with patch.object(generations.Pipeline, "inspect", fail_second_recognizer):
            job = jobs.start(plan)["id"]
            self.assertEqual(self.wait(job)["state"], "failed")
        record = jobs.result(job, True)
        self.assertFalse(record["revealed"])
        self.assertNotIn("private details", json.dumps(record))
        self.assertEqual(len(record["models"]["aider"]["rows"]), 2)
        self.assertIsNone(record["models"]["aider"]["rows"][-1]["scores"])
        self.assertIsNone(record["models"]["g3"]["rows"][-1]["scores"])
        self.assertTrue(jobs.frame(job, 1).body.startswith(b"\xff\xd8"))
        self.assertIn(
            "Inference interrupted", jobs.result(job, True, "csv").body.decode()
        )
        jobs.resume(job)
        self.assertEqual(self.wait(job)["state"], "complete")

    def test_imported_review_only_available_after_join(self):
        if not (ROOT / "assets/recordings/ill-river.webm").exists():
            self.skipTest("Optional recording absent")
        river = next(import_library.install(ROOT / "protocols/import-example.json"))
        plan = self.choose(river["id"])
        with patch.object(
            imports, "reference", side_effect=AssertionError("Early review lookup")
        ):
            job = jobs.start(plan)["id"]
            state = self.wait(job)
            self.assertEqual(state["state"], "complete", state)
            self.assertEqual(state["samples"], 18)
            self.assertFalse(jobs.result(job)["revealed"])
        result = jobs.result(job, True)
        self.assertEqual(result["models"]["aider"]["summary"]["split"], "locked-test")
        self.assertEqual(
            result["models"]["aider"]["summary"]["events"][0]["status"], "miss"
        )
        self.assertTrue(jobs.frame(job, 10).body.startswith(b"\xff\xd8"))

    def test_rejects_ineligible_plans_and_refuses_to_evict_evidence(self):
        with self.assertRaises(ValidationError):
            jobs.Plan(source="F01", models=["aider"], category="flooded_areas")
        with self.assertRaises(HTTPException):
            jobs.start(jobs.Plan(source="F01", models=["aider", "aider"]))
        with self.assertRaises(HTTPException):
            jobs.start(jobs.Plan(source="F01", models=["aider", "unknown"]))
        with self.assertRaises(HTTPException):
            jobs.status("../../")
        plan = self.choose()
        with (
            patch.object(jobs, "MAX_BYTES", 1),
            self.assertRaises(HTTPException) as full,
        ):
            jobs.start(plan)
        self.assertEqual(full.exception.status_code, 507)
        self.assertEqual(jobs.history(), [])
