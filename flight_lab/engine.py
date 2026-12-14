"""Discrete-event flight. Only delivered class scores cross the planner interface."""

from __future__ import annotations

import hashlib
import io
import math
from time import perf_counter

from PIL import Image

from .navigation import Timing, turn_time
from .packs import Evaluator
from .planners import Adaptive, Grid


def flight_parameters(profile, camera):
    fields = profile["fields"]

    def value(k):
        v = fields[k]["value"]
        if v is None:
            raise ValueError(f"Set {k} in the drone profile before flying.")
        return v

    for k, expected in zip(
        (
            "hfov_deg",
            "capture_width",
            "capture_height",
            "offset_forward_m",
            "offset_right_m",
            "offset_up_m",
        ),
        (camera["hfov_deg"], camera["width"], camera["height"], *camera["offset_m"]),
    ):
        if not math.isclose(value(k), expected, abs_tol=1e-6):
            raise ValueError(
                f"Profile {k} differs from the pack calibration ({expected}). "
                "Choose a matching profile or render that camera."
            )
    timing = Timing(
        *(
            value(k)
            for k in (
                "speed_mps",
                "accel_mps2",
                "braking_m",
                "turn_dps",
                "sample_s",
                "delay_s",
            )
        )
    )
    energy = None
    if all(
        fields[k]["source"] == "measured" for k in ("voltage_v", "current_a")
    ) and all(fields[k]["value"] is not None for k in ("capacity_mah", "reserve_pct")):
        amp, volt = value("current_a"), value("voltage_v")
        seconds = value("capacity_mah") * 3.6 * (1 - value("reserve_pct") / 100) / amp
        energy = dict(power_w=amp * volt, usable_s=seconds)
    return timing, energy


def metrics(incident):
    return dict(
        incident=incident,
        status="searching",
        elapsed_s=0.0,
        distance_m=0.0,
        first_visible_s=None,
        first_correct_s=None,
        coverage_pct=0.0,
        false_alerts=0,
        false_alerts_per_min=None,
        miss=False,
        timeout=False,
        invalid_views=0,
        planning_ms=0.0,
        inference_ms=0.0,
        energy_wh=None,
        captures=0,
        delivered=0,
    )


