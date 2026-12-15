"""Compare a captured /api/checks response with the signed archives and controlled CPU variants."""

import argparse
import platform
from pathlib import Path
import numpy as np
import onnxruntime as ort
from PIL import Image
from flight_lab.core import ASSETS, read, save, pack, model, ARCHIVES
from flight_lab.model import _rgb_input, PARITY_TOLERANCE
from flight_lab.routes import archive
from flight_lab.engine import advance_streak


def agreement(scores):
    errors = []
    labels = decisions = 0
    for cfg in ARCHIVES:
        for flight in archive(*cfg)["flights"]:
            prev = None
            count = 0
            for e in flight["events"]:
                if e["kind"] != "observation":
                    continue
                s = scores[e["frame_id"]]
                errors.append(max(abs(s[k] - v) for k, v in e["scores"].items()))
                labels += int(max(s, key=s.get) == e["winner"])
                prev, count, fire = advance_streak(prev, count, s)
                decisions += int(fire == bool(e["alert"]))
    assert len(errors) == 191
    return dict(
        n=len(errors),
        exact=errors.count(0),
        max_abs=max(errors),
        within=sum(v <= PARITY_TOLERANCE for v in errors),
        top=labels,
        alerts=decisions,
    )


def audit(live):
    out = dict(
        system=platform.system(),
        machine=platform.machine(),
        model=model().info,
        tolerance=PARITY_TOLERANCE,
    )
    if live:
        remote = read(live)["per_view"]
        assert sorted(remote) == sorted(pack().files)
        out["remote"] = agreement(remote)
    out["default"] = agreement(
        {k: model().predict(Image.open(p))["scores"] for k, p in pack().files.items()}
    )
    for mode in ["ORT_DISABLE_ALL", "ORT_ENABLE_ALL"]:
        o = ort.SessionOptions()
        o.intra_op_num_threads = 1
        o.graph_optimization_level = getattr(ort.GraphOptimizationLevel, mode)
        rt = ort.InferenceSession(
            str(ASSETS / "emergency_verified.onnx"),
            o,
            providers=["CPUExecutionProvider"],
        )
        preds = {}
        for key, file in pack().files.items():
            arr = _rgb_input(Image.open(file))[1]
            v = rt.run(None, {rt.get_inputs()[0].name: arr})[0][0]
            preds[key] = dict(zip(model().info["labels"], map(float, v)))
        out[mode] = agreement(preds)
    print({k: v for k, v in out.items() if k != "model"})
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--live", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    save(args.out, audit(args.live))
