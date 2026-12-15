"""Live model execution. Only pixels, configuration and past observations enter this module."""

import hashlib
import math
from datetime import datetime, timezone
from time import perf_counter

from PIL import Image

from .core import LABELS, model

MODES = {
    "center": "Original center crop",
    "full": "Full frame · stretch",
    "tiles": "Overlapping squares",
    "multi": "Two-scale scan",
    "region": "Center and inset regions",
    "smooth": "Temporal mean · 3 samples",
}
FULL = [0.0, 0.0, 1.0, 1.0]


def checksum(im):
    return hashlib.sha256(im.tobytes()).hexdigest()


def center_box(w, h):
    rw, rh = (int(224 * w / h), 224) if w >= h else (224, int(224 * h / w))
    x, y = round((rw - 224) / 2), round((rh - 224) / 2)
    return [x / rw, y / rh, (x + 224) / rw, (y + 224) / rh]


def regions(image, mode):
    """Each entry pairs the exact source extent with the image fed to the baseline."""
    if mode not in MODES:
        raise ValueError("Unknown sampling mode")
    w, h = image.size
    if mode in ("center", "smooth", "region"):
        yield center_box(w, h), image
    if mode in ("full", "multi"):
        yield FULL, image.resize((224, 224), Image.Resampling.BILINEAR)
    if mode in ("tiles", "multi", "region"):
        # One and a half adjacent fields, or smaller insets for a second magnification.
        s = min(w, h)
        if mode == "region":
            s = max(1, round(s * 0.6))
        cols = max(1, min(5, math.ceil((w - s) / (0.72 * s)) + 1))
        rows = max(1, min(5, math.ceil((h - s) / (0.72 * s)) + 1))
        for j in range(rows):
            for i in range(cols):
                x = round((w - s) * i / max(1, cols - 1))
                y = round((h - s) * j / max(1, rows - 1))
                yield (
                    [x / w, y / h, (x + s) / w, (y + s) / h],
                    image.crop((x, y, x + s, y + s)),
                )


def overlap(a, b):
    def area(x):
        return max(0, x[2] - x[0]) * max(0, x[3] - x[1])

    inter = area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])
    return inter / max(1e-10, area(a) + area(b) - inter)


class Tracks:
    """Greedy IoU association for visualization only. IDs expire with camera motion."""

    def __init__(self):
        self.last = []
        self.serial = 0

    def assign(self, boxes):
        unused = self.last.copy()
        result = []
        for item in sorted(boxes, key=lambda x: -x["confidence"]):
            best = max(
                unused, key=lambda p: overlap(item["xyxy"], p["xyxy"]), default=None
            )
            if best and overlap(best["xyxy"], item["xyxy"]) >= 0.3:
                track = best["track"]
                unused.remove(best)
            else:
                self.serial += 1
                track = self.serial
            result.append(dict(item, track=track))
        self.last = result
        return result


class Confirmation:
    """Permit independent categories. An active episode must clear before rearming."""

    def __init__(self, threshold=0.75, repeats=2):
        self.threshold = threshold
        self.repeats = repeats
        self.evidence = {}
        self.active = {}
        self.serial = 0

    def update(self, views, t, delay, limit):
        fires = []
        status = {}
        for label in LABELS:
            if label == "normal":
                continue
            candidates = [
                v
                for v in views
                if max(v["scores"], key=v["scores"].get) == label
                and v["scores"][label] >= self.threshold
            ]
            last = self.evidence.get(label)
            # A repeated prediction must include a spatially overlapping observation.
            continuing = [
                v for v in candidates if last and overlap(v["box"], last["box"]) >= 0.1
            ]
            if not candidates:
                self.evidence.pop(label, None)
                if label in self.active:
                    self.active[label] += 1
                    if self.active[label] >= 2:
                        del self.active[label]
                continue
            best = max(continuing or candidates, key=lambda v: v["scores"][label])
            n = last["count"] + 1 if continuing else 1
            self.evidence[label] = dict(
                count=n, box=best["box"], first_s=last["first_s"] if continuing else t
            )
            already = label in self.active
            if already:
                self.active[label] = 0
            status[label] = dict(
                count=n,
                confidence=best["scores"][label],
                box=best["box"],
                suppressed=already,
            )
            if n >= self.repeats and not already:
                self.active[label] = 0
                self.serial += 1
                fires.append(
                    dict(
                        id=self.serial,
                        label=label,
                        first_s=self.evidence[label]["first_s"],
                        confirmed_s=t,
                        delivered_s=t + delay if t + delay <= limit + 1e-8 else None,
                        confidence=best["scores"][label],
                        region=best["box"],
                    )
                )
        return status, fires


class Observer:
    def __init__(self, mode="center", threshold=0.75, confirmations=2, detector=None):
        self.mode = mode
        self.confirm = Confirmation(threshold, confirmations)
        self.detector = detector
        self.tracks = Tracks()
        self.recent = []

    def inspect(self, image, t, *, delay=0.25, limit=math.inf):
        before = perf_counter()
        source = image.convert("RGB")
        classifier = model()
        raw = []
        inputs = []
        for box, im in regions(source, self.mode):
            when = datetime.now(timezone.utc).isoformat(timespec="microseconds")
            out = classifier.predict(im)
            inputs.append(out["input"])
            raw.append(
                dict(
                    box=box,
                    scores=out["scores"],
                    input_sha256=checksum(out["input"]),
                    utc=when,
                    inference_ms=out["inference_ms"],
                )
            )
        # Largest emergency probability in any view. This is selection, not a calibrated posterior.
        idx = max(
            range(len(raw)),
            key=lambda i: max(raw[i]["scores"][k] for k in LABELS if k != "normal"),
        )
        scores = raw[idx]["scores"]
        votes = raw
        if self.mode == "smooth":
            self.recent = (self.recent + [scores])[-3:]
            scores = {
                k: sum(v[k] for v in self.recent) / len(self.recent) for k in LABELS
            }
            votes = [dict(scores=scores, box=raw[idx]["box"])]
        det = None
        aux = None
        if self.detector:
            from .people import detect

            det = detect(self.detector, source)
            aux = det.pop("input")
            det["input_sha256"] = checksum(aux)
            det["boxes"] = self.tracks.assign(det["boxes"])
        status, alerts = self.confirm.update(votes, t, delay, limit)
        winner = max(scores, key=scores.get)
        result = dict(
            time_s=t,
            utc=raw[0]["utc"],
            sha256=classifier.info["sha256"],
            source_sha256=checksum(source),
            size=list(source.size),
            mode=self.mode,
            raw=raw,
            selected=idx,
            scores=scores,
            winner=winner,
            status=status,
            alerts=alerts,
            inference_ms=sum(v["inference_ms"] for v in raw),
            detector=det,
            processing_ms=(perf_counter() - before) * 1000,
        )
        return result, inputs, aux