class Flight:
    def __init__(self, strategy, cfg, profile, pack, model):
        self.strategy, self.cfg, self.model, self.pack = strategy, cfg, model, pack
        self.nav = pack.navigation(cfg)
        self.scorer = Evaluator(pack, cfg.variant)
        self.timing, self.energy = flight_parameters(profile, pack.camera)
        self.budget = (
            min(cfg.budget_s, self.energy["usable_s"]) if self.energy else cfg.budget_s
        )
        self.planner = (
            Grid(self.nav, cfg.overlap)
            if strategy == "grid"
            else Adaptive(
                self.nav, self.timing, strategy, cfg.seed, cfg.iterations, cfg.depth
            )
        )
        self.m = metrics(self.scorer.incident)
        self.data = dict(strategy=strategy, events=[], metrics=self.m)
        self.t, self.distance = 0.0, 0.0
        self.cell, self.heading = cfg.start, cfg.heading
        self.covered = set()
        self.last_sample = -math.inf
        self.streak, self.label = 0, None
        self.events = self.fly()

    def event(self, kind, **attrs):
        self.m.update(elapsed_s=self.t, distance_m=self.distance)
        if self.energy:
            self.m["energy_wh"] = self.energy["power_w"] * self.t / 3600
        event = dict(
            t=self.t,
            kind=kind,
            x=self.cell[0],
            y=self.cell[1],
            heading=self.heading,
            distance_m=self.distance,
        )
        event.update(attrs)
        self.data["events"].append(event)
        return event

    def score_alert(self, scores, visible, frame, capture_t):
        self.label, self.streak, confirmed = advance_streak(
            self.label, self.streak, scores, self.cfg.confidence, self.cfg.confirmations
        )
        if not confirmed:
            return None
        label = self.label
        correct = visible and label == self.scorer.incident
        if correct and self.m["first_correct_s"] is None:
            self.m["first_correct_s"] = self.t
        if not correct:
            self.m["false_alerts"] += 1
        return dict(
            label=label,
            correct=correct,
            frame=frame,
            t=self.t,
            capture_t=capture_t,
            confidence=scores[label],
        )

    def sample(self):
        self.t = min(self.budget, max(self.t, self.last_sample + self.timing.sample))
        if self.t >= self.budget:
            return
        self.last_sample = self.t
        try:
            identifier, path = self.pack.view(
                self.cfg.variant,
                self.cell,
                self.heading,
                self.cfg.altitude,
                self.cfg.tilt,
            )
            raw = path.read_bytes()
            content_hash = hashlib.sha256(raw).hexdigest()
            with Image.open(io.BytesIO(raw)) as source:
                if source.size != (
                    self.pack.camera["width"],
                    self.pack.camera["height"],
                ):
                    raise ValueError("Frame dimensions differ from camera calibration.")
                rgb = source.convert("RGB")
            visible = self.scorer.visible(identifier)
        except (OSError, ValueError) as exc:
            self.m["invalid_views"] += 1
            self.label, self.streak = None, 0
            yield self.event("invalid", reason=str(exc))
            return
        region = self.nav.footprint(self.cell, self.heading)
        polygon = self.nav.polygon(self.cell, self.heading)
        self.covered.update(region)
        self.m["coverage_pct"] = 100 * len(self.covered) / len(self.nav.cells)
        self.m["captures"] += 1
        if visible and self.m["first_visible_s"] is None:
            self.m["first_visible_s"] = self.t
        url = f"/api/frame/{self.pack.id}/{identifier}?version={self.pack.meta['version']}&sha256={content_hash}"
        yield self.event(
            "capture",
            frame=url,
            visible=visible,
            footprint=sorted(region),
            footprint_polygon=polygon,
        )
        prediction = self.model.predict(rgb)
        scores, ms = prediction["scores"], prediction["inference_ms"]
        self.m["inference_ms"] += ms
        capture_t = self.t
        if self.t + self.timing.delay > self.budget:
            self.t = self.budget
            return
        self.t += self.timing.delay
        self.planner.observe(self.cell, self.heading, scores)
        alert = self.score_alert(scores, visible, url, capture_t)
        self.m["delivered"] += 1
        yield self.event(
            "observation",
            capture_t=capture_t,
            frame=url,
            scores=scores,
            inference_ms=ms,
            footprint=sorted(region),
            footprint_polygon=polygon,
            visible=visible,
            alert=alert,
        )

    def move(self, dest, heading):
        origin, old_heading = self.cell, self.heading
        turn = turn_time(old_heading, heading, self.timing.yaw_rate)
        length = 0 if dest == origin else self.nav.step_m
        segments = self.timing.segments(length) if length else (0, 0, 0, 0)
        yield self.event(
            "depart",
            destination=dest,
            target_heading=heading,
            turn_s=turn,
            acceleration_s=segments[1],
            cruise_s=segments[2],
            braking_s=segments[3],
        )
        if self.t + turn > self.budget:
            angle = (heading - old_heading + 180) % 360 - 180
            self.heading = (old_heading + angle * (self.budget - self.t) / turn) % 360
            self.t = self.budget
            return
        self.t += turn
        self.heading = heading
        travel = sum(segments[1:])
        if self.t + travel > self.budget:
            traveled = self.timing.distance_at(length, self.budget - self.t)
            self.distance += traveled
            self.cell = tuple(
                v + (w - v) * traveled / length for v, w in zip(origin, dest)
            )
            self.t = self.budget
            return
        self.t += travel
        self.distance += length
        self.cell = dest
        yield self.event("arrive")
        yield from self.sample()

    def fly(self):
        yield from self.sample()
        while self.t < self.budget - 1e-9:
            before = perf_counter()
            path, reason = self.planner.choose(
                self.cell, self.heading, self.budget - self.t
            )
            ms = (perf_counter() - before) * 1000
            self.m["planning_ms"] += ms
            yield self.event(
                "decision",
                reason=reason,
                destination=path[-1][0] if path else self.cell,
                planning_ms=ms,
            )
            if not path:
                break
            for dest, heading in path:
                yield from self.move(dest, heading)
                if self.t >= self.budget - 1e-9:
                    break
        self.t = self.budget
        normal = self.scorer.incident == "normal"
        missed = not normal and self.m["first_correct_s"] is None
        self.m.update(
            miss=missed,
            timeout=missed,
            status="invalid"
            if self.m["invalid_views"]
            else ("normal_complete" if normal else "timeout" if missed else "found"),
            false_alerts_per_min=self.m["false_alerts"] / (self.t / 60)
            if normal
            else None,
        )
        yield self.event("finish")


def advance_streak(previous, streak, scores, threshold=0.75, confirmations=2):
    """One episode on the exact confirming sample. Shared by video and simulated flights."""
    if not scores:
        return None, 0, False
    label = max(scores, key=scores.get)
    if label == "normal" or scores[label] < threshold:
        return None, 0, False
    streak = streak + 1 if label == previous else 1
    return label, streak, streak == confirmations
