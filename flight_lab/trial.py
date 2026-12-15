"""Independent evaluation. Never send events, coverage, scores of correctness or hit times to a planner."""

from dataclasses import asdict
from time import perf_counter
from .geometry import camera
from .policy import Policy, Planner
from .world import prior, generate, obstacles, exposure, checks
from .engine import advance_streak
from .core import model, digest
from .navigation import turn_time

ALGORITHMS = ["grid", "greedy", "mcts", "greedy_history", "mcts_history"]


def execute(
    cfg,
    algorithm,
    mode="search",
    policy=Policy(),
    transfer=False,
    detail=True,
    detector=None,
    cache=None,
):
    if algorithm not in ALGORITHMS or mode not in {"search", "ai"}:
        raise ValueError("Unsupported trial")
    tic = perf_counter()
    (cell, yaw), events = generate(cfg, transfer)
    nav = cfg.nav()
    timing = cfg.timing()
    profile = cfg.camera
    planner = Planner(
        nav,
        timing,
        (int(profile["width"]), int(profile["height"])),
        cfg.seed,
        algorithm.split("_")[0],
        prior(cfg.n, algorithm.endswith("history")),
        policy,
    )
    metrics = [
        dict(
            **asdict(e),
            physical=None,
            crop=None,
            sufficient=None,
            predicted=None,
            confirmed=None,
            alert=None,
            person_box=None,
        )
        for e in events
    ]
    t = distance = 0.0
    prev = None
    streak = 0
    seen = set()
    cropped = set()
    positions = set()
    trace = []
    alerts = []
    exposures = 0
    grid_area = (4 * cfg.n) ** 2
    reason = "Matched starting pose"
    planning = processing = 0.0
    total_looks = 0
    while t < cfg.budget - 1e-8:
        positions.add(cell)
        cam = camera(cfg, cell, yaw)
        key = (cell, yaw)
        if cache is not None and key in cache:
            blocks, full, center = cache[key]
        else:
            blocks = obstacles(cfg, cam)
            full, center = exposure(cfg, cam, blocks)
            if cache is not None:
                cache[key] = blocks, full, center
        new = full - seen
        seen.update(full)
        cropped.update(center)
        exposures += len(full)
        obs = checks(cfg, cam, events, t, blocks)
        for ob in obs:
            m = metrics[ob["id"]]
            for name in ("physical", "crop", "sufficient"):
                if ob[name] and m[name] is None:
                    m[name] = round(t, 6)
        total_looks += 1
        sample = dict(
            t=round(t, 6),
            position=cell,
            yaw=yaw,
            meters=round(distance, 4),
            coverage=round(len(seen) / grid_area, 7),
            crop_area=round(len(cropped) / grid_area, 7),
            truth=obs,
        )
        if detail:
            sample.update(
                reason=reason,
                footprint=cam.polygon(),
                input=cam.polygon(True),
                new=sorted(new),
                heat=planner.heat(),
                p_none=planner.absent,
            )
        ready = t + cfg.delay()
        delivered = ready <= cfg.budget
        sample["ready"] = round(ready, 6) if delivered else None
        q = 0.0  # counterfactual all-negative path. Evaluate first sufficient exposure after the fact.
        if mode == "ai":
            from .render import render

            img = render(cfg, events, cell, yaw, sample["t"])
            begin = perf_counter()
            pred = model().predict(img)
            boxes = detector.predict(img) if detector is not None else None
            elapsed = (perf_counter() - begin) * 1000
            processing += elapsed
            scores = pred["scores"]
            winner = max(scores, key=scores.get)
            q = 1 - scores["normal"]
            if delivered:
                prev, streak, confirm = advance_streak(prev, streak, scores)
                for ob in obs:
                    m = metrics[ob["id"]]
                    if (
                        ob["physical"]
                        and winner == m["label"]
                        and m["predicted"] is None
                    ):
                        m["predicted"] = round(ready, 6)
                    if boxes and ob["physical"] and m["label"] == "person":
                        x, y, _ = cam.project(m["x"], m["y"])
                        if (
                            any(
                                a <= x <= c and b <= y <= d
                                for a, b, c, d in (
                                    v["box"] for v in boxes["detections"]
                                )
                            )
                            and m["person_box"] is None
                        ):
                            m["person_box"] = round(ready, 6)
                if confirm:
                    candidates = [
                        metrics[v["id"]]
                        for v in obs
                        if v["physical"] and metrics[v["id"]]["label"] == winner
                    ]
                    fresh = [m for m in candidates if m["alert"] is None]
                    m = next(iter(fresh or candidates), None)
                    arrival = round(ready + profile["radio"], 6)
                    sent = arrival <= cfg.budget
                    status = (
                        "late"
                        if not sent
                        else "false"
                        if m is None
                        else "duplicate"
                        if not fresh
                        else "correct"
                    )
                    alerts.append(
                        dict(
                            capture=sample["t"],
                            confirmed=sample["ready"],
                            delivery=arrival if sent else None,
                            label=winner,
                            score=scores[winner],
                            status=status,
                            location="Scene only",
                            id=m["id"] if m else None,
                        )
                    )
                    if m and m["confirmed"] is None:
                        m["confirmed"] = sample["ready"]
                    if sent and fresh:
                        m["alert"] = arrival
            sample.update(
                scores=scores,
                winner=winner,
                streak=streak,
                processing_ms=elapsed,
                forward_ms=pred["inference_ms"],
                input_hash=digest(pred["input"].tobytes()),
                boxes=boxes["detections"] if boxes else None,
            )
        trace.append(sample)
        if not delivered:
            break
        start = perf_counter()
        planner.observe(cell, yaw, q)
        if detail:
            sample.update(updated=planner.heat(), updated_none=planner.absent)
        step, reason = planner.choose(cell, yaw, cfg.budget - ready + cfg.delay())
        planning += 1000 * (perf_counter() - start)
        if step is None:
            break
        goal, h = step
        turn = turn_time(yaw, h, timing.yaw_rate)
        leg = 0 if cell == goal else nav.step_m
        travel = timing.passage(leg, yaw, h) if leg else turn
        if t + cfg.delay() + travel >= cfg.budget:
            if leg:
                distance += timing.distance_at(leg, max(0, cfg.budget - ready - turn))
            break
        t += max(timing.sample, cfg.delay() + travel)
        distance += leg
        cell, yaw = goal, h
    outcome = "sufficient" if mode == "search" else "alert"
    times = [m[outcome] for m in metrics if m[outcome] is not None]
    for m in metrics:
        m["miss"] = m[outcome] is None
    false = sum(a["status"] == "false" for a in alerts)
    return dict(
        algorithm=algorithm,
        mode=mode,
        transfer=transfer,
        config=cfg.model_dump(mode="json"),
        policy=asdict(policy),
        start=0.0,
        elapsed=cfg.budget,
        first=min(times, default=None),
        found=len(times),
        total=len(events),
        timeout=bool(events) and len(times) < len(events),
        events=metrics,
        false=false,
        alerts=alerts,
        meters=round(distance, 4),
        waypoints=len(positions),
        captures=total_looks,
        coverage=len(seen) / grid_area,
        crop_coverage=len(cropped) / grid_area,
        repeat=(1 - len(seen) / exposures if exposures else None),
        breaks=planner.guards,
        processing_ms=processing,
        planning_ms=planning,
        wall_ms=1000 * (perf_counter() - tic),
        samples=trace,
    )
