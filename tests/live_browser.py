"""Verify the live website through Chrome. Use a new browser profile and real CPU inference.

Start the server with the verified core packs and mapped scenes installed, then
run python tests/live_browser.py --base http://127.0.0.1:8000. No mock responses,
cached predictions, server access or credentials are used by this test.
"""

import argparse
from base64 import b64decode
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright


MODEL = "2c6605dca4efbce148ffa76c7a3346a2ae262697a4e26469ea7d251c6dac7b7b"
LABELS = ("collapsed_building", "fire", "flooded_areas", "normal", "traffic_incident")
POLICIES = ("grid", "bayes", "mcts")


def download(page, selector):
    with page.expect_download() as item:
        page.locator(selector).click()
    return item.value.path().read_bytes()


def export(page, selector="#export"):
    return json.loads(download(page, selector))


def rgb_hash(data):
    with Image.open(BytesIO(data)) as image:
        return sha256(image.convert("RGB").tobytes()).hexdigest()


def navigate(page, name):
    if page.locator("#menu").is_visible():
        page.locator("#menu").click()
    link = page.locator(f'#nav a[href="#{name}"]')
    link.click()
    expect(link).to_have_attribute("aria-current", "page")
    expect(page.locator("h1")).to_have_text(link.text_content())


def capture(page, out, name):
    width = page.viewport_size["width"]
    assert not page.evaluate("document.documentElement.scrollWidth > innerWidth"), (
        name,
        width,
    )
    page.screenshot(path=out / f"{name}-{width}.jpg", quality=82)


def select_aider(page):
    page.locator("#engine").select_option("aider")
    expect(page.locator("#engine")).to_have_value("aider")
    page.locator("#blind").uncheck()
    expect(page.locator("#blind")).not_to_be_checked()


def inspect_default(page, out):
    loc = page.locator
    expect(loc("#source")).to_have_value("F01")
    expect(loc("#phase")).to_have_text("Ready")
    expect(loc("#count")).to_have_text("0")
    expect(loc("#export")).to_be_disabled()
    expect(loc("video")).to_have_attribute("poster", "/api/live/poster/F01")
    expect(loc("video")).to_have_attribute("src", "/api/live/stream/F01")
    expect(loc("video")).to_have_js_property("videoWidth", 960)
    capture(page, out, "default")
    begin = datetime.now(timezone.utc)
    with page.expect_response("**/api/live/next/*/0") as first:
        loc("#start").click()
    observation = first.value.json()
    assert not {"review", "source", "events", "annotations"} & observation.keys()
    m = observation["measurement"]
    assert m["frame"] == 0 and m["time_s"] == 0
    assert m["sha256"] == MODEL
    assert tuple(m["scores"]) == LABELS
    assert abs(sum(m["scores"].values()) - 1) < 1e-5
    assert m["processing_ms"] >= m["inference_ms"] > 0
    assert datetime.fromisoformat(m["utc"]) >= begin
    expect(loc("#history tbody tr").nth(1)).to_be_visible()
    loc("#start").click()
    expect(loc("#phase")).to_have_text("Paused")
    expect(loc("#ending")).to_be_empty()
    expect(loc("#app")).not_to_contain_text("blinded AI visual review")
    loc("#cropToggle").check()
    expect(loc("#target")).to_be_visible()
    expect(loc("#scores output")).to_have_count(5)
    partial = export(page)
    assert partial["source"] is None and partial["review"] is None
    assert partial["summary"] is None and partial["model"]["id"] == "aider"
    a, b = partial["samples"][:2]
    assert a == {**m, "geo": None}
    for field in ("source_sha256", "scores", "utc"):
        assert a[field] != b[field]
    capture(page, out, "live")
    loc("#verify").click()
    expect(loc("#panel")).to_contain_text(MODEL)
    expect(loc("#tensor")).to_have_js_property("naturalWidth", 224)
    expect(loc("#tensor")).to_have_js_property("naturalHeight", 224)
    inspector = json.loads(loc("#raw").text_content())
    raw = inspector["component"]
    latest = partial["samples"][-1]
    assert raw == latest["raw"][latest["selected"]]
    assert raw["scores"] == inspector["probabilities"] == latest["scores"]
    assert inspector["positives"] == latest["positive"]
    assert inspector["review"] == latest["review_flags"]
    payload = loc("#tensor").get_attribute("src").split(",", 1)[1]
    assert rgb_hash(b64decode(payload)) == raw["input_sha256"]
    source = download(page, "#panel a[download]")
    assert rgb_hash(source) == latest["source_sha256"]
    capture(page, out, "inspector")
    loc("#panel button.icon").click()
    print(
        "Verified original camera and 224px input hashes, changing scores and live timestamps"
    )


