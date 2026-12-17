# AIDER Flight Lab

## Generation 3 local research edition

[Start a live patrol](http://127.0.0.1:8943/#live) · [Compare models](http://127.0.0.1:8943/#models) · [Compare routes](http://127.0.0.1:8943/#strategies) · [Research results](http://127.0.0.1:8943/#research)

On the prepared Mac, run this from the website checkout if the service is stopped.

```sh
.venv/bin/python -B -m uvicorn app:app --host 127.0.0.1 --port 8943 --workers 1
```

The local interface selects Generation 3 when the verified private study is installed. Choose **Start patrol** for fresh inference. In **Compare Models**, choose the systems and press **Run comparison**. A previous experiment opens in replay mode. Choose **Reveal evaluation** after completion to score reviewed footage and export results. All alerts are simulated.

[Integration and verification](research/integration.md) · [Import recordings](research/imports.md) · [Sample manifest](protocols/import-example.json) · [Metric definitions](research/measurements.md) · [Earlier systems](research/previous-systems.md)

## Earlier flight studies

**Environmentally Adaptive Emergency Search UAV** asks whether a drone can find a simulated victim sooner by choosing its next view from an updated probability map. Compare three A* routes under the same 90-second budget. Evaluate recognition separately on synthetic views and real pilot recordings.

[Completion report](research/REPORT.md) · [Reproduce the 6,300 trials](research/REPRODUCE.md) · [Design and calibration](research/design.md) · [Patrol attribution](research/footage.md) · [Research data, private ZIP](https://github.com/Ishan-M2011/safety_drone_model/releases/download/flight-lab-assets-v1/aider-research-v2.zip)

[Render service](https://drone-stream-server.onrender.com/) · [Local comparison](http://127.0.0.1:8934/#compare/demo) · [Local dashboard](http://127.0.0.1:8934/#dashboard)

[Verification report](VERIFICATION.md) · [Held-out study (private ZIP)](https://github.com/Ishan-M2011/safety_drone_model/releases/download/flight-lab-assets-v1/aider-blind-study-v1.zip) · [Demo and simulator exports (private ZIP)](https://github.com/Ishan-M2011/safety_drone_model/releases/download/flight-lab-assets-v1/aider-experiment-exports-v1.zip) · [Build and start](#clean-build)

## Earlier live site and installation

Open [Live AI Patrol](http://127.0.0.1:8934/) on a running local server. Select **Start patrol** to run the original AIDER CPU model on a recorded flight. **Inspect inference** pauses at an actual call. The camera, selected input, raw scores, UTC execution time, model checksum and confirmation history can be checked or exported. A flight can end with zero deliveries.

- [Autonomous Search](http://127.0.0.1:8934/#search) and [Compare Algorithms](http://127.0.0.1:8934/#strategies) fly over ten USGS and NOAA scenes. Each A* route selects its own images. Change the estimated camera and sensor profile under **Physical Prototype**.
- [Research Results](http://127.0.0.1:8934/#research) separates completed trials from fresh inference. The two tested image methods each caught **2 of 6** evaluation events. The 85% goal remains unmet. Follow the [local build and verification guide](research/live-site.md) for the full installation with all 18 recordings.
- [Methodology](http://127.0.0.1:8934/#methodology) includes the searchable inventory. [Footage and licenses](research/real-recordings.md) · [Recognition diagnostics](research/live-findings.md) · [New blinded flights](research/flood-followup.md) · [Mapped trial results](research/route-findings.md) · [Camera model](research/aerial.md) · [Optional detectors](research/detectors.md).
- The [research archive](http://127.0.0.1:8934/archive#overview) preserves the earlier simulator, sealed evaluation, precomputed videos, composites and original exports. Public hosting still serves the previous release until an approved deployment.

## Archived visitor guide

- **Overview → Start comparison** plays three synchronized routes. Watch the cameras, ground footprints, elapsed time and probability maps. Reveal target locations after the run.
- **Simulator and Compare** run a frozen draw in Research Mode. Select Exploration Mode for different environments, poses, sensors and multiple incidents. Active AI runs use the CPU model. Search-only runs measure visibility independently.
- **Patrol** plays real footage and its sampled input on the video clock. The four additions and the seven-edit composite replay verified predictions. The final summary discloses the reference marks, misses and duplicate alerts. Annotation source is **blinded AI visual review**.
- **AI lab and Prototype** compare recognition, camera settings and stationary sensor evidence. The estimated profile remains in force until documented values are supplied in Exploration Mode.
- **Results, Methods and Exports** give success rates, censored timing comparisons, uncertainty, attribution and all experiment records, including the missed emergencies.

### Original studies

- **Flight library** opens a real flood flight. Choose any of five recordings and press Play. Select the crop to compare the sampled input with its exact source frame. Use the timeline, replay, crop guide, and alert history to inspect the evidence. The known scene and the winning class are independent.
- **Maple 3×3** opens the saved south-facing experiment. Choose a start, heading and flood or wet-pavement control. **Run all three** executes the policies under the same settings. Switch routes on the shared clock, select a capture or delivery, and export JSON for the complete run or CSV for the observation table. Saved baseline is available at (0, 0) facing north or south.
- **Blind review** allows a new, independent human review of two flights. To stay blind, complete the [review](#blind-study) before opening results, manifests or credits. The site does not require uploads.
- **Methods** links to the [held-out results](http://127.0.0.1:8934/#results) and explains the hypotheses, limitations and [historical evidence](EVIDENCE.md). The study uses **blinded AI visual review**. Inspect the first and last frames of each interval, step through adjacent frames and export the locked marks, both complete traces or a CSV of all 120 samples.

## Clean build

Use CPython 3.13.5. The build needs the [private asset release](https://github.com/Ishan-M2011/safety_drone_model/releases/tag/flight-lab-assets-v1) in the reference repository. The 153,849,839-byte `aider-research-v2.zip` holds the [623 supplemental files](protocols/research-assets.json). The locked two-flight replay is `study-results.json`. The 98,380,374-byte `flight-lab-v1.zip` contains the verified CPU export, the complete 72-view pack, four original logs, and seven licensed excerpts. No model, footage, checkpoints, credentials or generated results are committed. Visitors need only a browser with H.264 playback.

Give the build a short-lived read-only GitHub token for the reference repository, with Contents read access, via the `AIDER_ASSET_TOKEN` environment variable. For offline use, download `flight-lab-v1.zip`, `aider-research-v2.zip` and `study-results.json` from the release into the same directory and set `AIDER_BUNDLE` to the absolute ZIP path. Alternatively set `AIDER_ASSETS` to the unpacked base directory, `AIDER_RESEARCH_BUNDLE` to the supplemental ZIP and `AIDER_STUDY_RESULTS` to the JSON path. Keep secrets outside the checkout.

```sh
git clone --branch codex/real-aerial-patrol https://github.com/Ishan-M2011/drone_web_folder.git
cd drone_web_folder
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m tools.build_site
python -m uvicorn app:app --host 127.0.0.1 --port 8934 --workers 1
```

Open [Flight Lab](http://127.0.0.1:8934/). This configuration installs the original eleven video options and ten mapped scenes. See [the local guide](research/live-site.md) for the offline install with additional media and optional detectors. The build verifies the ZIP, [88 individual asset hashes](protocols/assets.json), pack geometry and original traces. It decodes all presentation timestamps, runs the verified graph on each sampled demo frame, and generates lossless PNG crops and playback traces under `build/`. Only the five demos undergo inference during the build. The [pinned study replay](protocols/study-result.json) loads independently from the same private release. Its file checksum and the original annotation checksum are verified before the server starts. Runtime serves a fixed allowlist of movies, images, traces and site resources. It never serves the model or reads credentials from a visitor. For reproducibility, keep `assets/` and `build/` together. Run the build again after changing versions.

## Render configuration

[render.yaml](render.yaml) describes the Python web service on `main`. Configure `AIDER_ASSET_TOKEN` as a private service secret before the first build. Keep automatic deploys off. Only the build needs to fetch assets. The [Render FastAPI guide](https://render.com/docs/deploy-fastapi) and [Blueprint reference](https://render.com/docs/blueprint-spec) describe these settings.

- Build with `python -m pip install -r requirements.txt && python -m tools.build_site`. The default build checks the pinned USGS and NOAA files, downloading missing photographs.
- Start with `python -m uvicorn app:app --host 0.0.0.0 --port $PORT --workers 1`.
- Check `/healthz` for readiness, five demo flights and 72 views. Run one worker to share one CPU graph. Use an instance with adequate CPU and memory for video decoding.
- The site needs no live drone, socket relay, graphical display, training libraries, external media player, separate web build or persistent database. New comparison and study results are returned to the browser. Download them before closing the page.

### If GitHub returns 404 while building on Render

The public website repository and private release repository are separate. GitHub can [return 404 for a private file without access](https://docs.github.com/en/rest/using-the-rest-api/troubleshooting-the-rest-api#404-not-found-for-an-existing-resource).

1. In [Fine-grained personal access tokens](https://github.com/settings/personal-access-tokens), edit the token used by Render. The resource owner should be `Ishan-M2011`. Under **Repository access → Only select repositories**, select **safety_drone_model**.
2. Under **Repository permissions**, grant [Contents → Read-only](https://docs.github.com/en/rest/releases/assets#get-a-release-asset). GitHub includes Metadata read access automatically. No write access is needed.
3. If replacing the token, paste the new value into **Environment → AIDER_ASSET_TOKEN** on the Render web service. Keep it out of code and logs. Choose **Save, rebuild, and deploy**. If you edited the existing token in place, deploy the latest commit.

The build uses all three pinned private release files. On a 404 it checks the release tag, retries an asset re-uploaded with a different ID and verifies the expected SHA-256. If the repository is inaccessible, the log identifies the missing access without printing credentials.

## Reproduction and tests

Follow the [research replay and browser instructions](research/REPRODUCE.md) for the new tests and statistical reproduction. The legacy audits remain available below.

```sh
python -m tools.baseline
python -m unittest discover -s tests -v
python -m pip install -r requirements-dev.txt
python tests/browser_acceptance.py --url http://127.0.0.1:8934
python tests/study_acceptance.py --url http://127.0.0.1:8934
python tests/all_starts.py --url http://127.0.0.1:8934
python -m tools.audit_study
```

Run these three legacy browser scripts with the application running and Google Chrome installed. They write JSON, CSV and screenshots to `exports/`. The first checks all demo samples and exercises review controls using substituted demo media. The second checks the sealed study replay, its boundary frames and the downloaded files. The third exercises all 72 simulated starts. The final audit independently decodes both study videos, checks four full RGB streams against the locked review, runs the fixed CPU graph again on the 120 samples and verifies delivery times, alerts, delays, misses and exposure against the preserved result. Synthetic test marks never reach the study scorer. The baseline command writes `build/verification/`. If you have the archived AIDER validation image, pass `--validation PATH_TO_IMAGE` to verify the historical example. The expected artifact is documented in [EVIDENCE.md](EVIDENCE.md).

[Demo manifest](protocols/library.json) records clip identities, authors, licenses, time cuts, conversion commands and hashes. Original material remains under its respective licenses. The source commands use FFmpeg 9.0.2. Playback and the normal build use the distributed MP4s and the pinned PyAV decoder. The traffic clip shows post-crash recovery. It cannot measure crash-onset timing. The former Socket.IO clients listened on different events, ran YOLOv8n and drew boxes. The current data path is `flight_lab/media.py` → `flight_lab/model.py` → `flight_lab/engine.py` → `app.py` → `static/player.js` and `static/library.js`. The 1 s sample interval and 0.25 s simulated delivery delay use presentation time. CPU inference, server processing and browser paint timing remain separate.

## Blind study

For an **independent human review**, use [Blind review](http://127.0.0.1:8934/#review). Review each complete flight. In the original and in the crop independently, mark first and last visible frames for every interval of clear inundation of normally dry ground. Pause for the exact decoded pair, step by one frame, use **Through end** for a continuing interval or **Never visible** for none. Check the declaration and choose **Lock marks & score** only when all four judgments are final. Select **Save marks** and **Export results** to download `blind-review.json` and `study-results.json`. Review state is local to this browser and origin. The reviewer must independently attest to a blind review.

The [protocol](protocols/scoring.md) defines A, B, C, missing values, exposure and correctness. The [locked manifest](protocols/study.json) contains event identities, author credits, independence checks and hashes. The [review amendment](protocols/review-amendment.md) authorized blinded AI visual review before inference. It preserves the original evaluation rules and supersedes the human-only reviewer requirement for the published study. The independent human form records its own reviewer type. Its results cannot modify the published study.

For the published study, `python -m tools.blind_frames DIRECTORY` prepared four anonymous RGB streams. Each fresh reviewer saw a single sequence. The coordinator kept the mapping private, checked frame coverage and combined decisions with `python -m tools.seal_review DIRECTORY decisions.json blind-review.json`. Each decision maps a random sequence ID to inclusive frame intervals, number of frames reviewed, evidence, native frame checks and optional uncertain ranges with a reason. The read-only seal was hashed before scoring.

To reproduce the original grading without repeating annotation, download **Locked marks** on the results page as `blind-review.json`. Run the following in the project root with a new output filename.

```sh
digest=$(python -c 'import json; print(json.load(open("protocols/study-result.json"))["review_sha256"])')
python -m flight_lab.study blind-review.json replay.json --sha256 "$digest"
```

The score command rejects changed AI marks. Runtime measurements can differ between machines. Only video PTS enters the experiment delays. **Export results** adds fetch and display measurements for the current browser to the scored JSON. The raw release file retains the original scoring time.

The appearance of U.S. Department of Defense visual information does not imply or constitute DoD endorsement.
