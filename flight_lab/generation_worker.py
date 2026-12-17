"""Single CPU worker. The verified study engine owns every readout and temporal decision."""

import base64
import copy
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import io
import json
from multiprocessing.connection import Connection
import sys
from time import perf_counter

import numpy as np
from PIL import Image
from .generations import (
    ROOT,
    LOCK,
    EXTRAS,
    G,
    SYSTEMS,
    NAMES,
    TARGETS,
    recipe,
    system_info,
    check_files,
    verified,
    read,
    checksum,
)


def digest(x):
    return hashlib.sha256(x.tobytes()).hexdigest()


def png(im):
    buf = io.BytesIO()
    im.save(buf, "PNG", compress_level=1)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def dependencies():
    if EXTRAS.is_dir() and str(EXTRAS) not in sys.path:
        sys.path.append(str(EXTRAS))


@lru_cache(1)
def study():
    check_files(LOCK["files"])
    frozen = read(G / "decision.json")
    base = ROOT / "research/gen3"
    for path, sha in frozen["code"].items():
        verified(base / path, sha)
    dependencies()
    sys.path.insert(0, str(base))
    import runtime

    if tuple(runtime.CLASSES) != tuple(NAMES):
        raise ValueError("The study task order changed")
    return runtime


@lru_cache
def template(key):
    rt = study()
    for graph in SYSTEMS[key][2]:
        spec = LOCK["graphs"][graph]
        path = rt.modelpath(graph)
        if verified(path, spec["sha256"]) != ROOT / spec["path"]:
            raise ValueError("Unexpected component path")
    return rt.Engine(SYSTEMS[key][0], recipe())


class Trace:
    """Pass the study tensors through unchanged and retain the latest call for inspection."""

    def __init__(self, net):
        self.net = net

    def get_inputs(self):
        return self.net.get_inputs()

    def run(self, names, feeds):
        self.tensor = next(iter(feeds.values()))
        self.utc = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        t = perf_counter()
        self.out = self.net.run(names, feeds)
        self.ms = (perf_counter() - t) * 1000
        return self.out


def original_input(key, tensor):
    data = tensor[0].transpose(1, 2, 0)
    if key == "road":
        x = data * [58.395, 57.12, 57.375] + [123.675, 116.28, 103.53]
    else:
        x = (data * [0.229, 0.224, 0.225] + [0.485, 0.456, 0.406]) * 255
    return Image.fromarray(np.rint(x).clip(0, 255).astype("uint8"))


class RoadTrace:
    def __init__(self, road):
        self.driver = copy.copy(road)
        self.driver.net = Trace(road.net)

    def reset(self):
        self.driver.reset()

    def score(self, *args):
        result = self.driver.score(*args)
        self.evidence = result[0]
        return result


