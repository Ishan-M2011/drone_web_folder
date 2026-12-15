"""Supplementary controlled-distance challenge, independent of the routing trials."""

from pathlib import Path
from itertools import product
import argparse, json
from flight_lab.core import digest, model, save
from flight_lab.world import generate, checks, obstacles, TYPES
from flight_lab.geometry import Calibration, camera, Setup
from flight_lab.detector import PersonDetector
from flight_lab.render import render


def probes(detector):
    profile = Calibration(readings={"tilt": {"value": 90, "source": "estimated"}})
    for seed, terrain in enumerate(
        ["urban", "park", "forest", "residential", "highway"], 99101
    ):
        for label, altitude, condition in product(
            [*TYPES, "normal"], (9, 18, 36), ("clear", "haze", "dusk")
        ):
            cfg = Setup(
                n=10,
                terrain=terrain,
                layout=seed - 70000,
                seed=seed,
                camera=profile,
                target="person" if label == "normal" else label,
                altitude=altitude,
                crowd=0,
                count=int(label != "normal"),
                locations=((5, 5),) if label != "normal" else (),
                condition=condition,
            )
            _, events = generate(cfg)
            cam = camera(cfg, (5, 5), 0)
            evidence = checks(cfg, cam, events, 0, obstacles(cfg, cam))
            im = render(cfg, events, (5, 5), 0, 0)
            pred = model().predict(im)
            detected = detector.predict(im) if label in {"person", "normal"} else None
            winner = max(pred["scores"], key=pred["scores"].get)
            body = None
            if label == "person":
                x, y, _ = cam.project(events[0].x, events[0].y)
                body = evidence[0]["physical"] and any(
                    a <= x <= c and b <= y <= d
                    for a, b, c, d in [v["box"] for v in detected["detections"]]
                )
            yield dict(
                config=cfg.model_dump(mode="json"),
                label=label,
                evidence=evidence,
                winner=winner,
                scores=pred["scores"],
                correct=winner == label if label != "person" else None,
                body_hit=body,
                input_hash=digest(pred["input"].tobytes()),
                forward_ms=pred["inference_ms"],
                detections=detected["detections"] if detected else None,
                detector_ms=detected["inference_ms"] if detected else None,
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("onnx", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    detector = PersonDetector(args.onnx)
    if (
        detector.info["sha256"]
        != "1f8f9247fa851f4df0514754a13d06875676748e516a109ec5e5b163be5ef094"
    ):
        raise ValueError("Wrong comparator")
    values = list(probes(detector))
    assert len(values) == 270
    save(args.out, dict(detector=detector.info, model=model().info, rows=values))
    for alt in (9, 18, 36):
        rows = [v for v in values if v["config"]["altitude"] == alt]
        print(
            alt,
            sum(v["correct"] is True for v in rows),
            sum(v["body_hit"] is True for v in rows),
        )