def complete_video(page, out, code, samples, hits, misses):
    loc = page.locator
    if code != "F01":
        loc("#source").select_option(code)
        expect(loc("#phase")).to_have_text("Ready")
    loc("#speed").select_option("4")
    loc("#start").click()
    expect(loc("#phase")).to_have_text("Running")
    expect(loc("#ending")).to_be_empty()
    if code == "F16":
        expect(loc("#phone")).to_contain_text("Simulated notification")
        expect(loc("#alerts .alert").first).to_contain_text("1.25 s")
    expect(loc("#phase")).to_have_text("Complete", timeout=65_000)
    expect(loc("#ending")).to_contain_text("blinded AI visual review")
    data = export(page)
    events = data["review"]["events"]
    assert data["settings"]["source"] == code
    assert data["settings"]["model_id"] == "aider" and data["settings"]["reveal"]
    assert data["summary"]["reviewed"]
    assert data["source"]["sha256"] and data["review"]["review_sha256"]
    assert [m["time_s"] for m in data["samples"]] == list(range(samples))
    assert data["review"]["hits"] == hits
    assert data["review"]["misses"] == misses
    assert len(events) == hits + misses
    if code == "F16":
        event = events[0]
        assert event["first_source_s"] == event["first_input_s"] == 0
        assert event["confirmed_s"] == 1
        assert event["delivery_s"] == event["delay_s"] == 1.25
        assert len(data["review"]["alerts"]) == 1
    if code == "F18":
        assert data["review"]["alerts"] == []
        assert events[0]["last_source_s"] == 8.8
        assert events[0]["first_center_s"] == 0
        assert events[0]["delivery_s"] is None
    loc("#ending").scroll_into_view_if_needed()
    capture(page, out, code)
    print(code, samples, "samples,", hits, "hits,", misses, "misses")


def configure(page, **settings):
    page.locator("#settings").click()
    for name, value in settings.items():
        page.locator(f"#options [name={name}]").select_option(value)
    page.locator("#options button.primary").click()
    expect(page.locator("#panel")).not_to_be_visible()


def detector(page, out):
    loc = page.locator
    loc("#settings").click()
    installed = (
        loc("#options option[value=e00]").count()
        and loc("#source option[value=F06]").count()
    )
    loc("#panel button.icon").click()
    if not installed:
        print(
            "Skipped optional E00. Install both the person model and F06 to test boxes."
        )
        return
    loc("#source").select_option("F06")
    configure(page, detector="e00", hz=".5")
    loc("#start").click()
    expect(loc("#boxes rect").first).to_be_visible(timeout=15_000)
    loc("#start").click()
    report = export(page)
    boxes = report["samples"][-1]["detector"]["boxes"]
    assert boxes and report["settings"]["hz"] == 0.5
    expect(loc("#boxes rect")).to_have_count(len(boxes))
    expect(loc("#sampleCamera")).to_be_visible()
    expect(loc("video")).not_to_be_visible()
    for i, box in enumerate(boxes):
        x, y, _, _ = box["xyxy"]
        assert float(loc("#boxes rect").nth(i).get_attribute("x")) == x
        assert float(loc("#boxes rect").nth(i).get_attribute("y")) == y
    capture(page, out, "boxes")
    loc("#verify").click()
    expect(loc("#panel")).to_contain_text("do not establish distress")
    loc("#panel button.icon").click()
    configure(page, detector="", hz="1")
    print("Matched", len(boxes), "displayed person boxes to detector coordinates")


