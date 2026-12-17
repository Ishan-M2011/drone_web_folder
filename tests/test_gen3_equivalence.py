"""Compare the real worker with independently instrumented, unchanged research code.

Run from the website root with the registered local research installation.
The decoder stays out of both recognition processes. No frame is written to disk.
"""

import base64
from collections import Counter
from hashlib import sha256
import io
from itertools import islice
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest import TestCase, SkipTest
from unittest.mock import patch

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "research/gen3"
LABELS = dict(
    flood="flooded_areas",
    fire="fire",
    collapse="collapsed_building",
    traffic="traffic_incident",
)
# Both the selected region system and the separate specialist combination see
# the identical full-resolution source frames. The other systems are controls.
NATIVE = {
    "P02": (
        3,
        {
            "g3": "region",
            "specialists": "specialists",
            "video": "video",
            "plain": "plain",
        },
    ),
    "P03": (
        5,
        {
            "g3": "region",
            "specialists": "specialists",
            "compact": "compact",
            "g1": "g1",
            "g2": "primary",
            "hires": "hires",
        },
    ),
}


def digest(x):
    return sha256(x.tobytes()).hexdigest()


def read_png(uri):
    with Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1]))) as image:
        return image.copy()


def _reference_frame(engine, frame, t, recipe, name):
    """Record tensors, outputs, and exact gate return values without substituting any data."""
    import numpy as np
    import onnxruntime as ort
    from runtime import Gate, CLASSES
    from scipy.special import expit
    from motion.runtime import rgb_to_canvas
    from view import pad, scaled_region
    from PIL import ImageOps

    nets = {id(v): k for k, v in engine.nets.items()}
    if engine.road:
        nets[id(engine.road.net)] = "road"
    run = ort.InferenceSession.run
    step = Gate.step
    raw = {}
    first = {}
    x = np.asarray(frame)

    def inspect(net, outputs, feeds, *args, **kwargs):
        result = run(net, outputs, feeds, *args, **kwargs)
        k = nets[id(net)]
        (tensor,) = feeds.values()
        n = tensor.shape[2]
        if k == "road":
            image = rgb_to_canvas(x)[0]
        elif k in {"g1", "hires", "primary"}:
            image = ImageOps.pad(
                frame, (n, n), Image.Resampling.BILINEAR, color=(114, 114, 114)
            )
        else:
            image = pad(x, n)
        detail = dict(
            tensor_sha256=digest(tensor),
            input_sha256=digest(image),
            shape=list(tensor.shape),
            output_sha256=[digest(v) for v in result],
            output_shapes=[list(v.shape) for v in result],
        )
        if k != "road":
            detail["logits"] = result[0][0].tolist()
        heads = {
            "shared": [0, 1, 2, 3, 6],
            "flood": [0, 3],
            "fire": [1, 6],
            "damage": [2],
        }.get(k)
        if heads:
            y, x0, h, w = scaled_region(*x.shape[:2], 384)
            fields = {}
            for i in heads:
                prob = expit(result[1][0, i, y : y + h, x0 : x0 + w])
                key = (
                    "flooded_areas",
                    "fire",
                    "collapsed_building",
                    "water",
                    None,
                    None,
                    "flame",
                )[i]
                fields[key] = dict(
                    peak=float(prob.max()),
                    sha256=digest(np.rint(prob * 255).astype("uint8")),
                )
            detail["trained_task_maps"] = fields
        raw[k] = detail
        return result

    def gate_call(g, *args):
        ret = step(g, *args)
        if ret and ret["state"] == "confirmed":
            first[LABELS[CLASSES[g.d["task"]]]] = ret["first"]
        return ret

    boxes = []
    if engine.road:
        old = engine.road.score

        def vehicles(*args):
            result = old(*args)
            boxes.extend(json.loads(result[0]["boxes"]))
            return result

        engine.road.score = vehicles
    try:
        with (
            patch.object(ort.InferenceSession, "run", inspect),
            patch.object(Gate, "step", gate_call),
        ):
            p, s, confirmed, review, net_ms, total_ms = engine.process(
                dict(
                    id="sample",
                    recording="test",
                    shot=0,
                    timestamp=t,
                    source="recording",
                ),
                x,
            )
    finally:
        if engine.road:
            engine.road.score = old
    if net_ms <= 0 or total_ms < net_ms:
        raise AssertionError("invalid study runtime")
    labels = [LABELS[k] for k in CLASSES]
    positives = [
        label
        for label, prob, cut in zip(labels, p, recipe["cutoffs"][name], strict=True)
        if prob >= cut
    ]
    active = {}
    for i, tag in enumerate(CLASSES):
        rule = recipe["policy"][name][tag]
        threshold = rule["threshold"]
        if rule.get("kind") == "adaptive" and s[i] >= 0.35:
            threshold -= 0.045
        active[LABELS[tag]] = dict(
            threshold=threshold, active=bool(engine.alerts[i].active)
        )
    return dict(
        raw=raw,
        scores=dict(zip(labels, map(float, p))),
        support=dict(zip(labels, map(float, s))),
        positive=positives,
        status=active,
        confirms=[LABELS[k] for k in confirmed],
        first=first,
        review_flags=[LABELS[k] for k in review],
        vehicles=[
            dict(
                xyxy=[
                    left * frame.width,
                    top * frame.height,
                    right * frame.width,
                    bottom * frame.height,
                ],
                confidence=c,
                track=track,
            )
            for left, top, right, bottom, c, track in boxes
        ],
    )


