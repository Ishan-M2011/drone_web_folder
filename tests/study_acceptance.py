"""Check the read-only AI results page. This test never submits any marks or starts inference."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect


def read(p):
    return json.loads(p.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fixture():
    """Use simulated UI data and demo clips to test missing and uncertain events."""
    traces = [
        read(Path("build") / k / "trace.json") for k in ("normal", "flooded_areas")
    ]
    source = "blinded AI visual review"
    evidence, flights = {}, []
    for i, t in enumerate(traces):
        key = t["clip"]["id"]
        t["clip"]["label"] = key
        evidence[key] = {
            k: dict(
                rationale="UI test",
                uncertainty_reason="Ambiguous fixture",
                frames_reviewed=t["clip"]["frames"],
                native_checks="Test-only example",
            )
            for k in ("original", "crop")
        }
        for sample in t["samples"]:
            sample.update(
                original_visibility="visible" if i else "absent",
                crop_visibility="uncertain" if i else "absent",
            )
        end = t["clip"]["frames"] - 1
        for a in t["alerts"]:
            a.update(correct=True, early=False, wrong_class=False)
        seen = [dict(first_frame=0, last_frame=end, first_s=0, last_s=end / 24)]
        flights.append(
            dict(
                id=key,
                label=key,
                miss=False,
                alert_count=i,
                original_status="visible" if i else "never visible",
                crop_status="uncertain" if i else "never visible",
                original_intervals=seen if i else [],
                crop_intervals=[],
                uncertain_intervals={"crop": seen} if i else {},
                A=0 if i else None,
                B=None,
                C=1.25 if i else None,
                crop_delay_s=None,
                confirmation_delay_s=None,
                total_delay_s=1.25 if i else None,
            )
        )
    sub = dict(annotation_source=source, seal=dict(evidence=evidence))
    return dict(
        annotation_source=source,
        review_sha256=sha(json.dumps(sub).encode()),
        review=sub,
        scoring_started_utc="Example only",
        locked_utc="Fixture",
        scoring_wall_ms=20,
        traces=traces,
        results=dict(
            flights=flights,
            correctly_alerted_flights=1,
            flood_flights=1,
            misses=0,
            confirmed_alerts=1,
            correct_alerts=1,
            normal_false_alerts=0,
            normal_minutes=22 / 60,
            normal_false_alerts_per_minute=0,
            visible_crop_misses=0,
            never_in_crop_misses=0,
            uncertain_crop_misses=0,
        ),
    )


def run(base, output, simulation):
    output.mkdir(exist_ok=True, parents=True)
    target = fixture() if simulation else read(Path("build/study-results.json"))
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", headless=True)
        page = b.new_page(viewport={"width": 1366, "height": 936})
        page.set_default_timeout(12000)
        problems, requests = [], []
        page.on("request", lambda r: requests.append((r.method, r.url)))
        page.on("pageerror", lambda e: problems.append(str(e)))
        if simulation:
            page.route("**/api/study/results", lambda r: r.fulfill(json=target))
            page.route(
                "**/api/study/marks",
                lambda r: r.fulfill(
                    body=json.dumps(target["review"]), content_type="application/json"
                ),
            )
        page.goto(base + "/#methods")
        link = page.locator('a[href="#results"]')
        expect(link).to_be_visible()
        assert not any("/api/study/" in url for _, url in requests)
        link.click()
        expect(page.locator("#reviewType")).to_have_text("blinded AI visual review")
        expect(page.locator("#studyExport")).to_be_enabled()
        expect(page.locator("#timings tbody tr")).to_have_count(2)
        for i, row in enumerate(target["results"]["flights"]):
            cells = (
                page.locator("#timings tbody tr")
                .nth(i)
                .locator("td")
                .all_text_contents()[1:]
            )
            for text, k in zip(
                cells,
                [
                    "A",
                    "B",
                    "C",
                    "crop_delay_s",
                    "confirmation_delay_s",
                    "total_delay_s",
                ],
                strict=True,
            ):
                assert text == ("—" if row[k] is None else f"{row[k]:.3f} s"), (text, k)
        for button, name in [
            ("#studyExport", "study-results.json"),
            ("#saveReview", "blind-review.json"),
            ("#studyCsv", "study-samples.csv"),
        ]:
            with page.expect_download() as downloaded:
                page.locator(button).click()
            assert downloaded.value.suggested_filename == name
            downloaded.value.save_as(output / name)
        assert (
            sha((output / "blind-review.json").read_bytes()) == target["review_sha256"]
        )
        assert read(output / "blind-review.json") == target["review"]
        downloaded = read(output / "study-results.json")
        wall = downloaded.pop("wall_clock")
        assert all(t >= 0 for t in wall.values()) and downloaded == target
        with (output / "study-samples.csv").open() as inp:
            samples = list(csv.DictReader(inp))
        source = [s for t in target["traces"] for s in t["samples"]]
        for a, s in zip(samples, source, strict=True):
            assert a["annotation_source"] == target["annotation_source"]
            assert a["review_sha256"] == target["review_sha256"]
            assert (
                int(a["frame"]) == s["frame"]
                and float(a["capture_s"]) == s["capture_s"]
            )
            assert float(a["available_s"]) == s["available_s"]
            assert a["winner"] == s["winner"]
            assert all(float(a[k]) == v for k, v in s["scores"].items())
            assert (float(a["delivered_s"]) if a["delivered_s"] else None) == (
                s["alert"]["delivered_s"] if s["alert"] else None
            )
        if simulation:
            expect(page.locator("body")).to_contain_text("Ambiguous fixture")
        else:
            assert len(samples) == 120
        page.screenshot(path=output / "study.png", full_page=True)
        for btn in page.locator(".examples [data-inspect]").all():
            idx = int(btn.get_attribute("data-inspect"))
            key = btn.get_attribute("data-clip-id")
            clip = next(t["clip"] for t in target["traces"] if t["clip"]["id"] == key)
            btn.click()

            def check(n):
                for selector, kind, width, height in [
                    ("#evidenceFull", "full", 960, 540),
                    ("#evidenceCrop", "crop", 224, 224),
                ]:
                    img = page.locator(selector)
                    expect(img).to_have_attribute(
                        "src", f"/frames/{key}/{n}/{kind}.png"
                    )
                    img.evaluate("el=>el.decode()")
                    assert img.evaluate("el=>[el.naturalWidth,el.naturalHeight]") == [
                        width,
                        height,
                    ]

            check(idx)
            if idx > 0:
                page.locator("#prevFrame").click()
                check(idx - 1)
                page.locator("#nextFrame").click()
                check(idx)
            if idx + 1 < clip["frames"]:
                page.locator("#nextFrame").click()
                check(idx + 1)
            page.keyboard.press("Escape")
        for item in page.locator(".observations summary").all():
            item.click()
        expect(page.locator(".observations tbody tr")).to_have_count(len(samples))
        for width in (1366, 390):
            page.set_viewport_size(dict(width=width, height=844))
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not problems, problems
        assert not any(method != "GET" for method, url in requests)
        print(
            "Verified",
            len(samples),
            "sample rows, exact locked marks, results, timing, mobile layout and request isolation.",
            wall,
        )
        b.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8841")
    parser.add_argument("--fixture", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    run(
        args.url.rstrip("/"),
        args.output or Path("exports") / ("fixture" if args.fixture else "study"),
        args.fixture,
    )
