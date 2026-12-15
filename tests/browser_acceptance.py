"""Exercise the public site in Chrome, including exports. Never submit real study marks."""

import argparse, hashlib, io, json, math, time
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright, expect

LABELS = ["collapsed_building", "fire", "flooded_areas", "normal", "traffic_incident"]


def sha(b):
    return hashlib.sha256(b).hexdigest()


def run(base, out, channel):
    out.mkdir(exist_ok=True, parents=True)
    evidence = {}
    issues = []
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, channel=channel, args=["--disable-gpu"])
        page = b.new_page(viewport={"width": 1366, "height": 940})
        page.set_default_timeout(12000)
        page.on("pageerror", lambda e: issues.append(str(e)))
        page.on(
            "response",
            lambda r: issues.append((r.status, r.url)) if r.status >= 400 else None,
        )
        page.on(
            "request",
            lambda r: issues.append("Unexpected held-out inference")
            if r.url.endswith("/study/score")
            else None,
        )
        loc = page.locator

        def click(selector):
            loc(selector).click()

        def pause():
            click("#play")
            expect(loc("#play")).to_have_attribute("aria-label", "Play")

        def seek(t):
            loc("#position").evaluate(
                "(s,t)=>{s.value=t;s.dispatchEvent(new Event('input'))}", t
            )
            if loc("video").count():
                page.evaluate(
                    "()=>{const v=document.querySelector('video');return v.seeking?new Promise(r=>v.addEventListener('seeked',r,{once:true})):true}"
                )

        def export(button, name):
            with page.expect_download() as dl:
                click(button)
            path = out / name
            dl.value.save_as(path)
            return (
                json.loads(path.read_text())
                if path.suffix == ".json"
                else path.read_text()
            )

        def scores(row):
            actual = loc("#scores output").all_text_contents()
            assert (
                loc("#scores .score span").evaluate_all("(els)=>els.map(el=>el.title)")
                == LABELS
            )
            assert len(actual) == 5
            for label, value in zip(LABELS, actual, strict=True):
                if value=="<0.01%":
                    assert 0 < row[label] < 0.0001
                else:
                    assert abs(float(value.removesuffix("%")) / 100 - row[label]) < 5.001e-5, (value, row[label])

        def png(selector):
            loc(selector).evaluate("(im)=>im.decode()")
            image = page.request.get(loc(selector).evaluate("(im)=>im.src"))
            assert image.ok
            return Image.open(io.BytesIO(image.body())).convert("RGB")

        def check_sample(clip, s):
            expect(loc("#winner")).to_have_attribute("data-key", s["winner"])
            expect(loc("#input")).to_have_attribute(
                "src", f"/frames/{clip}/{s['frame']}/crop.png"
            )
            scores(s["scores"])
            assert sha(png("#input").tobytes()) == s["crop_rgb_sha256"]
            assert str(s["streak"]) in loc("#episode").inner_text() or s["streak"] >= 2

        def loaded(clip):
            expect(loc("video")).to_have_attribute("src", f"/media/{clip}.mp4")
            expect(loc("#winner")).to_have_text("Pending")
            assert loc("#alerts .log").count() == 0
            assert loc("#scores output").all_text_contents() == ["—"] * 5
            assert page.evaluate(
                "()=>{const v=document.querySelector('video');return v.readyState>=2?true:new Promise(r=>v.addEventListener('loadeddata',()=>r(true),{once:true}))}"
            )

        page.goto(base+'/#library')
        assert page.request.get(base + "/healthz").json() == {
            "ready": True,
            "videos": 5,
            "views": 72,
        }
        expect(loc(".choice")).to_have_count(5)
        evidence["browser"] = b.version
        evidence["demos"] = {}
        for i, clip in enumerate(
            [
                "flooded_areas",
                "fire",
                "collapsed_building",
                "traffic_incident",
                "normal",
            ]
        ):
            if i:
                click('[data-clip="' + clip + '"]')
            loaded(clip)
            data = page.request.get(base + "/api/demo/" + clip).json()
            c = data["clip"]
            assert c["id"] == clip and c["fps"] == 24
            assert (
                sha(page.request.get(base + "/media/" + clip + ".mp4").body())
                == c["sha256"]
            )
            assert math.isclose(
                loc("video").evaluate("v=>v.duration"), c["duration_s"], abs_tol=0.01
            )
            click("#showCrop")
            expect(loc(".framebox")).to_be_visible()
            click("#showCrop")
            click(".bigPlay")
            expect(loc("#play")).to_have_attribute("aria-label", "Pause")
            page.wait_for_timeout(530)
            pause()
            pos = loc("video").evaluate("v=>v.currentTime")
            assert pos >= 0.25
            page.wait_for_timeout(130)
            assert pos == loc("video").evaluate("v=>v.currentTime")
            click("#play")
            page.wait_for_timeout(180)
            pause()
            assert loc("video").evaluate("v=>v.currentTime") > pos
            seek(0.23)
            expect(loc("#winner")).to_have_text("Pending")
            seek(0.25)
            check_sample(clip, data["samples"][0])
            seek(1.24)
            expect(loc("#alerts .log")).to_have_count(0)
            seek(1.25)
            check_sample(clip, data["samples"][1])
            if not i:
                expect(loc("#alerts .log")).to_have_count(1)
                expect(loc("#banner")).to_contain_text("1.25 s")
                page.screenshot(path=out / "flood-confirmation.png", full_page=True)
                seek(0.5)
                expect(loc("#alerts .log")).to_have_count(0)
                expect(loc("#banner")).to_be_hidden()
            for sample in data["samples"]:
                seek(sample["available_s"] + 0.031)
                check_sample(clip, sample)
                assert loc("#alerts .log").count() == sum(
                    a["delivered_s"] <= sample["available_s"] for a in data["alerts"]
                )
            click("#inspect")
            full, crop = (
                png("dialog figure:first-child img"),
                png("dialog figure:nth-child(2) img"),
            )
            assert full.size == (960, 540) and crop.size == (224, 224)
            expected = full.resize((398, 224), Image.Resampling.BILINEAR).crop(
                (87, 0, 311, 224)
            )
            assert crop.tobytes() == expected.tobytes()
            page.keyboard.press("Escape")
            seek(c["duration_s"])
            expect(loc("#status")).to_contain_text("Flight complete")
            demo = export("#export", clip + ".json")
            assert (
                demo["samples"] == data["samples"]
                and demo["wall_clock"]["measurements"]
            )
            assert demo["alerts"] == data["alerts"]
            click("details summary")
            assert len(export("#csv", clip + ".csv").splitlines()) == 1 + len(
                data["samples"]
            )
            click("#replay")
            expect(loc("#play")).to_have_attribute("aria-label", "Pause")
            assert loc("video").evaluate("v=>v.currentTime") < 0.8
            assert loc("#alerts .log").count() == 0
            evidence["demos"][clip] = [len(data["samples"]), len(data["alerts"])]
            print(clip, evidence["demos"][clip], flush=True)
        click('nav [href="#simulator"]')
        expect(loc("#source")).to_be_visible()
        click('.tabs [data-pick="1"]')
        click("#shortcuts button:first-child")
        expect(loc("#time")).to_have_text("00:12.80")
        expect(loc("#frameid")).to_have_text("dd0e41d6817d3f54d72e.jpg")
        expect(loc("#winner")).to_have_text("Pending")
        assert loc("#scores output").all_text_contents() == ["—"] * 5
        seek(13.04)
        expect(loc("#winner")).to_have_text("Pending")
        click("#shortcuts button:nth-child(2)")
        expect(loc("#time")).to_have_text("00:13.05")
        expect(loc("#winner")).to_have_text("Normal")
        expect(loc("#streak")).to_contain_text("0 / 2 confirmations · reset")
        trace = export("#export", "south-archive.json")
        assert trace["id"] == "270173b742454f62"
        e = next(
            x
            for x in trace["flights"][1]["events"]
            if x["kind"] == "observation" and x["capture_t"] == 12.8
        )
        assert e["t"] == 13.05 and e["streak"] == 0 and e["alert"] is None
        assert e["frame_id"] == "dd0e41d6817d3f54d72e"
        scores(e["scores"])
        raw = page.request.get(loc("#source").evaluate("im=>im.src")).body()
        assert (
            sha(raw)
            == e["frame_sha256"]
            == "2328b3b362a1b61e49793af5dfd81daecf792cbe0a79455241fb035d04e05106"
        )
        rgb = Image.open(io.BytesIO(raw)).convert("RGB")
        crop = rgb.resize((336, 224), Image.Resampling.BILINEAR).crop((56, 0, 280, 224))
        assert (
            png("#input").tobytes() == crop.tobytes()
            and sha(crop.tobytes()) == e["crop_rgb_sha256"]
        )
        click("#inspect")
        assert png("dialog figure:nth-child(2) img").tobytes() == crop.tobytes()
        page.keyboard.press("Escape")
        page.screenshot(path=out / "bayesian-delivery.png", full_page=True)
        evidence["bayesian"] = e
        for heading, kind in [(180, "v1"), (0, "v1"), (180, "v2"), (0, "v2")]:
            loc("#heading").select_option(str(heading))
            loc("#variant").select_option(kind)
            for button in ["saved", "compare"]:
                with page.expect_response(
                    lambda r: "/api/" + ("baseline" if button == "saved" else "compare")
                    in r.url
                ) as response:
                    click("#" + button)
                assert response.value.ok
                expect(loc("#compare")).to_be_enabled()
                name = f"{heading}-{kind}-{button}"
                run_data = export("#export", name + ".json")
                assert response.value.json() == run_data
                assert len(run_data["flights"]) == 3
                assert (
                    run_data["config"]["heading"] == heading
                    and run_data["config"]["variant"] == kind
                )
                for j, f in enumerate(run_data["flights"]):
                    m = f["metrics"]
                    assert m["first_visible_s"] == (
                        None
                        if kind == "v2"
                        else 0
                        if heading == 0
                        else 12.8
                        if j == 1
                        else 5.9
                    )
                    assert (
                        m["timeout"] == (kind == "v1")
                        and not m["false_alerts"]
                        and m["elapsed_s"] == 90
                    )
                    assert "first_crop_s" in m and m["first_correct_s"] is None
                if button == "saved":
                    assert run_data["source_commit"].startswith(
                        "14155c9" if not heading else "c668701"
                    )
                csv = export("#csv", name + ".csv")
                assert len(csv.splitlines()) == 1 + sum(
                    f["metrics"]["captures"] for f in run_data["flights"]
                )
                evidence[name] = run_data["id"]
        loc("#heading").select_option("90")
        loc("#start").select_option("4")
        loc("#variant").select_option("v1")
        expect(loc("#saved")).to_be_disabled()
        click("#compare")
        expect(loc("#compare")).to_be_enabled()
        expect(loc("#frameid")).to_have_text("dd0e41d6817d3f54d72e.jpg")
        click("#play")
        page.wait_for_timeout(450)
        pause()
        assert float(loc("#position").input_value()) > 1
        print("Route exports and timing verified", flush=True)
        # The study transport is inspected, but browser interactions only use demo media.
        study = page.request.get(base + "/api/study").json()
        assert all(
            "label" not in c and "scores" not in c and "source" not in c
            for c in study["clips"]
        )
        for c in study["clips"]:
            clip_id = c["id"]
            stream = page.request.get(
                base + "/media/" + clip_id + ".mp4", headers={"Range": "bytes=0-63"}
            )
            assert stream.status == 206 and len(stream.body()) == 64
        demo_fixture = {**study, "protocol_sha256": "fixture-only"}
        page.route("**/api/study", lambda route: route.fulfill(json=demo_fixture))
        for orig, replacement in [("a", "normal"), ("b", "flooded_areas")]:
            page.route(
                "**/media/" + orig + ".mp4",
                lambda r, request, key=replacement: r.continue_(
                    url=base + "/media/" + key + ".mp4"
                ),
            )
            page.route(
                "**/frames/" + orig + "/**",
                lambda r, request, key=replacement: r.continue_(
                    url=base
                    + "/frames/"
                    + key
                    + "/"
                    + r.request.url.split("/")[-2]
                    + "/"
                    + r.request.url.split("/")[-1]
                ),
            )
        click('nav [href="#review"]')
        for key in ("a", "b"):
            if key == "b":
                click("#tab-b")
            expect(loc("#mode")).to_have_text("Exact · #0")
            assert loc("#scores, #alerts, #winner").count() == 0
            assert not page.request.get(base + "/api/demo/" + key).ok
            click("#forward")
            expect(loc("#mode")).to_have_text("Exact · #1")
            seek(10.02)
            expect(loc("#mode")).to_have_text("Exact · #240")
            assert loc("#blind").evaluate("im=>[im.naturalWidth,im.naturalHeight]") == [
                224,
                224,
            ]
            assert loc("#pausedSource").evaluate(
                "im=>[im.naturalWidth,im.naturalHeight]"
            ) == [960, 540]
            expect(loc("#lock")).to_be_disabled()
            assert loc('[data-mark="now"]').count() == 2
            for which in ("original", "crop"):
                prefix = f'[data-key="{which}"]'
                if key == "a":
                    click(prefix + '[data-mark="never"]')
                else:
                    click(prefix + '[data-mark="now"]')
                    click(prefix + '[data-mark="end"]')
        expect(loc("#lock")).to_be_disabled()
        loc("#reviewSource").select_option("ai")
        expect(loc("#confirm")).to_be_hidden()
        expect(loc("#aiReview")).to_be_visible()
        expect(loc("#aiReview a[download]")).to_have_attribute("href", "/api/study/marks")
        loc("#reviewSource").select_option("human")
        expect(loc("#aiReview")).to_be_hidden()
        loc("#confirm").check()
        expect(loc("#lock")).to_be_enabled()
        # The fixture is never accepted by or sent to the scorer.
        marked = page.evaluate(
            'JSON.parse(localStorage.getItem("aider-blind-fixture-only")).marks'
        )
        assert marked["a"] == {"original": [], "crop": []}
        assert marked["b"] == {"original": [[240, 1439]], "crop": [[240, 1439]]}
        for view, selector in [
            ("library", "video"),
            ("simulator", "#map"),
            ("methods", ".insights"),
            ("review", "#blind"),
        ]:
            page.set_viewport_size({"width": 390, "height": 844})
            click('nav [href="#' + view + '"]')
            expect(loc(selector).first).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (
                view
            )
        assert not issues, issues
        evidence["errors"] = issues
        (out / "acceptance.json").write_text(json.dumps(evidence, indent=2))
        print("Passed all browser checks", flush=True)
        b.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8841")
    ap.add_argument("--output", default=Path("exports"), type=Path)
    ap.add_argument("--browser", default="chrome")
    args = ap.parse_args()
    run(args.url.rstrip("/"), args.output, args.browser)
