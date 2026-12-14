"""Search policies. Inputs are navigation, clock, pose, delivered scores and planning seed."""

from __future__ import annotations

import math
import random
from collections import Counter
from dataclasses import dataclass, field

from .navigation import turn_time

HIT, FALSE_POSITIVE = 0.85, 0.15


class Belief:
    def __init__(self, cells):
        # One hypothetical incident or none. No geographic hot spots.
        self.mass = {cell: 0.75 / len(cells) for cell in cells}
        self.absent = 0.25
        self.visits = Counter()

    def copy(self):
        other = object.__new__(Belief)
        other.mass, other.absent, other.visits = self.mass.copy(), self.absent, self.visits.copy()
        return other

    def update(self, region, q):
        inside = q * HIT + (1 - q) * (1 - HIT)
        outside = q * FALSE_POSITIVE + (1 - q) * (1 - FALSE_POSITIVE)
        z = outside + (inside - outside) * sum(self.mass[p] for p in region)
        for p in self.mass:
            self.mass[p] *= (inside if p in region else outside) / z
        self.absent *= outside / z
        self.visits.update(region)

    def benefit(self, region):
        # Diminishing marginal value of repeated looks at a ground cell.
        return HIT * sum(self.mass[p] / (1 + self.visits[p]) for p in region)


@dataclass(frozen=True)
class Move:
    dest: tuple
    yaw: int
    path: tuple
    looks: tuple
    cost: float


class Grid:
    def __init__(self, nav, overlap):
        self.nav = nav
        # Ground swath at the optical-axis intersection, cross-track width.
        width = (
            2
            * (nav.altitude + nav.offsets[2])
            * math.tan(math.radians(nav.hfov) / 2)
            / math.sin(math.radians(nav.tilt))
        )
        self.stride = max(1, math.floor(width * (1 - overlap) / nav.step_m))
        rows = sorted({p[1] for p in nav.cells})
        lanes = rows[:: self.stride]
        if lanes[-1] != rows[-1]:
            lanes.append(rows[-1])
        self.route = [
            p
            for i, y in enumerate(lanes)
            for p in sorted((p for p in nav.cells if p[1] == y), reverse=bool(i % 2))
        ]
        self.index = 0

    def observe(self, *args):
        pass

    def choose(self, cell, heading, remaining):
        for _ in self.route:
            dest = self.route[self.index % len(self.route)]
            self.index += 1
            path = self.nav.path(cell, dest)
            if path:
                return (
                    path,
                    f"Row sweep to {dest}. Lane spacing {self.stride} grid cell(s), set by footprint and overlap.",
                )
        h = self.nav.headings[(self.nav.headings.index(heading) + 1) % len(self.nav.headings)]
        return ((cell, h),), "Hold this cell and scan the next supported heading."


@dataclass
class Node:
    visits: int = 0
    total: float = 0.0
    children: dict = field(default_factory=dict)


class Adaptive:
    def __init__(self, nav, timing, strategy, seed, iterations, depth):
        self.nav, self.timing, self.strategy = nav, timing, strategy
        self.rng = random.Random(seed)
        self.iterations, self.depth = iterations, depth
        self.belief = Belief(nav.cells)
        self.cache = {}

    def observe(self, cell, heading, scores):
        self.belief.update(self.nav.footprint(cell, heading), 1 - scores["normal"])

    def moves(self, cell, heading):
        key = cell, heading
        if key not in self.cache:
            options = []
            for dest in sorted(self.nav.cells):
                if dest == cell:
                    continue
                path = self.nav.path(cell, dest)
                if path:
                    options.append(
                        Move(
                            dest,
                            path[-1][1],
                            path,
                            tuple(self.nav.footprint(p, h) for p, h in path),
                            self.timing.path_cost(self.nav, path, heading),
                        )
                    )
            if not options:
                for h in self.nav.headings:
                    if h != heading:
                        cost = self.timing.sample_cost(turn_time(heading, h, self.timing.yaw_rate))
                        options.append(
                            Move(cell, h, ((cell, h),), (self.nav.footprint(cell, h),), cost)
                        )
            self.cache[key] = tuple(options)
        return self.cache[key]

    def ranked(self, cell, heading, belief, remaining):
        candidates = []
        for m in self.moves(cell, heading):
            if m.cost > remaining + 1e-9:
                continue
            area = frozenset().union(*m.looks)
            utility = belief.benefit(area) / m.cost
            candidates.append((utility, m))
        candidates.sort(key=lambda entry: -entry[0])
        return candidates

    def forecast(self, belief, move):
        reward = 0.0
        for region in move.looks:
            reward += belief.benefit(region)
            mass = sum(belief.mass[p] for p in region)
            positive = self.rng.random() < FALSE_POSITIVE + (HIT - FALSE_POSITIVE) * mass
            belief.update(region, float(positive))
        return reward

    def choose(self, cell, heading, remaining):
        options = self.ranked(cell, heading, self.belief, remaining)
        if not options:
            return (), "Budget cannot accommodate another sampled destination."
        best, move = options[0]
        if self.strategy == "greedy":
            return move.path, (
                f"Highest expected detection benefit per second: {best:.4f}. "
                f"Destination {move.dest}, heading {move.yaw}°, estimated {move.cost:.2f} s."
            )
        root = Node()
        # Open-loop UCT tree. Only hypothetical observations are sampled in the tree.
        for _ in range(self.iterations):
            node, belief = root, self.belief.copy()
            chain = [node]
            p, h = cell, heading
            elapsed, reward = 0.0, 0.0
            rollout = False
            for depth in range(self.depth):
                ranked = options if depth == 0 else self.ranked(p, h, belief, remaining - elapsed)
                shortlist = [m for _, m in ranked[:6]]
                if not shortlist:
                    break
                if rollout:
                    move = self.rng.choice(shortlist[:3])
                else:
                    untried = [m for m in shortlist if m not in node.children]
                    if untried:
                        move = self.rng.choice(untried)
                        node.children[move] = Node()
                        rollout = True
                    else:

                        def uct(m):
                            child = node.children[m]
                            return child.total / child.visits + 0.25 * math.sqrt(
                                math.log(max(2, node.visits)) / child.visits
                            )

                        move = max(shortlist, key=uct)
                    node = node.children[move]
                    chain.append(node)
                reward += self.forecast(belief, move)
                elapsed += move.cost
                p, h = move.dest, move.yaw
            value = reward / max(0.05, elapsed)
            for n in chain:
                n.total += value
                n.visits += 1
        move, winner = max(
            root.children.items(), key=lambda e: (e[1].visits, e[1].total / e[1].visits)
        )
        return move.path, (
            f"UCT selected {move.dest} at {move.yaw}° after {self.iterations} simulations "
            f"of up to {self.depth} moves. {winner.visits} visits, "
            f"mean forecast benefit/s {winner.total / winner.visits:.4f}."
        )
