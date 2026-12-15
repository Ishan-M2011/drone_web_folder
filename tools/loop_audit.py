"""Exact original Map and planner instrument with separate counterfactuals, no archive writes."""

from collections import Counter
from pathlib import Path
import argparse
from flight_lab.core import model, pack, save
from flight_lab.engine import Flight
from flight_lab.settings import BASE, RunSpec
from flight_lab.navigation import turn_time
from flight_lab.planners import Move


def diagnose(start, heading, strategy, change):
    cfg = RunSpec(
        pack=pack().id, variant="v1", start=start, heading=heading, strategy=strategy
    )
    f = Flight(strategy, cfg, BASE, pack(), model())
    p = f.planner
    decisions = []
    if strategy != "grid":
        original = p.choose
        moves = p.moves
        visits = Counter()

        def turns(c, h):
            result = list(moves(c, h))
            for angle in p.nav.headings:
                if angle != h:
                    cost = p.timing.sample_cost(turn_time(h, angle, p.timing.yaw_rate))
                    result.append(
                        Move(
                            c, angle, ((c, angle),), (p.nav.footprint(c, angle),), cost
                        )
                    )
            return tuple(result)

        if change in ("turns", "turns+explore"):
            p.moves = turns
        if change == "neutral":

            def observe(c, h, s):
                p.belief.update(p.nav.footprint(c, h), 0.5)

            p.observe = observe

        def choose(c, h, t):
            visits[c] += 1
            opts = p.ranked(c, h, p.belief, t)
            available = set().union(*(a for _, m in opts for a in m.looks))
            unseen = p.nav.cells - p.belief.visits.keys()
            mass = sum(p.belief.mass.values()) + p.belief.absent
            assert abs(mass - 1) < 1e-8
            path, reason = original(c, h, t)
            if (
                change == "turns+explore"
                and opts
                and not unseen.intersection(available)
            ):
                # Once all immediately observable centers are exhausted, prefer new waypoints.
                new = [(u, m) for u, m in opts if not visits[m.dest]]
                if new:
                    _, m = max(new, key=lambda v: (1 / v[1].cost, v[0]))
                    path = m.path
            decisions.append(
                dict(
                    cell=c,
                    heading=h,
                    reachable_unseen=len(available & unseen),
                    unseen=len(unseen),
                    absent=p.belief.absent,
                    tracked_mass=mass,
                    chosen=path,
                    utilities=[
                        dict(
                            dest=m.dest,
                            path=m.path,
                            seconds=m.cost,
                            observed=sorted(set().union(*m.looks)),
                            value=u,
                        )
                        for u, m in opts
                    ],
                )
            )
            return path, reason

        p.choose = choose
    list(f.events)
    obs = [e for e in f.data["events"] if e["kind"] == "observation"]
    cells = [(e["x"], e["y"]) for e in obs]
    out = dict(
        strategy=strategy,
        start=start,
        heading=heading,
        change=change,
        sequence=cells,
        waypoints=len(set(cells)),
        covered_centers=len(f.covered),
        first=f.m["first_visible_s"],
        confirmed=f.m["first_correct_s"],
        repeats=len(cells) - len(set(cells)),
        empty_footprints=sum(not e["footprint"] for e in obs),
        blind_decisions=sum(
            bool(d["unseen"] and not d["reachable_unseen"]) for d in decisions
        ),
    )
    print({k: v for k, v in out.items() if k != "sequence"}, flush=True)
    return dict(**out, decisions=decisions)


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("output", type=Path)
    trials = [
        diagnose(start, h, p, change)
        for start, h in [((0, 0), 180), ((1, 1), 90)]
        for p in ["grid", "greedy", "mcts"]
        for change in (
            ["original", "neutral", "turns", "turns+explore"]
            if p == "greedy"
            else ["original"]
        )
    ]
    save(a.parse_args().output, trials)
