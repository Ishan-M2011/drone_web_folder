"""Exercise the research experience on devices, plus an intentionally transient read failure."""

import argparse
import json
import hashlib
import io
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright, expect

PAGES = {
    "overview": "#overviewMap",
    "flight": ".capture",
    "compare": ".capture",
    "prototype": "#cal",
    "dashboard": "#groups",
    "lab": "#probe",
    "tools": ".resources",
    "patrol": "video",
    "methods": "[data-tolerance]",
}


def run(base, out, smoke):
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel="chrome", headless=True, args=["--disable-gpu"]
        )
        page = browser.new_page()
        page.set_default_timeout(60_000 if smoke else 30_000)
        if smoke:
            page.set_default_navigation_timeout(120_000)
        problems = []
        page.on("pageerror", lambda err: problems.append(str(err)))
        page.on(
            "response",
            lambda r: problems.append((r.status, r.url))
            if r.status >= 400 and r.status != 429
            else None,
        )
        loc = page.locator

        def go(k, sel=None):
            page.goto(base + "/#" + k, wait_until="domcontentloaded")
            # Render can exceed Playwright's five-second assertion default.
            expect(loc(sel or PAGES[k]).first).to_be_visible(
                timeout=60_000 if smoke else 5_000
            )

        for w in [1320, 390] if not smoke else [1320]:
            page.set_viewport_size({"width": w, "height": 890})
            for key in PAGES:
                if smoke and key in ("flight", "methods", "prototype", "tools"):
                    continue
                go(key)
                page.wait_for_timeout(180)
                if key == "lab":
                    loc("#probe").evaluate("(el)=>el.decode()")
                if key == "compare":
                    expect(loc(".cockpit")).to_have_count(3)
                print(w, key, flush=True)
                page.screenshot(path=out / f"{key}-{w}.png")
                if page.evaluate("document.documentElement.scrollWidth>innerWidth"):
                    problems.append(
                        (
                            "overflow",
                            w,
                            key,
                            page.evaluate(
                                "Array.from(document.querySelectorAll('body *')).filter(e=>e.getBoundingClientRect().right>innerWidth+3).map(e=>[e.className,e.tagName]).slice(0,6)"
                            ),
                        )
                    )
        if smoke:
            assert not problems, problems
            browser.close()
            return
        page.set_viewport_size({"width": 1240, "height": 900})
        go("compare")
        # Reproduce the first callback arriving with a timestamp earlier than the click.
        page.evaluate(
            "()=>{const original=window.requestAnimationFrame;window.requestAnimationFrame=fn=>{window.requestAnimationFrame=original;return original.call(window,t=>fn(t-200))}}"
        )
        loc("#play").click()
        page.wait_for_timeout(140)
        loc("#play").click()

        def seek(t):
            loc("#position").evaluate(
                "(e,v)=>{e.value=v;e.dispatchEvent(new Event('input'))}", t
            )

        def export(button):
            with page.expect_download() as download:
                loc(button).click()
            return json.loads(download.value.path().read_text())

        seek(90)
        expect(loc("#reveal")).to_be_enabled()
        loc("#reveal").click()
        expect(loc("#after")).to_contain_text("#1")
        x = export("#saveRun")
        assert len(x["routes"]) == 3 and x["research"] and x["protocol"]
        seek(0)
        expect(loc("#reveal")).to_be_disabled()
        for _ in range(2):
            loc("#go").click()
            expect(loc(".cockpit")).to_have_count(3)
            loc("#play").click()
            y = export("#saveRun")

            def route(v):
                return [
                    [(a["position"], a["yaw"], a["t"]) for a in r["samples"]]
                    for r in v["routes"]
                ]

            assert route(x) == route(y)
        loc("#metric").select_option("ai")
        loc("#go").click()
        expect(loc(".capture")).to_have_count(3)
        loc("#play").click()
        seek(1)
        loc(".capture").first.click()
        expect(loc("dialog img")).to_have_count(2)
        page.keyboard.press("Escape")
        ai = export("#saveRun")
        first = ai["routes"][0]["samples"][0]
        r = page.request.post(
            base + "/api/v2/image",
            data={
                "config": ai["config"],
                "position": first["position"],
                "yaw": first["yaw"],
                "t": first["t"],
            },
        )
        assert (
            hashlib.sha256(Image.open(io.BytesIO(r.body())).tobytes()).hexdigest()
            == first["input_hash"]
        )
        seek(0)
        expect(loc(".prediction-text").first).to_contain_text("Awaiting")
        assert (
            page.request.post(base + "/api/v2/run", data={"config": {"seed": 1}}).status
            == 422
        )
        assert (
            page.request.post(
                base + "/api/v2/run", data={"mode": "ai", "historical": True}
            ).status
            == 422
        )
        go("compare/alarm", "#phone")
        expect(loc("#phone")).to_contain_text("Delivered 69.11 s")
        seek(90)
        expect(loc("#phone")).to_contain_text("false")
        loc("#metric").select_option("search")
        loc("#cohort").select_option("transfer")
        loc("#prior").select_option("history")
        loc("#go").click()
        expect(loc(".capture")).to_have_count(3)
        assert export("#saveRun")["transfer"]
        go("prototype")
        loc("#val-delay").fill("0.85")
        loc("#type-delay").select_option("estimated")
        loc("#cal button").click()
        expect(loc("#saved")).to_contain_text("Saved.")
        profile = export("#export")
        loc("#restore").click()
        loc("#file").set_input_files(
            {
                "name": "test.json",
                "mimeType": "application/json",
                "buffer": json.dumps(profile).encode(),
            }
        )
        expect(loc("#saved")).to_contain_text("imported")
        go("flight")
        loc("#mode").select_option("explore")
        loc("#profile").select_option("custom")
        loc("#prior").select_option("history")
        loc('[name="target"]').select_option("mixed")
        loc('[name="count"]').fill("3")
        loc('[name="spacing"]').fill("10")
        loc("#go").click()
        expect(loc(".capture")).to_have_count(1)
        trial = export("#saveRun")
        assert (
            trial["routes"][0]["algorithm"] == "greedy_history"
            and trial["routes"][0]["total"] == 3
        )
        assert trial["routes"][0]["samples"][0]["ready"] == 0.93
        go("dashboard")
        for k in ["transfer", "hazard", "uniform"]:
            loc('[data-group="' + k + '"]').click()
            expect(loc("#compareStats table").first).to_be_visible()
        go("lab")
        loc("#label").select_option("fire")
        loc("#altitude").select_option("36")
        loc("#probe").evaluate("el=>el.decode()")
        go("patrol/3", "video")
        expect(loc("#input")).to_be_visible()
        seek(2)
        expect(loc("#total")).to_have_text("1 alert")
        expect(loc("#winner")).to_contain_text("Flood")
        seek(0)
        expect(loc("#winner")).to_have_text("Pending")
        expect(loc("#total")).to_have_text("0 alerts")
        loc("#play").click()
        expect(loc("#winner")).not_to_have_text("Pending")
        loc("#finish").click()
        expect(loc("#disclosure")).to_contain_text("blinded AI visual review")
        assert export("#exportPatrol")["flights"][0]["events"][0]["alert"] == 1.25
        go("patrol/5", "#edit")
        expect(loc("#edit")).to_contain_text("Edit 1")
        seek(21.8)
        loc("#play").click()
        expect(loc("#edit")).to_contain_text("Edit 2")
        expect(loc("#total")).to_have_text("0 alerts")
        loc("#finish").click()
        expect(loc("#disclosure")).to_contain_text("missed")
        assert len(export("#exportPatrol")["flights"]) == 7
        go("tools")
        for link in loc('a[download], a[href^="/api/v2/document/"]').all():
            u = link.get_attribute("href")
            res = page.request.get(base + u, headers={"Range": "bytes=0-125"})
            assert res.status in (200, 206), (u, res.status)
        hits = []

        def once(route):
            hits.append(1)
            if len(hits) == 1:
                route.fulfill(status=429, headers={"Retry-After": "1"})
            else:
                route.continue_()

        page.route("**/api/study", once)
        go("review", "#blind")
        assert len(hits) == 2, hits
        assert not problems, problems
        browser.close()
        print("Research browser checks passed")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("url")
    p.add_argument("output", type=Path)
    p.add_argument("--smoke", action="store_true")
    a = p.parse_args()
    run(a.url.rstrip("/"), a.output, a.smoke)
