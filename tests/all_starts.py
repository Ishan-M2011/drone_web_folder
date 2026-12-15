"""Exercise every start in Chrome as a simulator regression test on one layout."""

from itertools import product
from pathlib import Path
import argparse
import json
import math
from playwright.sync_api import sync_playwright, expect


def run(url, dest):
    poses, runs, issues = set(), [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        page.set_default_timeout(15000)
        page.on("pageerror", lambda e: issues.append(str(e)))
        page.goto(url.rstrip("/") + "/#simulator")
        expect(page.locator("#source")).to_be_visible()
        for version, cell, head in product(("v1", "v2"), range(9), range(0, 360, 90)):
            flood = version == "v1"
            start = [cell % 3, cell // 3]
            for field, value in [
                ("variant", version),
                ("start", cell),
                ("heading", head),
            ]:
                page.locator("#" + field).select_option(str(value))
            with page.expect_response(lambda r: r.url.endswith("/api/compare")) as resp:
                page.locator("#compare").click()
            assert resp.value.ok
            run = resp.value.json()
            expect(page.locator("#compare")).to_be_enabled()
            cfg = run["config"]
            assert (cfg["variant"], cfg["start"], cfg["heading"], cfg["budget_s"]) == (
                version,
                start,
                head,
                90,
            )
            assert [f["strategy"] for f in run["flights"]] == ["grid", "greedy", "mcts"]
            first = set()
            for f in run["flights"]:
                metrics = f["metrics"]
                assert metrics["elapsed_s"] == 90 and not metrics["invalid_views"]
                assert metrics["timeout"] == metrics["miss"] == flood
                assert (
                    not metrics["false_alerts"] and metrics["first_correct_s"] is None
                )
                caps = [e for e in f["events"] if e["kind"] == "capture"]
                obs = [e for e in f["events"] if e["kind"] == "observation"]
                c = caps[0]
                assert (c["t"], c["x"], c["y"], c["heading"]) == (0, *start, head)
                first.add(c["frame_id"])
                assert len(obs) == metrics["delivered"]
                assert len(caps) == metrics["captures"]
                assert all(
                    o["winner"] == "normal"
                    and not o["streak"]
                    and not o["alert"]
                    and math.isclose(o["t"], o["capture_t"] + 0.25)
                    for o in obs
                )
                for key, field in [
                    ("first_visible_s", "visible"),
                    ("first_crop_s", "crop_visible"),
                ]:
                    assert metrics[key] == next(
                        (e["t"] for e in caps if e[field]), None
                    )
                runs.append(
                    dict(
                        run=run["id"],
                        version=version,
                        cell=start,
                        heading=head,
                        strategy=f["strategy"],
                        first_frame=c["frame_id"],
                        elapsed_s=metrics["elapsed_s"],
                        captures=len(caps),
                        delivered=len(obs),
                        first_visible_s=metrics["first_visible_s"],
                        first_crop_s=metrics["first_crop_s"],
                        miss=metrics["miss"],
                        timeout=metrics["timeout"],
                        false_alerts=metrics["false_alerts"],
                    )
                )
            assert len(first) == 1
            poses.update(first)
            expect(page.locator("#frameid")).to_have_text(next(iter(first)) + ".jpg")
            if head == 270:
                print(version, cell, len(runs), "flights checked", flush=True)
        browser.close()
    assert len(poses) == 72 and len(runs) == 216 and not issues, issues
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(
        json.dumps(
            dict(
                purpose="UI regression on one shared layout. Do not pool with study or baseline flights.",
                views=len(poses),
                runs=runs,
            ),
            indent=2,
        )
        + "\n"
    )
    print("Verified all 72 departures and 216 simulated flights")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8841")
    ap.add_argument("--output", type=Path, default=Path("exports/start-checks.json"))
    args = ap.parse_args()
    run(args.url, args.output)
