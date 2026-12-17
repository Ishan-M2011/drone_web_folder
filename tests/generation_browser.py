"""Exercise the local CPU installation in Chrome. Writes only private local trials and exports."""

import argparse
from base64 import b64decode
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

from PIL import Image
from playwright.sync_api import expect, sync_playwright


def pixels(buf):
    with Image.open(BytesIO(buf)) as im:
        return sha256(im.convert("RGB").tobytes()).hexdigest()


def verify(p, base, out):
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on(
        "response",
        lambda r: errors.append((r.status, r.url)) if r.status >= 400 else None,
    )
    p.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    p.set_default_timeout(15000)
    el = p.locator

    def go(page, anchor):
        p.goto(base + "/#" + page)
        el(anchor).first.wait_for()

    def capture(name):
        p.screenshot(path=out / (name + ".jpg"), quality=80)

    def get(selector, name):
        with p.expect_download() as event:
            el(selector).click()
        buf = event.value.path().read_bytes()
        ext = (
            "csv" if event.value.suggested_filename.lower().endswith(".csv") else "json"
        )
        if name:
            (out / (name + "." + ext)).write_bytes(buf)
        if ext == "csv":
            return list(csv.DictReader(StringIO(buf.decode("utf-8-sig"))))
        return json.loads(buf)

    def complete():
        expect(el("#phase")).to_have_text("Complete", timeout=60000)

    go("live", "#engine")
    expect(el("#engine")).to_have_value("g3")
    expect(el("#blind")).to_be_checked()
    available = el("#engine option:enabled").count()
    assert available == 10, available
    for key in ("aider", "g1", "g2", "ladi", "g3"):
        el("#engine").select_option(key)
        expect(el("#engine")).to_have_value(key)
        p.click("#modelInfo")
        expect(el("#panel")).to_contain_text("HISTORICAL BENCHMARK")
        assert "undefined" not in el("#panel").inner_text()
        p.keyboard.press("Escape")
    p.click("#start")
    el("#history tbody tr").nth(1).wait_for(timeout=45000)
    p.click("#start")
    for layer in ("fire", "flame", "water", "flooded_areas", "collapsed_building"):
        p.select_option("#overlay", layer)
        el("#spatial").wait_for()
        p.wait_for_timeout(150)
        assert el("#spatial").evaluate("e=>e.width>0 && e.height>0")
    capture("spatial")
    p.select_option("#overlay", "off")
    expect(el("#spatial")).to_be_hidden()
    p.click("#verify")
    expect(el("#inputView option")).to_have_count(2)
    for i in range(2):
        p.select_option("#inputView", str(i))
        raw = json.loads(el("#raw").text_content())["component"]
        image = b64decode(el("#tensor").get_attribute("src").split(",")[1])
        assert pixels(image) == raw["input_sha256"]
    p.keyboard.press("Escape")
    print(
        "CPU inspector matched both RGB input hashes and all five spatial layers toggled."
    )
    p.select_option("#engine", "specialists")
    p.select_option("#source", "F01")
    p.click("#start")
    el("#boxes rect").first.wait_for(timeout=30000)
    p.click("#start")
    spec = get("#export", None)
    assert any(row.get("vehicles") for row in spec["samples"])
    capture("tracked")
    print("Vehicle overlay passed.")
    p.select_option("#engine", "g3")
    p.select_option("#source", "F16")
    p.select_option("#speed", "4")
    p.click("#start")
    complete()
    blind = get("#export", None)
    assert not blind["source"] and not blind["summary"] and len(blind["samples"]) == 27
    p.click("#reveal")
    el("#ending .facts3").first.wait_for()
    p.click("#verify")
    final_frame = el("#panel a[download]").get_attribute("href")
    assert (
        final_frame
        and pixels(p.request.get(base + final_frame).body())
        == blind["samples"][-1]["source_sha256"]
    )
    p.keyboard.press("Escape")
    seen = get("#export", "live")
    assert seen["samples"] == blind["samples"] and seen["summary"]["reviewed"]
    assert any(r["section"] == "summary" for r in get("#csv", "live"))
    print(
        "F16 Generation 3",
        seen["summary"]["totals"]["hits"],
        "of",
        seen["summary"]["totals"]["events"],
    )
    with TemporaryDirectory(dir=out) as tmp:
        clip = Path(tmp) / "sample.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-i",
                "assets/video/normal.mp4",
                "-t",
                "3",
                "-map",
                "0:v:0",
                "-c:v",
                "copy",
                "-movflags",
                "+faststart",
                str(clip),
            ],
            check=True,
        )
        with p.expect_response(
            lambda r: "/api/live/upload?" in r.url, timeout=30000
        ) as response:
            el("#file").set_input_files(clip)
        assert response.value.ok, response.value.status
        expect(el("#source")).to_have_value(re.compile(r"^U[A-F0-9]+$"))
    p.click("#start")
    complete()
    p.click("#reveal")
    el("#ending .facts3").first.wait_for()
    uploaded = get("#export", None)
    assert not uploaded["summary"]["reviewed"]
    assert all(
        r["preprocessing"] == "Study 03 private JPEG" for r in uploaded["samples"]
    )
    print("Upload processed, correctly unscored", len(uploaded["samples"]))
    go("models", "#selection")
    p.wait_for_timeout(700)
    for key in ("g1", "ladi"):
        el('.choice3 input[value="' + key + '"]').check()
    p.select_option("#selection", "F16")
    p.click("#runModels")
    el("#pauseJob").click()
    el("#resumeJob").wait_for(timeout=60000)
    p.click("#resumeJob")
    el("#scrub").wait_for(timeout=90000)
    expect(el("#clock3")).to_contain_text("sample 1 / 27")
    expect(el(".replay3 article")).to_have_count(5)
    assert not get("#modelJSON", None)["revealed"]
    p.select_option("#rate3", "4")
    p.click("#sync")
    expect(el("#clock3")).to_contain_text(re.compile(r"sample [2-9] /"))
    p.click("#sync")
    p.click("#revealModels")
    el("#models3 .facts3").first.wait_for()
    expect(el("#clock3")).to_contain_text("sample 1 / 27")
    data = get("#modelJSON", "controlled")
    assert data["revealed"] and data["status"]["attempt"] >= 2
    assert len(data["models"]) == 5
    same = {
        tuple((r["time_s"], r["frame"], r["source_sha256"]) for r in entry["rows"])
        for entry in data["models"].values()
    }
    assert len(same) == 1 and len(next(iter(same))) == 27
    assert (
        len([r for r in get("#modelCSV", "controlled") if r["section"] == "summary"])
        == 5
    )
    assert (
        pixels(p.request.get(el("#jointFrame").evaluate("e=>e.src")).body())
        == el("#same3").text_content()
    )
    el(".replay3").scroll_into_view_if_needed()
    capture("five-models")
    print(
        "Five-system controlled comparison, pause, resume, exact replay and CSV passed."
    )
    p.select_option("#kind", "map")
    for key in ("g1", "ladi", "aider"):
        el('.choice3 input[value="' + key + '"]').uncheck()
    p.click("#runModels")
    el("#scrub").wait_for(timeout=60000)
    p.click("#revealModels")
    el("#models3 .facts3").first.wait_for()
    match = get("#modelJSON", "fixed-grid")
    assert match["record"]["group"] == "map"
    sources = [
        [r["source_sha256"] for r in m["rows"]] for m in match["models"].values()
    ]
    assert len(sources[0]) > 1 and sources[0] == sources[1]
    print("Fixed grid identical RGB", len(sources[0]))
    go("strategies", "#go")
    p.click("#go")
    el("#revealStrategies").wait_for(timeout=90000)
    assert all(not m.get("summary") for m in get("#export", None).values())
    p.click("#revealStrategies")
    expect(el(".assessment .facts3").first).to_be_visible()
    routes = get("#export", "autonomous")
    first = {v["rows"][0]["source_sha256"] for v in routes.values()}
    assert len(first) == 1 and len(routes) == 3
    assert (
        len({tuple(r["source_sha256"] for r in v["rows"]) for v in routes.values()}) > 1
    )
    assert all(
        v["summary"]["performance"]["answered"] == len(v["rows"])
        for v in routes.values()
    )
    assert get("#compare-grid .assessment a", "grid-csv")
    print("Autonomous", {k: len(v["rows"]) for k, v in routes.items()})
    for w in (1440, 1120, 820, 390, 320):
        p.set_viewport_size({"width": w, "height": 850})
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"), w
    p.set_viewport_size({"width": 390, "height": 844})
    go("live", "#engine")
    p.select_option("#source", "F16")
    p.click("#start")
    el("#history tbody tr").first.wait_for()
    p.click("#start")
    capture("mobile-patrol")
    p.click("#menu")
    p.click('nav a[href="#models"]')
    el("#clock3").wait_for()
    el("#sync").scroll_into_view_if_needed()
    capture("mobile-replay")
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not errors, errors
    print("Desktop and mobile passed with no page, console or HTTP errors.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8943")
    args = parser.parse_args()
    assert urlparse(args.base).hostname == "127.0.0.1"
    out = Path("exports/integration/browser")
    out.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel="chrome", headless=True, args=["--disable-gpu"]
        )
        try:
            verify(
                browser.new_page(viewport={"width": 1440, "height": 970}),
                args.base,
                out,
            )
        finally:
            browser.close()