def calibration(page, out):
    loc = page.locator
    navigate(page, "search")
    expect(loc("#mapCamera")).to_have_js_property("naturalWidth", 960)
    expect(loc("#place")).not_to_contain_text("floodwater")
    expect(loc("#site")).not_to_contain_text("Hurricane Harvey")
    navigate(page, "physical")
    loc("#profile [name=resolution]").fill("640")
    loc("#profile [name=altitude_m]").fill("90")
    loc("#profile [name=delay_s]").fill("0.35")
    loc("#profile [name=altitude_m-basis]").select_option("Measured")
    loc("#profile button.primary").click()
    expect(loc("#saved")).to_contain_text("Include a note")
    loc("#profile [name=altitude_m-basis]").select_option("Estimated")
    loc("#profile button.primary").click()
    expect(loc("#saved")).to_contain_text("Profile saved")
    saved = export(page, "#saveProfile")
    assert saved["resolution"]["value"] == 640
    assert saved["altitude_m"] == {"value": 90, "basis": "Estimated"}
    capture(page, out, "settings")
    navigate(page, "search")
    expect(loc("#mapCamera")).to_have_js_property("naturalWidth", 640)
    expect(loc("#searchMap img")).to_be_visible()
    print(
        "Camera preview changed from 960 to 640 pixels using saved estimated settings"
    )


def check_route(rows, name):
    assert len(rows) > 2
    assert rows[0]["size"] == [640, 360]
    assert rows[0]["geo"]["effective_altitude_m"] == 90
    assert rows[0]["geo"]["delivered_s"] == 0.35
    assert all(r["sha256"] == MODEL and r["inference_ms"] > 0 for r in rows)
    for previous, current in zip(rows, rows[1:]):
        a, b = previous["geo"], current["geo"]
        assert b["strategy"] == name
        assert a["next_observation"]["position"] == b["position"]
        assert a["next_observation"]["elapsed_s"] == current["time_s"]
        assert current["time_s"] > previous["time_s"]
        assert b["distance_m"] > a["distance_m"]
        assert b["path"][-1] == b["position"]
        assert current["source_sha256"] != previous["source_sha256"]
        assert a["coverage"] <= b["coverage"] <= 1
        assert 0 < b["ai_coverage"] <= b["coverage"]
    return tuple(r["source_sha256"] for r in rows)


def mapped_search(page, out):
    loc = page.locator
    loc("#strategy").select_option("bayes")
    loc("#speed").select_option("24")
    loc("#start").click()
    expect(loc("#sampleCamera")).to_be_visible()
    expect(loc("#phase")).to_have_text("Complete", timeout=25_000)
    expect(loc("#geo")).to_contain_text("Information gain")
    expect(loc("#ending")).to_contain_text("ground observed")
    rows = export(page)["samples"]
    hashes = check_route(rows, "bayes")
    assert rows[-1]["geo"]["done"]
    signatures = set()
    for layer in ("coverage_grid", "ai_grid", "heatmap", "none"):
        loc("#layer").select_option(layer)
        signatures.add(loc("#searchMap canvas").evaluate("c => c.toDataURL()"))
    assert len(signatures) == 4
    loc("#searchMap").click()
    expect(loc("#panel canvas")).to_be_visible()
    capture(page, out, "aerial")
    loc("#panel button.icon").click()
    print(
        "Bayesian search",
        len(rows),
        "observations, four distinct interactive map layers",
    )
    navigate(page, "strategies")
    loc("#go").click()
    expect(loc("#export")).to_be_enabled(timeout=45_000)
    result = export(page)
    assert set(result) == set(POLICIES)
    routes = {}
    for name, trial in result.items():
        expect(loc(f"#compare-{name} img.fit")).to_be_visible()
        assert trial["done"] and trial["rows"][-1]["geo"]["done"]
        routes[name] = check_route(trial["rows"], name)
    assert len({route[0] for route in routes.values()}) == 1
    assert len(set(routes.values())) == len(POLICIES)
    assert routes["bayes"] == hashes
    capture(page, out, "comparison")
    print(
        "Distinct camera paths from a common start",
        {k: len(r) for k, r in routes.items()},
    )


