"""Mode B. Observe real pixels at a selected pose, then deliver external inference."""

import math

import numpy as np

from .aerial_assets import coordinates, map_image, metadata, record, scenes
from .aerial_camera import Camera, DEFAULTS, FULL, GRID, LIMITS, box, settings
from .aerial_policy import Policy


__all__ = ["DEFAULTS", "LIMITS", "Search", "map_image", "scenes"]


def _grid(flat):
    return flat.reshape(GRID, GRID).round(6).tolist()


class Search:
    """One independent trajectory. observe() does not change the simulation clock."""

    def __init__(self, scene_id, strategy, seed, calibration=None):
        if strategy not in ("grid", "bayes", "mcts"):
            raise ValueError("Unknown search strategy.")
        if type(seed) is not int:
            raise ValueError("Provide an integer planning seed.")
        self.scene = metadata(record(scene_id))
        self.calibration = settings({} if calibration is None else calibration)
        self.camera = Camera(self.scene, self.calibration, seed)
        self.policy = Policy(self.camera, self.calibration, strategy, seed)
        self._image = map_image(scene_id)
        self.seed = seed
        self.strategy = strategy
        self.cell = self.policy.route[0]
        self.distance_m = self.elapsed_s = self.gain = 0.0
        self.step = self.revisits = self.repeated_edges = 0
        self.done = False
        self.seen = np.zeros(self.camera.samples**2, dtype=bool)
        self.analyzed = np.zeros_like(self.seen)
        self._edges = set()
        self._path = [self.camera.normalized(self.cell)]
        self._last = None

    def observe(self):
        if self.done:
            raise RuntimeError("This search is complete.")
        return self.camera.capture(self._image, self.cell)

    def observation(self):
        """Metadata for the next observe(), including its simulated capture time."""
        if self.done:
            return None
        pos = self.camera.normalized(self.cell)
        lon, lat = coordinates(self.scene, pos)
        return dict(
            position=pos,
            latitude=lat,
            longitude=lon,
            footprint=self.camera.polygon(self.cell),
            elapsed_s=self.elapsed_s,
            distance_m=self.distance_m,
        )

    def state(self):
        """The last evaluated frame and its proposed successor, or the initial pose."""
        if self._last is not None:
            return self._last
        return self._state(
            "Ready", "Waiting for the first camera sample.", [], [], 0.0, False
        )

    def _state(self, decision, reason, ai, footprints, gain, repeated):
        cam = self.camera

        def coverage_grid(mask):
            sub = cam.sub
            return _grid(mask.reshape(GRID, sub, GRID, sub).mean(axis=(1, 3)))

        return dict(
            **self.observation(),
            scene_id=self.scene["id"],
            strategy=self.strategy,
            seed=self.seed,
            calibration=self.calibration.copy(),
            sensor_in_range=cam.in_range,
            effective_altitude_m=cam.altitude,
            step=self.step,
            path=list(self._path),
            coverage=float(self.seen.mean()),
            ai_coverage=float(self.analyzed.mean()),
            unobserved=1 - float(self.seen.mean()),
            coverage_grid=coverage_grid(self.seen),
            ai_grid=coverage_grid(self.analyzed),
            heatmap=_grid(self.policy.risk),
            ai_footprint=ai,
            ai_footprints=footprints,
            information_gain_bits=self.gain,
            step_gain_bits=gain,
            revisits=self.revisits,
            repeated_route=repeated,
            repeated_edges=self.repeated_edges,
            decision=decision,
            reason=reason,
            delivered_s=self.elapsed_s + self.calibration["delay_s"]
            if self.step
            else None,
            done=False,
            next_observation=self.observation(),
        )

    def advance(self, scores, crop_box, *, observation_time_s=None, input_boxes=None):
        """Apply the scores for this capture, choose a route, then queue the next pose.

        crop_box identifies the scored region. input_boxes lists all classifier views
        used for coverage. Pass None for scores only in explicit search-only runs.
        """
        if self.done:
            raise RuntimeError("This search is complete.")
        price = self.calibration["delay_s"]
        budget = self.calibration["budget_s"]
        t = self.elapsed_s if observation_time_s is None else observation_time_s
        if (
            type(t) not in (int, float)
            or not math.isfinite(t)
            or t + 1e-8 < self.elapsed_s
            or t + price > budget + 1e-8
        ):
            raise ValueError(
                "Capture time falls outside the available observation window."
            )
        q = None
        if scores is not None:
            if (
                not isinstance(scores, dict)
                or "normal" not in scores
                or not all(
                    type(v) in (float, int) and 0 <= v <= 1 for v in scores.values()
                )
            ):
                raise ValueError("Scores must include a finite normal probability.")
            q = 1 - scores["normal"]
        crop = box(crop_box)
        boxes = [crop]
        if input_boxes is not None:
            if not isinstance(input_boxes, (tuple, list)) or len(input_boxes) > 32:
                raise ValueError("Expected a list of up to 32 input boxes.")
            boxes.extend(box(b) for b in input_boxes)
        unique = tuple(dict.fromkeys(boxes))
        # If full inference was performed its union includes every smaller tile.
        union = (FULL,) if FULL in unique else tuple(sorted(unique))
        cam = self.camera
        self.elapsed_s = float(t)
        self.step += 1
        visible = cam.indices(self.cell)
        if self.seen[visible].any():
            self.revisits += 1
        self.seen[visible] = True
        if q is not None:
            inputs = self.policy.input_region(self.cell, union)
            # Enforce inclusion at trapezoid boundaries despite floating-point error.
            inputs = inputs[self.seen[inputs]]
            self.analyzed[inputs] = True
            measured = cam.fractions(cam.indices(self.cell, crop))
            exposed = cam.fractions(inputs)
            ai = cam.polygon(self.cell, crop)
            polygons = [cam.polygon(self.cell, b) for b in unique]
        else:
            measured, ai, polygons = None, [], []
            exposed = cam.fractions(visible)
            union = (FULL,)
        gain = self.policy.update(self.cell, q, measured, exposed, union)
        self.gain += gain
        path, dt, reason = self.policy.choose(
            self.cell, budget - self.elapsed_s - price
        )
        traversed = [self.cell, *path]
        edges = [frozenset((a, b)) for a, b in zip(traversed, path)]
        repeats = sum(e in self._edges for e in edges)
        self._edges.update(edges)
        self.repeated_edges += repeats
        decision = {"grid": "Fixed grid", "bayes": "Bayesian greedy", "mcts": "MCTS"}[
            self.strategy
        ]
        if path:
            decision += f" + A* · {len(path) * cam.step:.0f} m"
        else:
            decision = "Complete"
        state = self._state(decision, reason, ai, polygons, gain, bool(repeats))
        state["planned_path"] = [cam.normalized(p) for p in traversed]
        self.done = not path
        if path:
            self.cell = path[-1]
            self._path.extend(state["planned_path"][1:])
            self.distance_m += len(path) * cam.step
            self.elapsed_s += dt
        state.update(done=self.done, next_observation=self.observation())
        self._last = state
        return state
