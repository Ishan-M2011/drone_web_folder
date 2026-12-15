"""Post-lock audit of the preserved result against every PTS, decoded RGB and CPU score."""

from datetime import datetime
from fractions import Fraction
from hashlib import sha256
import json
import av
import numpy as np
from PIL import Image
import onnxruntime as ort
from flight_lab.core import ASSETS, BUILD, ROOT, ONNX, LABELS, digest, read
from flight_lab.model import sha256_file


def audit():
    lock = read(ROOT / "protocols" / "study-result.json")
    result = BUILD / "study-results.json"
    assert sha256_file(result) == lock["sha256"]
    data = read(result)
    review = data["review"]
    payload = (
        json.dumps(review, sort_keys=True, ensure_ascii=False, indent=2) + "\n"
    ).encode()
    assert digest(payload) == data["review_sha256"] == lock["review_sha256"]
    frozen = ROOT / "protocols" / "study.json"
    assert read(frozen) == data["protocol"]
    assert sha256_file(frozen) == review["protocol_sha256"]
    assert (
        sha256_file(ROOT / "protocols" / "review-amendment.md")
        == review["seal"]["amendment_sha256"]
    )
    assert (
        review["reviewed_blind"]
        and review["annotation_source"]
        == data["annotation_source"]
        == "blinded AI visual review"
    )
    assert data["locked_utc"] == review["seal"]["locked_utc"]
    assert datetime.fromisoformat(data["locked_utc"]) < datetime.fromisoformat(
        data["scoring_started_utc"]
    )
    path = ASSETS / "emergency_verified.onnx"
    assert sha256_file(path) == ONNX
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.inter_op_num_threads = 1
    net = ort.InferenceSession(
        path.read_bytes(), sess_options=opts, providers=["CPUExecutionProvider"]
    )
    s = data["results"]
    assert len(data["traces"]) == s["evaluated_flights"] == 2
    frames, scores, exact, errors, false, exposure, misses, alerts, correct = (
        0,
        0,
        0,
        [],
        0,
        0,
        0,
        0,
        0,
    )
    for clip, trace, row in zip(
        data["protocol"]["clips"], data["traces"], s["flights"], strict=True
    ):
        key = clip["id"]
        movie = ASSETS / "study" / (key + ".mp4")
        assert sha256_file(movie) == clip["sha256"] and clip == trace["clip"]
        assert trace["model"]["sha256"] == ONNX
        assert trace["model"]["labels"] == LABELS
        assert len(trace["samples"]) == 60 and clip["duration_s"] == 60
        marks = review["annotations"][key]
        evidence = review["seal"]["evidence"][key]
        a, b = [marks[v][0][0] / 24 if marks[v] else None for v in ("original", "crop")]
        flood = clip["label"] == "flooded_areas"
        c, streak, previous, events = None, 0, None, []
        rgb_hash, crop_hash = sha256(), sha256()
        with av.open(str(movie)) as src:
            for i, frame in enumerate(src.decode(video=0)):
                assert frame.pts * frame.time_base == Fraction(i, 24)
                rgb = frame.to_image().convert("RGB")
                crop = rgb.resize((398, 224), Image.Resampling.BILINEAR).crop(
                    (87, 0, 311, 224)
                )
                rgb_hash.update(rgb.tobytes())
                crop_hash.update(crop.tobytes())
                frames += 1
                if i % 24:
                    continue
                sample = trace["samples"][i // 24]
                assert sample["frame"] == i and sample["pts"] * Fraction(
                    sample["time_base"]
                ) == Fraction(i, 24)
                assert (
                    sample["capture_s"] == i / 24
                    and sample["available_s"] == i / 24 + 0.25
                    and sample["delivered"]
                )
                assert digest(crop.tobytes()) == sample["crop_rgb_sha256"]
                tensor = np.ascontiguousarray(
                    np.asarray(crop, dtype=np.float32).transpose(2, 0, 1)[None]
                    / np.float32(255)
                )
                pred = net.run(None, {net.get_inputs()[0].name: tensor})[0][0]
                error = max(
                    abs(float(v) - sample["scores"][label])
                    for label, v in zip(LABELS, pred, strict=True)
                )
                errors.append(error)
                assert error <= 1e-4
                exact += int(error == 0)
                scores += 1
                top = LABELS[int(pred.argmax())]
                assert top == sample["winner"]
                active = top if top != "normal" and max(pred) >= 0.75 else None
                streak = (
                    0 if active is None else 1 + (streak if active == previous else 0)
                )
                previous = active
                alert = sample["alert"]
                assert streak == sample["streak"] and (streak == 2) == bool(alert)
                for view in ["original", "crop"]:
                    visible = any(lo <= i <= hi for lo, hi in marks[view])
                    unsure = any(
                        lo <= i <= hi for lo, hi in evidence[view]["uncertain"]
                    )
                    assert sample[view + "_visibility"] == (
                        "visible" if visible else "uncertain" if unsure else "absent"
                    )
                if not alert:
                    continue
                events.append(alert)
                assert alert["label"] == top and alert["delivered_s"] == i / 24 + 0.25
                ok = (
                    flood
                    and top == "flooded_areas"
                    and any(lo <= i <= hi for lo, hi in marks["original"])
                )
                assert alert["correct"] == ok and alert["wrong_class"] == (
                    flood and top != "flooded_areas"
                )
                assert alert["early"] == (flood and a is not None and i / 24 < a)
                if ok:
                    correct += 1
                    if c is None:
                        c = alert["delivered_s"]
        assert i + 1 == clip["frames"] == 1440
        assert events == trace["alerts"]
        for mode, code in (("original", rgb_hash), ("crop", crop_hash)):
            assert evidence[mode]["decoded_rgb_sha256"] == code.hexdigest()
            assert evidence[mode]["frames_reviewed"] == 1440
        alerts += len(events)
        misses += int(flood and c is None)
        if not flood:
            false += len(events)
            exposure += clip["duration_s"] / 60
        assert (a, b, c) == (row["A"], row["B"], row["C"])
        for x, y, k in [
            (b, a, "crop_delay_s"),
            (c, b, "confirmation_delay_s"),
            (c, a, "total_delay_s"),
        ]:
            assert row[k] == (None if x is None or y is None else round(x - y, 9))
        assert row["miss"] == (flood and c is None)
    assert scores == 120 and frames == 2880
    assert s["normal_false_alerts"] == false and s["normal_minutes"] == exposure == 1
    assert s["normal_false_alerts_per_minute"] == false / exposure
    assert (
        s["misses"] == misses
        and s["confirmed_alerts"] == alerts
        and s["correct_alerts"] == correct
    )
    assert s["flood_flights"] == s["correctly_alerted_flights"] + misses == 1
    print(
        json.dumps(
            dict(
                frames=frames,
                views=frames * 2,
                vectors=scores,
                exact_vectors=exact,
                maximum_score_difference=max(errors),
                alerts=alerts,
                correct=correct,
                misses=misses,
                normal_minutes=exposure,
                false_alerts=false,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    audit()
