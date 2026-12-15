"""Cross-check the shipped evidence, including the records behind the website."""

import csv
import gzip
import json
import unittest
from collections import Counter

from flight_lab.core import ROOT, read
from flight_lab.model import sha256_file
from flight_lab.research_api import DATA, preset, DOCUMENTS, doc
from tools import batch, patrol, supplement


class Release(unittest.TestCase):
    def test_bundle_and_lock(self):
        supplement.verify(DATA)
        lock = read(ROOT / "protocols" / "research-assets.json")
        for name, expected in lock["files"].items():
            self.assertEqual(sha256_file(DATA / name), expected, name)
        self.assertEqual(sha256_file(patrol.PROTOCOL), read(patrol.RECEIPT)["protocol"])

    def test_patrol_replay(self):
        marks = read(DATA / "blind-lock.json")["reviews"]
        saved = read(DATA / "patrol.json")
        flights = {}
        for k, flight in saved["flights"].items():
            samples = flight["samples"]
            for s in samples:
                if s["alert"]:
                    for name in ["status", "id", "normal"]:
                        del s["alert"][name]
            result = patrol.score_one(k, marks[k], samples)
            flights[k] = result
            self.assertEqual(flight["events"], result["events"])
            self.assertEqual(flight["alerts"], result["alerts"])
            self.assertEqual(flight["normal_seconds"], result["normal_seconds"])
        for key, ids in [
            ("new", patrol.KEYS),
            ("composite", patrol.COMPOSITE),
            ("legacy", patrol.ORDER[4:]),
        ]:
            self.assertEqual(
                patrol.summary([flights[k] for k in ids]), saved["summary"][key]
            )
        self.assertIsNone(saved["summary"]["new"]["false_per_minute"])
        self.assertEqual(saved["annotation_source"], "blinded AI visual review")

    def test_aggregation_and_visitor_presets(self):
        p, sha = batch.validate()
        summary = read(DATA / "stats.json")
        self.assertEqual(sha, summary["lock"])
        found, counts = Counter(), Counter()
        with (
            gzip.open(DATA / "trials.jsonl.gz") as records,
            (DATA / "flights.csv").open(newline="") as f,
        ):
            for (key, group, cfg, a), line, row in zip(
                batch.design(p), records, csv.DictReader(f), strict=True
            ):
                trial = json.loads(line)
                self.assertEqual(
                    [trial["key"], trial["lock"], trial["algorithm"], trial["group"]],
                    [key, sha, a, group],
                )
                self.assertEqual((row["key"], int(row["found"])), (key, trial["found"]))
                self.assertEqual(trial["config"], cfg.model_dump(mode="json"))
                draw = 20 * (cfg.layout - p["layout_base"]) + int(key.split("-")[2])
                name = {
                    "ordinary": "control",
                    "negative": "control",
                    "transfer": "transfer",
                }.get(group, "main")
                self.assertEqual(cfg, preset(trial["mode"], draw, cfg.condition, name))
                counts[group, a] += 1
                found[group, a] += trial["found"]
        self.assertEqual(sum(counts.values()), summary["total"])
        for group in ["uniform", "transfer", "hazard"]:
            for a, row in summary[group].items():
                self.assertEqual(
                    (counts[group, a], found[group, a]), (row["n"], row["found"])
                )

    def test_report_downloads(self):
        for name in DOCUMENTS:
            self.assertTrue(doc(name).path.is_file(), name)