def records(page, out):
    loc = page.locator
    navigate(page, "methodology")
    expect(loc("#inventory details").first).to_be_attached()
    entries = loc("#inventory details").count()
    assert entries >= 18
    loc("#filter").fill("Aqqala")
    expect(loc("#inventory details")).to_have_count(1)
    loc("#inventory summary").click()
    expect(loc("#inventory")).to_contain_text("F16")
    expect(loc("#inventory details a").first).to_be_visible()
    navigate(page, "research")
    expect(loc("#app")).to_contain_text("Separate from live predictions")
    data = export(page, "#download")
    assert set(data["reports"]) == {"live-findings", "route-findings", "flood-followup"}
    assert "blinded AI visual review" in data["reports"]["flood-followup"]
    if data.get("new-pilot"):
        for method in data["new-pilot"]["methods"].values():
            assert method["summary"]["misses"] == 1
            assert method["summary"]["false_alerts"] == 0
    if data.get("live-pilot"):
        center = data["live-pilot"]["splits"]["evaluation"]["center"]["summary"]
        assert (center["hits"], center["events"]) == (2, 6)
    if data.get("route-pilot"):
        assert len(data["route-pilot"]["runs"]) == 90
    capture(page, out, "results")
    loc('a[href="/archive#dashboard"]').first.click()
    expect(loc("#groups")).to_be_visible(timeout=20_000)
    expect(loc(".subnav")).to_contain_text("archived predictions")
    print("Searchable inventory", entries, "records. Opened historical results.")


def mobile(browser, base, out, errors):
    page = browser.new_page(
        viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True
    )
    monitor(page, errors)
    page.goto(base, wait_until="networkidle")
    select_aider(page)
    page.locator("#start").tap()
    expect(page.locator("#chip img")).to_be_visible()
    page.locator("#start").tap()
    expect(page.locator("#phase")).to_have_text("Paused")
    capture(page, out, "patrol")
    for name in ("search", "strategies", "physical", "research", "methodology", "live"):
        navigate(page, name)
        capture(page, out, name)
    page.close()
    print("390px mobile patrol plus all six primary sections fit the viewport")


def monitor(page, errors):
    page.set_default_timeout(15_000)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "response",
        lambda r: errors.append((r.status, r.url)) if r.status >= 400 else None,
    )
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)


def run(base, out):
    out.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel="chrome", headless=True, args=["--disable-gpu"]
        )
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            monitor(page, errors)
            page.goto(base, wait_until="networkidle")
            select_aider(page)
            inspect_default(page, out)
            complete_video(page, out, "F01", 53, 0, 2)
            complete_video(page, out, "F16", 27, 1, 0)
            if page.locator("#source option[value=F18]").count():
                complete_video(page, out, "F18", 18, 0, 1)
            detector(page, out)
            calibration(page, out)
            mapped_search(page, out)
            records(page, out)
            page.close()
            mobile(browser, base, out, errors)
        finally:
            browser.close()
    assert not errors, errors
    print("PASS", base, "Chrome desktop and mobile. No HTTP, console or page errors.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--out", type=Path, default=Path("exports/local/browser"))
    args = parser.parse_args()
    run(args.base.rstrip("/"), args.out)
