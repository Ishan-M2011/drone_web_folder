"""Planner code only sees public geometry, prior, own state and delivered observations."""

from collections import Counter
from dataclasses import dataclass
from math import log, sqrt
from functools import lru_cache
from random import Random
from .geometry import Camera
from .navigation import DIRECTIONS, turn_time


@dataclass(frozen=True)
class Choice:
    cell: tuple
    heading: int
    region: tuple
    seconds: float


@lru_cache(maxsize=12000)
def footprint(nav, width, height, c, h):
    """Cell centers predicted in the classifier crop. Actual occlusion is unknown."""
    cam = Camera(nav, c, h, width, height)
    n = round(sqrt(len(nav.cells)))
    (x0, x1), (y0, y1) = cam.limits(n, 1)
    result = []
    for y in range(y0, y1):
        for x in range(x0, x1):
            a, b, _ = cam.project(x * nav.step_m, y * nav.step_m)
            if cam.left <= a < cam.right and 0 <= b < height:
                result.append((x, y))
    return tuple(result)


@lru_cache(maxsize=10000)
def options(nav, timing, width, height, c, h):
    a = []
    for dx, dy, yaw in DIRECTIONS:
        dest = (c[0] + dx, c[1] + dy)
        for goal in (dest, c):
            if goal not in nav.cells or goal == c and yaw == h:
                continue
            dt = (
                timing.passage(nav.step_m, h, yaw)
                if goal != c
                else turn_time(h, yaw, timing.yaw_rate)
            )
            a.append(
                Choice(
                    goal,
                    yaw,
                    footprint(nav, width, height, goal, yaw),
                    timing.sample_cost(dt),
                )
            )
    return tuple(a)


@dataclass(frozen=True)
class Policy:
    hit: float = 0.75
    false: float = 0.1
    iterations: int = 20
    depth: int = 3


def entropy(p):
    return -p * log(max(p, 1e-15)) - (1 - p) * log(max(1 - p, 1e-15))


class Planner:
    def __init__(self, nav, timing, size, seed, strategy, prior, policy):
        self.nav, self.timing, self.size = nav, timing, size
        self.strategy, self.policy, self.rng = strategy, policy, Random(seed)
        self.mass = {c: v * 0.75 for c, v in prior.items()}
        self.absent = 0.25
        self.n = round(sqrt(len(nav.cells)))
        self.looks = Counter()
        self.visits = Counter()
        self.poses = Counter()
        self.recent = []
        self.route = [
            (x, y)
            for y in range(self.n)
            for x in (range(self.n) if y % 2 == 0 else reversed(range(self.n)))
        ]
        self.index = 0
        self.guards = 0

    def observe(self, cell, h, q):
        # No pilot path, hidden placement, per-cell annotation or simulated visibility enters here.
        region = footprint(self.nav, *self.size, cell, h)
        self.visits[cell] += 1
        self.poses[cell, h] += 1
        self.recent = (self.recent + [(cell, h)])[-6:]
        self.looks.update(region)
        hit, fp = self.policy.hit, self.policy.false
        if q is None or not region:
            return
        inside = q * hit + (1 - q) * (1 - hit)
        outside = q * fp + (1 - q) * (1 - fp)
        ratio = inside / outside
        # Discount repeated, correlated evidence from the identical pose.
        ratio = ratio ** (1 / self.poses[cell, h])
        norm = 1 + (ratio - 1) * sum(self.mass[p] for p in region)
        for p in region:
            self.mass[p] *= ratio
        for p in self.mass:
            self.mass[p] /= norm
        self.absent /= norm

    def heat(self):
        return [
            round(self.mass[x, y], 10) for y in range(self.n) for x in range(self.n)
        ]

    def choose(self, c, h, remaining):
        if self.strategy == "grid":
            while self.route[self.index] == c:
                self.index = (self.index + 1) % len(self.route)
            target = self.route[self.index]
            return self.nav.path(c, target)[
                0
            ], f"Sweep row {target[1] + 1} toward {target}. Skip no lanes."
        root = options(self.nav, self.timing, *self.size, c, h)
        allowed = [a for a in root if a.seconds <= remaining + 1e-8]
        if not allowed:
            return None, "No new observation fits the remaining time."
        moves = [a for a in allowed if (a.cell, a.heading) not in self.recent]
        cyclic = len(set(self.recent)) < len(self.recent)
        if cyclic or not any(any(self.looks[p] == 0 for p in a.region) for a in moves):
            unseen = [p for p in self.route if self.visits[p] == 0]
            if unseen:
                target = min(
                    unseen,
                    key=lambda p: (
                        abs(p[0] - c[0]) + abs(p[1] - c[1]),
                        -self.mass[p],
                        p,
                    ),
                )
                step = self.nav.path(c, target)[0]
                if any((a.cell, a.heading) == step for a in allowed):
                    self.guards += 1
                    return (
                        step,
                        f"Break a repeat or empty view. A* toward unvisited waypoint {target}.",
                    )
        moves = moves or allowed
        hit, fp = self.policy.hit, self.policy.false

        # Expected detector benefit and mutual information of a binary observation.
        def reward(a, extra):
            mass = sum(
                self.mass[p] / (1 + self.looks[p] + extra.get(p, 0)) for p in a.region
            )
            info = (
                entropy(fp + (hit - fp) * mass)
                - mass * entropy(hit)
                - (1 - mass) * entropy(fp)
            )
            return (hit * mass + 0.3 * max(0, info)) / (
                1 + self.poses[a.cell, a.heading]
            )

        if self.strategy == "greedy":
            a = max(moves, key=lambda x: reward(x, {}) / x.seconds)
            reason = f"Highest expected detection and information gain per second ({reward(a, {}) / a.seconds:.5f}). {sum(not self.looks[p] for p in a.region)} new centers."
        else:
            stats = {}
            for _ in range(self.policy.iterations):
                path = ()
                gain = spent = 0.0
                extra = {}
                rollout = False
                state = c, h
                chain = []
                for depth in range(self.policy.depth):
                    candidates = (
                        moves
                        if depth == 0
                        else [
                            a
                            for a in options(self.nav, self.timing, *self.size, *state)
                            if a.seconds + spent <= remaining + 1e-8 and a not in path
                        ]
                    )
                    if not candidates:
                        break
                    if rollout:
                        a = self.rng.choice(candidates)
                    else:
                        children = stats.setdefault(path, {})
                        unexplored = [a for a in candidates if a not in children]
                        if unexplored:
                            a = self.rng.choice(unexplored)
                            children[a] = [0, 0.0]
                            rollout = True
                        else:
                            total = log(1 + sum(row[0] for row in children.values()))

                            def uct(x):
                                n, s = children[x]
                                return s / n + 0.55 * sqrt(total / n)

                            a = max(candidates, key=uct)
                        chain.append(children[a])
                    path += (a,)
                    state = a.cell, a.heading
                    spent += a.seconds
                    gain += reward(a, extra)
                    for p in a.region:
                        extra[p] = extra.get(p, 0) + 1
                for row in chain:
                    row[0] += 1
                    row[1] += self.n**2 * gain / max(0.01, spent)
            a = max(
                stats[()],
                key=lambda x: (stats[()][x][0], stats[()][x][1] / stats[()][x][0]),
            )
            reason = f"UCT explored {self.policy.iterations} continuations up to depth {self.policy.depth}. This action received {stats[()][a][0]} visits."
        step = (a.cell, a.heading) if a.cell == c else self.nav.path(c, a.cell)[0]
        return step, reason