class StudyRun:
    def __init__(self, key, route=False, private=False):
        self.key = key
        self.route = route
        self.private = private
        self.index = self.serial = 0
        if key == "ladi":
            dependencies()
            from .previous import Adapter

            self.adapter = Adapter(route)
            return
        self.info = system_info(key)
        self.rt = study()
        # Templates only contain weight sessions. No recording has ever entered them.
        self.engine = copy.copy(template(key))
        self.engine.nets = {k: Trace(n) for k, n in self.engine.nets.items()}
        if self.engine.road:
            self.engine.road = RoadTrace(self.engine.road)

    def process(self, im, t, shot, delay, limit, visuals=True):
        if self.key == "ladi":
            row, inputs, aux = self.adapter.inspect(
                im, t, shot=shot, delay=delay, limit=limit
            )
            row.update(model_id=self.key)
            self.index += 1
            return dict(
                measurement=row,
                inputs=[png(i) for i in inputs] if visuals else [],
                overlays={},
                aux=None,
            )
        before = perf_counter()
        sample = im
        if self.private and self.key not in ("g1", "g2"):
            sample = im.copy()
            sample.thumbnail((768, 768), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            sample.save(buf, "JPEG", quality=94, subsampling=0)
            sample = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
        x = np.asarray(sample)
        meta = dict(
            id="frame",
            recording="session",
            shot=shot,
            timestamp=t,
            source="route" if self.route else "recording",
        )
        e = self.engine
        if e.active is None:
            e.reset(meta)
            # Capture the gate's own reason and first supporting timestamp.
            # Signalling remains entirely inside the frozen Engine.
            for gate in e.alerts:
                if isinstance(gate, self.rt.ControlGate):
                    continue

                def capture(*args, _step=gate.step, _gate=gate):
                    _gate.observed = _step(*args)
                    return _gate.observed

                gate.step = capture
        p, s, notified, review, net_ms, ms = e.process(meta, x)
        elapsed = (perf_counter() - before) * 1000
        scores = dict(zip(TARGETS, map(float, p)))
        support = dict(zip(TARGETS, map(float, s)))
        positive = [k for k in TARGETS if scores[k] >= self.info["image_cutoffs"][k]]
        winner = max(positive, key=scores.get) if positive else "normal"
        status = {}
        alerts = []
        for j, label in enumerate(TARGETS):
            g = e.alerts[j]
            rule = self.info["policy"][label]
            control = "rule" in rule
            cutoff = rule["threshold"]
            grounded = not control and s[j] >= 0.35 and rule["kind"] == "adaptive"
            threshold = float(cutoff - (0.045 if grounded else 0))
            if control:
                n = rule["rule"]["n"]
                count = (
                    g.consecutive
                    if rule["rule"]["kind"] == "streak"
                    else sum(y for _, y in g.window)
                )
                start = t
                if count >= n and len(g.window) == n:
                    start = self.times[-n + 1] if n > 1 else t
                cooldown = rule["rule"]["cool"]
                window = n
            else:
                n = rule["hits"]
                if grounded:
                    n = min(2, n)
                votes = [a for a, b in g.q if b]
                count = len(votes)
                start = votes[0] if votes else t
                cooldown = rule["cool"]
                window = rule["window"]
                mode = rule["kind"]
                if mode in ("fixed", "pair"):
                    n = 2 if mode == "pair" else n
                    count = 0
                    for _, ok in reversed(g.q):
                        if not ok:
                            break
                        count += 1
                elif mode == "instant" or p[j] >= rule["urgent"]:
                    n = 1
                if g.observed:
                    start = g.observed["first"]
            confirmed = self.rt.CLASSES[j] in notified
            remaining = max(0.0, float(cooldown - (t - g.sent)))
            status[label] = dict(
                count=int(count),
                needed=n,
                window=window,
                threshold=threshold,
                support=support[label],
                confidence=scores[label],
                active=bool(g.active),
                suppressed=bool((g.active or remaining > 0) and not confirmed),
                cooldown_s=remaining,
                confirmed=confirmed,
                reason=(g.observed or {}).get("reason")
                if not control
                else rule["rule"]["kind"],
                review=self.rt.CLASSES[j] in review,
                moving_average=float(g.avg)
                if control and rule["rule"]["kind"] == "ewma"
                else None,
            )
            if confirmed:
                self.serial += 1
                alerts.append(
                    dict(
                        id=self.serial,
                        label=label,
                        first_s=start,
                        confirmed_s=t,
                        delivered_s=t + delay if t + delay <= limit + 1e-8 else None,
                        confidence=scores[label],
                    )
                )
        self.times = (getattr(self, "times", []) + [t])[-10:]
        traces = {**e.nets}
        vehicles = []
        if e.road:
            traces["road"] = e.road.driver.net
            vehicles = [
                dict(
                    xyxy=[a * im.width, b * im.height, c * im.width, d * im.height],
                    confidence=v,
                    track=i,
                )
                for a, b, c, d, v, i in json.loads(e.road.evidence["boxes"])
            ]
        raw = []
        inputs = []
        maps = {}
        for name, trace in traces.items():
            tensor = trace.tensor
            result = trace.out
            image = original_input(name, tensor)
            if visuals:
                inputs.append(png(image))
            detail = dict(
                name=name,
                box=[0, 0, 1, 1],
                sha256=self.info["components"][name],
                tensor_sha256=digest(tensor),
                input_sha256=checksum(image),
                shape=list(tensor.shape),
                output_sha256=[digest(v) for v in result],
                output_shapes=[list(v.shape) for v in result],
                utc=trace.utc,
                inference_ms=trace.ms,
            )
            if name != "road":
                detail["logits"] = result[0][0].tolist()
                ordered = list(TARGETS[: len(detail["logits"])])
                detail["ordered_tasks"] = ordered
                # An expert exports the same tensor shape as the shared model.
                # Only the head marked in its training receipt can be interpreted.
                detail["trained_scene_tasks"] = {
                    "flood": [TARGETS[0]],
                    "fire": [TARGETS[1]],
                    "damage": [TARGETS[2]],
                }.get(name, ordered)
            if name in ("shared", "flood", "fire", "damage"):
                y, x0, h, w = self.rt.scaled_region(sample.height, sample.width, 384)
                indices = {
                    "shared": [0, 1, 2, 3, 6],
                    "flood": [0, 3],
                    "fire": [1, 6],
                    "damage": [2],
                }[name]
                detail["trained_task_maps"] = {}
                for i in indices:
                    channel = {3: "water", 6: "flame"}.get(i) or TARGETS[i]
                    field = self.rt.expit(result[1][0, i, y : y + h, x0 : x0 + w])
                    layer = Image.fromarray(np.rint(field * 255).astype("uint8"))
                    detail["trained_task_maps"][channel] = dict(
                        peak=float(field.max()), sha256=checksum(layer)
                    )
                    if visuals:
                        maps[channel] = png(layer)
            raw.append(detail)
        self.index += 1
        row = dict(
            model_id=self.key,
            mode="letterbox",
            source_sha256=checksum(im),
            size=list(im.size),
            sample_sha256=checksum(sample),
            preprocessing="Study 03 private JPEG"
            if sample is not im
            else "Archival RGB",
            selected=1 if len(raw) > 1 else 0,
            utc=raw[0]["utc"],
            sha256=self.info["sha256"],
            time_s=t,
            raw=raw,
            scores=scores,
            positive=positive,
            winner=winner,
            alerts=alerts,
            review_flags=[NAMES[k] for k in review],
            support=support,
            status=status,
            inference_ms=float(net_ms),
            processing_ms=elapsed,
            engine_ms=float(ms),
            detector=None,
            vehicles=vehicles,
            camera_quality=float(e.raw["camera"][0]),
        )
        return dict(measurement=row, inputs=inputs, overlays=maps, aux=None)


def serve(fd):
    pipe = Connection(fd)
    sessions = {}
    while True:
        try:
            req = json.loads(pipe.recv_bytes())
        except (EOFError, OSError):
            return
        if "close" in req:
            sessions.pop(req["close"], None)
            pipe.send_bytes(b"{}")
            continue
        token = req["token"]
        data = pipe.recv_bytes()
        try:
            im = Image.frombytes("RGB", tuple(req["size"]), data)
            if not req["index"]:
                sessions[token] = StudyRun(req["key"], req["route"], req["private"])
            run = sessions.get(token)
            if not run or run.index != req["index"]:
                raise ValueError("CPU state unavailable. Resume the experiment.")
            response = run.process(
                im, req["t"], req["shot"], req["delay"], req["limit"], req["visuals"]
            )
            payload = json.dumps(
                response, allow_nan=False, separators=(",", ":")
            ).encode()
        except Exception as exc:
            import traceback

            traceback.print_exc()
            sessions.pop(token, None)
            message = (
                str(exc)
                if isinstance(exc, ValueError)
                and len(str(exc)) < 150
                and "/" not in str(exc)
                else "Model verification or inference failed. Check the local study installation."
            )
            payload = json.dumps(dict(error=message)).encode()
        pipe.send_bytes(payload)


if __name__ == "__main__":
    serve(int(sys.argv[1]))