def _reference_process():
    # This subprocess imports the locked research Engine directly. It never
    # imports the site's generation_worker, adapter classes, or PyAV.
    from runtime import Engine

    if "av" in sys.modules:
        raise RuntimeError("decoder unexpectedly loaded into the OpenCV process")
    decision = json.loads((ROOT / "exports/gen3/decision.json").read_bytes())
    recipe = decision["recipe"]
    source = sys.stdin.buffer
    for key, (n, mapping) in NATIVE.items():
        headers = json.loads(source.readline())
        if len(headers) != n:
            raise ValueError("wrong number of input images")
        frames = [
            (Image.frombytes("RGB", (w, h), source.read(w * h * 3)), t)
            for w, h, t in headers
        ]
        for system, name in mapping.items():
            engine = Engine(name, recipe)
            for im, t in frames:
                expected = _reference_frame(engine, im, t, recipe, name)
                print(
                    json.dumps(
                        dict(
                            system=system,
                            record=key,
                            t=t,
                            sha=digest(im),
                            expected=expected,
                        ),
                        allow_nan=False,
                    )
                )
            del engine


class Gen3Equivalence(TestCase):
    @classmethod
    def setUpClass(cls):
        from flight_lab.generations import EXTRAS, registry, check_files, LOCK

        if not (ROOT / "exports/gen3/decision.json").is_file():
            raise SkipTest("Private Generation 3 study is unavailable")
        check_files(LOCK["files"])
        registered = {x["id"] for x in registry() if x["available"]}
        if (
            not set()
            .union(*(set(mapping) for _, mapping in NATIVE.values()))
            .issubset(registered)
        ):
            raise SkipTest("Local study packages or graphs missing")
        from flight_lab.recordings import catalog

        cls.records = {r["id"]: r for r in catalog() if r["available"]}
        if not set(NATIVE).union({"ill-river"}).issubset(cls.records):
            raise SkipTest("Study recordings unavailable")
        cls.extra = EXTRAS

    def _run(self, mode, *args, data=b""):
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                str(Path(__file__).resolve()),
                mode,
                str(self.extra),
                *map(str, args),
            ],
            cwd=ROOT,
            input=data,
            capture_output=True,
            timeout=180,
            env={
                **os.environ,
                "OMP_NUM_THREADS": "1",
                "OPENBLAS_NUM_THREADS": "1",
                "MKL_NUM_THREADS": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
            },
        )
        self.assertEqual(
            result.returncode, 0, result.stderr.decode(errors="replace")[-1700:]
        )
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_untouched_engine(self):
        from flight_lab.generations import Pipeline
        from flight_lab.recordings import Flight

        frames = {}
        buf = io.BytesIO()
        for key, (n, _) in NATIVE.items():
            with Flight(key, 1) as video:
                samples = list(islice(video, n))
            self.assertEqual(len(samples), n)
            buf.write(
                json.dumps([[*im.size, t] for im, t, _ in samples]).encode() + b"\n"
            )
            for im, t, _ in samples:
                buf.write(im.tobytes())
                frames[key, t] = im
        oracle = self._run("--reference", data=buf.getvalue())
        self.assertEqual(
            len(oracle), sum(n * len(systems) for n, systems in NATIVE.values())
        )
        counts = Counter()
        runs = {}
        tracks = {}
        try:
            for case in oracle:
                key, t, system = case["record"], case["t"], case["system"]
                if (key, system) not in runs:
                    runs[key, system] = Pipeline(system)
                im = frames[key, t]
                data = runs[key, system].inspect(
                    im, t, limit=self.records[key]["duration_s"]
                )
                m = data["measurement"]
                ref = case["expected"]
                self.assertEqual((m["time_s"], m["source_sha256"]), (t, case["sha"]))
                self.assertGreater(m["inference_ms"], 0)
                self.assertGreaterEqual(m["processing_ms"], m["inference_ms"])
                for field in (
                    "scores",
                    "positive",
                    "support",
                    "review_flags",
                    "vehicles",
                ):
                    self.assertEqual(m[field], ref[field], (key, t, system, field))
                for label, expected in ref["status"].items():
                    for field, val in expected.items():
                        self.assertEqual(m["status"][label][field], val)
                self.assertEqual([a["label"] for a in m["alerts"]], ref["confirms"])
                for a in m["alerts"]:
                    self.assertEqual(a["confirmed_s"], t)
                    self.assertEqual(a["delivered_s"], t + 0.25)
                    if a["label"] in ref["first"]:
                        self.assertEqual(a["first_s"], ref["first"][a["label"]])
                counts["confirmations"] += len(ref["confirms"])
                counts["review flags"] += len(ref["review_flags"])
                now = {v["track"] for v in ref["vehicles"]}
                counts["linked IDs"] += len(tracks.get((system, key), set()) & now)
                tracks[system, key] = now
                counts["vehicle boxes"] += len(ref["vehicles"])
                self.assertEqual(set(ref["raw"]), {r["name"] for r in m["raw"]})
                actual_layers = set()
                for entry, uri in zip(m["raw"], data["inputs"], strict=True):
                    detail = ref["raw"][entry["name"]]
                    for field, value in detail.items():
                        self.assertEqual(
                            entry[field], value, (key, t, system, entry["name"], field)
                        )
                    self.assertEqual(digest(read_png(uri)), detail["input_sha256"])
                    counts["network calls"] += 1
                    for label, info in detail.get("trained_task_maps", {}).items():
                        self.assertEqual(
                            digest(read_png(data["overlays"][label])), info["sha256"]
                        )
                        actual_layers.add(label)
                        counts["maps"] += 1
                self.assertEqual(set(data["overlays"]), actual_layers)
        finally:
            for run in runs.values():
                run.close()
        for field in (
            "network calls",
            "maps",
            "vehicle boxes",
            "linked IDs",
            "confirmations",
            "review flags",
        ):
            self.assertGreater(counts[field], 0, field)
        print("CPU study parity", len(oracle), "observations", dict(counts), flush=True)

    def test_private_replay(self):
        from flight_lab.generations import Pipeline
        from flight_lab.recordings import path_for, Flight

        key = "ill-river"
        lines = self._run("--private", path_for(key), "--cuts", 9)
        self.assertEqual(len(lines), 18)
        live = Pipeline("g3", private=True)
        try:
            with Flight(key, 1) as frames:
                for ref, (im, t, i) in zip(lines, frames, strict=True):
                    shot = int(t >= 9)
                    m = live.inspect(
                        im,
                        t,
                        limit=self.records[key]["duration_s"],
                        shot=shot,
                        visuals=False,
                    )["measurement"]
                    self.assertEqual(ref["system"], "region")
                    self.assertEqual((ref["time_s"], ref["shot"]), (t, shot))
                    self.assertEqual(
                        m["scores"], {LABELS[k]: v for k, v in ref["scores"].items()}
                    )
                    self.assertEqual(
                        m["review_flags"], [LABELS[k] for k in ref["review"]]
                    )
                    for field, did in (("simulated", True), ("expired", False)):
                        self.assertEqual(
                            [
                                a["label"]
                                for a in m["alerts"]
                                if (a["delivered_s"] is not None) == did
                            ],
                            [LABELS[k] for k in ref[field]],
                        )
        finally:
            live.close()
        print(
            "Private JPEG parity",
            len(lines),
            "presentation times, one supplied boundary",
            flush=True,
        )


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("--reference", "--private"):
        sys.path.insert(0, str(STUDY))
        sys.path.append(sys.argv[2])
        if sys.argv[1] == "--reference":
            _reference_process()
        else:
            import runpy

            original = STUDY / "private_replay.py"
            sys.argv = [str(original), *sys.argv[3:]]
            runpy.run_path(str(original), run_name="__main__")
    else:
        import unittest

        sys.path.insert(0, str(ROOT))
        unittest.main()
