"""Online search with geometry and delivered evidence only. No image catalog or labels."""

from dataclasses import dataclass
from math import log, sqrt
import random

import numpy as np

from .aerial_camera import GRID
from .navigation import DIRECTIONS, Navigation, Timing
from .planners import Node


@dataclass(frozen=True)
class Action:
    goal: tuple
    seconds: float


def _entropy(p):
    return -p * np.log2(p) - (1 - p) * np.log2(1 - p)


class Policy:
    def __init__(self, camera, cfg, strategy, seed):
        self.camera = camera
        self.strategy = strategy
        self.rng = random.Random(seed)
        nx, ny = camera.shape
        cells = frozenset((x, y) for y in range(ny) for x in range(nx))
        self.nav = Navigation(
            cells,
            camera.step,
            cfg["fov_deg"],
            camera.width / camera.height,
            camera.altitude,
            90 - cfg["tilt_deg"],
            (camera.offset, 0, 0),
            (0,),
        )
        speed, accel = cfg["speed_mps"], cfg["accel_mps2"]
        self.timing = Timing(
            speed, accel, speed**2 / (2 * accel), 90, cfg["sample_s"], cfg["delay_s"]
        )
        # All three strategies share one seeded corner and a uniform risk prior.
        corners = random.Random(f"start:{seed}")

        def lanes(n):
            v = sorted(set(range(0, n, 2)) | {n - 1})
            return v if corners.randrange(2) else v[::-1]

        xs, ys = lanes(nx), lanes(ny)
        self.route = [
            (x, y) for i, y in enumerate(ys) for x in (xs if i % 2 == 0 else xs[::-1])
        ]
        self.index = 0
        self.visited = set()
        self.risk = np.full(GRID**2, 0.05)
        self.exposure = np.zeros(GRID**2)
        self._forecast = {}
        self._boxes = ()

    def update(self, current, q, measured, exposed, boxes):
        self.visited.add(current)
        if boxes != self._boxes:
            self._forecast.clear()
            self._boxes = boxes
        if q is None:
            self.exposure += exposed
            return 0.0
        # Independent occupancy odds. Assumed sensitivity/specificity of 0.8
        # regularize soft evidence. Repeated views supply less independent evidence.
        prior = self.risk
        ratio = (0.2 + 0.6 * q) / (0.8 - 0.6 * q)
        odds = prior / (1 - prior) * ratio ** (measured / (1 + self.exposure))
        post = np.clip(odds / (1 + odds), 1e-7, 1 - 1e-7)
        self.risk = post
        self.exposure += exposed
        kl = post * np.log2(post / prior) + (1 - post) * np.log2(
            (1 - post) / (1 - prior)
        )
        return max(0.0, float(kl.sum()))

    def input_region(self, cell, boxes):
        ids = [self.camera.indices(cell, b) for b in boxes]
        return ids[0] if len(ids) == 1 else np.unique(np.concatenate(ids))

    def _area(self, cell):
        if cell not in self._forecast:
            indices = self.input_region(cell, self._boxes)
            self._forecast[cell] = self.camera.fractions(indices)
        return self._forecast[cell]

    def action(self, start, end):
        length = sum(abs(a - b) for a, b in zip(start, end)) * self.nav.step_m
        # A* on this obstacle-free rectangular lattice has Manhattan length.
        # The stabilized camera never pays a body-yaw penalty.
        travel = self.timing.passage(length, 0, 0)
        return Action(end, self.timing.sample_cost(travel))

    def _options(self, cell, remaining, branch=()):
        candidates = []
        for dx, dy, _ in DIRECTIONS:
            for n in (1, 2):
                dest = (cell[0] + n * dx, cell[1] + n * dy)
                if dest not in self.nav.cells or dest in self.visited or dest in branch:
                    continue
                move = self.action(cell, dest)
                if move.seconds <= remaining + 1e-9:
                    candidates.append(move)
        return candidates

    def _uct(self, options, remaining, value):
        # Open-loop UCT. Forecast diminishing returns, never future model outcomes.
        root = Node()
        iterations, depth = 24, 3
        for _ in range(iterations):
            node = root
            chain = [node]
            branch = []
            extra = np.zeros_like(value)
            elapsed = gain = 0.0
            choices = options
            rollout = False
            for level in range(depth):
                if level:
                    choices = self._options(branch[-1], remaining - elapsed, branch)
                if not choices:
                    break
                if rollout:
                    action = self.rng.choice(choices)
                else:
                    new = [a for a in choices if a not in node.children]
                    if new:
                        action = self.rng.choice(new)
                        node.children[action] = Node()
                        rollout = True
                    else:

                        def bound(a):
                            child = node.children[a]
                            return child.total / child.visits + 0.75 * sqrt(
                                log(node.visits) / child.visits
                            )

                        action = max(choices, key=bound)
                    node = node.children[action]
                    chain.append(node)
                branch.append(action.goal)
                elapsed += action.seconds
                area = self._area(action.goal)
                gain += float(area @ (value / (1 + extra)))
                extra += area
            for node in chain:
                node.visits += 1
                node.total += gain / elapsed
        best = max(
            root.children,
            key=lambda a: (
                root.children[a].visits,
                root.children[a].total / root.children[a].visits,
            ),
        )
        count = root.children[best].visits
        return (
            best,
            f"UCT chose a frontier after {iterations} forecasts up to {depth} moves deep ({count} visits).",
        )

    def choose(self, current, remaining):
        """Return actual A* path, time until capture and a concise decision trace."""
        if self.strategy == "grid":
            while (
                self.index < len(self.route) and self.route[self.index] in self.visited
            ):
                self.index += 1
            if self.index == len(self.route):
                return (), 0.0, "The fixed sweep is complete."
            move = self.action(current, self.route[self.index])
            reason = "Follow the fixed serpentine sweep, with spacing set by the camera footprint."
        else:
            options = self._options(current, remaining)
            if not options:
                # An enclosed pocket can still reach a fresh frontier over inspected cells.
                fresh = self.nav.cells.difference(self.visited)
                if not fresh:
                    return (), 0.0, "Every reachable viewpoint has been sampled."

                def rank(p):
                    return abs(p[0] - current[0]) + abs(p[1] - current[1]), p

                move = self.action(current, min(fresh, key=rank))
                reason = (
                    "Avoid a short loop by routing to the nearest unsampled waypoint."
                )
            else:
                risk = self.risk
                information = _entropy(0.2 + 0.6 * risk) - _entropy(0.2)
                value = (0.8 * risk + 0.3 * information + 0.04) / (1 + self.exposure)
                if self.strategy == "bayes":

                    def rate(action):
                        return float(value @ self._area(action.goal)) / action.seconds

                    move = max(options, key=rate)
                    reason = "Maximize expected detection, information and new coverage per second."
                else:
                    move, reason = self._uct(options, remaining, value)

        if move.seconds > remaining + 1e-9:
            return (
                (),
                0.0,
                "No further planned observation and delivery fits the budget.",
            )
        path = self.nav.path(current, move.goal)
        return tuple(c for c, _ in path), move.seconds, reason
