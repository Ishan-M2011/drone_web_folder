# Live site, experiments and reproduction

The primary experience runs on the Mac in this checkout. Open [Live AI Patrol](http://127.0.0.1:8934/) and press **Start patrol**. F01 is a single camera pass at Rolling Fork. It contains two reviewed events. The original model missed both. This difficult example stayed first. Try F16 for a flood that confirmed and F18 for a flood that did not. Results remain hidden until each recording finishes. The inventory and research pages disclose incident descriptions.

## What the software does

* [Live AI Patrol](../flight_lab/live.py) uses the real pilot path and fresh CPU ONNX calls. The browser plays a verified MP4 or WebM. The [decoder](../flight_lab/recordings.py) samples display timestamps without assuming constant frame rate or deriving time from network delivery. The player can fall back to sampled images and pauses to let inference catch up. Inspect inference pauses the flight and exposes the original RGB checksum, exact selected input PNG, UTC time, raw five-way vectors, latency and temporal state. A live source PNG can be saved while paused. Flight JSON includes the measurement history. Raw vectors, image hashes and comparisons can be checked without accessing the weights.
* [Confirmation](../flight_lab/observations.py) keeps separate class streaks and checks spatial overlap. The default uses the unchanged center crop and two observations at 75% or higher. Delivery adds 0.25 seconds on the recording clock. Two negatives rearm a class. Simultaneous categories can alert independently. Adjacent same-class events can merge. A follow-up delivery for the same reviewed event counts as a duplicate. Notification cards have no external destination.
* [Autonomous Search](aerial.md) and Compare Algorithms use independent fixed-grid, Bayesian greedy and MCTS trajectories with A*. Their observations are reconstructed from historical orthophotos. A route changes the camera pixels and the coverage map. The planner receives geometry, time and observed scores. It cannot query any annotation. The planner prior stays uniform outside Seattle. The [Seattle call study](seattle.md) remains in the archive. The risk colors show relative model-based priority, with assumed sensor reliability. They have no validated interpretation as local incidence rates.
* Physical Prototype saves a browser-local profile. Record a stationary measurement source before marking a field measured. Defaults are estimates. Field of view, tilt, camera position, resolution and sensor uncertainty affect imaging. Speed, acceleration and delay affect which views fit the time budget. The [bench calibration workflow](design.md) is preserved. These settings do not alter an already recorded flight. No vehicle was connected or flown.
* [Optional detection](detectors.md) shows genuine person proposals and overlapping tracks on the analyzed still. The original scene classifier supplies no coordinates. One Austin box landed on a backboard. Water proposals and the separate supplied-track action experiment cannot establish a person needs assistance. The traffic head trained for a fixed camera is excluded from patrol. [Model audit and candidate assessment](models.md).
* [Research Results](http://127.0.0.1:8934/#research) provides written reports plus the available local structured summaries. Timestamps, misses, review sources, uncertainty and false alarms are retained. The [archive](http://127.0.0.1:8934/archive#overview) preserves generated scenes, weather controls, regressions, historical composites and precomputed predictions. The archived review form lets the reader retrieve the sealed **blinded AI visual review** without certifying human review. New human marks stay separate.

## What changed in the evidence

| Question | Result | Interpretation |
| --- | --- | --- |
| Did wider views help on development footage? | 1/4 events with center, 3/4 with two scales. Both had 1/4 timely. | The two extra deliveries came at 30.25 s. [Diagnostics](live-findings.md) include other transformations, blur, light, sampling, compression and tracking. |
| Did it transfer to six historically studied recordings? | Both 2/6 within 30 s, four misses. False alerts rose from 0 to 2 over 75 s of reviewed negative footage. | Both hits came from one Minnesota flood. Clustered paired p = 1. Keep center as the baseline. [Protocol](live-protocol.md). |
| What happened on two unseen recordings? | One Ill River miss for each method, zero Austin alerts. | Both predicted flood at 0 s but failed confirmation. [New review, exact crop boundaries and latency](flood-followup.md). |
| Did search policies expose different images? | All 30 map and seed groups had distinct paths. Mean ground coverage was 12.55%, 13.71%, 15.08% for grid, Bayesian and MCTS. AI coverage was 10.66%, 9.60%, 9.77%. | Larger camera coverage need not yield more classified area. [Paired estimates and uncertainty](route-findings.md). |
| What did Houston show? | None of nine routes reached a marked landmark center. The subsequent anonymous frame review found clear flooding elsewhere on seven. Four of seven delivered a correct alert, three within 30 seconds. | This second endpoint was retrospective, with reviewers blinded to the outputs. Three missed after visibility and two lacked a clear opportunity. This is one site. |

The 85% target remains unmet. These are limited pilots. They do not justify expanding to a larger benchmark without more independently labeled locations. The [18 recording entries](real-recordings.md) include seven additions. Source licenses, credits, geographic descriptions, original timestamps, shot boundaries, dimensions and hash locks are in the [inventory](../protocols/recordings.json). [Earlier acquisition review](footage.md) and [the new source audit](real-recordings.md) cover public-safety agencies, university datasets, FEMA, USACE, USGS, DVIDS and Commons. No screened recording met all of the criteria for a redistributable long urban patrol with multiple distinct events and a substantial normal interval. Continuous shots have individual clocks. The edited composite stays labeled in the archive.

## Local build

Use CPython 3.13.5. Keep private files in their existing locations. Start from the development branch and use a separate environment inside this checkout. When the prepared installation already exists, the startup command alone is sufficient.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
export AIDER_BUNDLE="$HOME/AIDER-lab-assets/flight-lab-v1.zip"
export AIDER_RESEARCH_BUNDLE="$HOME/AIDER-lab-assets/research/aider-research-v2.zip"
export AIDER_STUDY_RESULTS="$PWD/build/study-results.json"
.venv/bin/python -m tools.build_site --offline --media "$PWD/assets" --detectors "$PWD/exports/cloud-intake/assembly"
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8934 --workers 1
```

For a fresh source tree set the third variable to the absolute path of the already sealed study file. Point `--media` to the prepared directory containing `aerial/` and `recordings/`. Point `--detectors` to the separate private package containing its receipts or omit the flag. The [model installer](../tools/install_people.py) checks each graph and metadata. All three legacy inputs must be present in offline mode. New media can be restored separately with [the aerial installer](aerial.md) and [recording installer](real-recordings.md). The latter can download publicly available renditions using `--download`. Recreating certain video excerpts requires compatible FFmpeg. An updated upstream file will fail the original hash. Keep the verified local copies.

The core installation includes 11 recordings, the full map collection and the original AIDER CPU classifier. In a clean source tree with the three legacy inputs, `python -m tools.build_site` can fetch the pinned public maps. Add `--download-extras` for the public recording install on a compatible host. Optional private detectors stay off public hosts. Keep media, graphs, credentials, raw study output and generated evidence out of Git.

## Research and verification

Use new names to avoid overwriting original receipts. The quick replay checks the installation before any pilot. Stop to inspect that short run before continuing. The historical controlled experiment has [separate reproduction instructions](REPRODUCE.md).

```sh
.venv/bin/python -m tools.install_recordings --check
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m tools.audit_study
.venv/bin/python -m tools.live_pilot --smoke --name check-1
.venv/bin/python -m tools.live_pilot --name paired-repeat
.venv/bin/python -m tools.live_diagnostics --pilot paired-repeat --name diagnostics-repeat
.venv/bin/python -m tools.score_supplement --name supplement-repeat
```

For route repeats use the separate [staged collection and verification commands](route-findings.md). The two review protocols bind marks to verified footage or camera and crop hashes. A changed geographic pose or timestamp cannot inherit the pixel review. The paired video pilot originally left a rounding residual of about 0.33 microseconds on F01. The dashboard rescore calculates negative exposure from actual frame counts and presentation intervals. F01 has zero reviewed negative time. The original receipt remains unchanged. No classification, hit, miss or false alert changed.

With Google Chrome and Playwright installed in the test environment, run the following from the checkout. The Mac verification used the existing Playwright installation. Each test writes only into its designated ignored output folder.

```sh
url=http://127.0.0.1:8934
python tests/live_browser.py --base "$url" --out exports/local/browser/repeat
python tests/browser_acceptance.py --url "$url" --output exports/local/library-repeat
python tests/research_browser.py "$url" exports/local/research-repeat
python tests/study_acceptance.py --url "$url" --output exports/local/study-repeat
```

### Verification on the Mac

* 92 unit and integration tests passed. The archived Maple Crossing build reproduced all 191 five-score vectors exactly. The original two-flight study reproduced all 120 vectors exactly, over 2,880 decoded frames. The model checksum begins `2c6605dca4ef`. The original checkpoint begins `f1dfdb4f35c2`.
* Desktop Chrome at 1440 px and mobile emulation at 390 px passed the six sections, session proof, playback, exports and archive navigation without page, console or HTTP errors. A 320 px layout check found no horizontal overflow. The source and tensor hashes matched displayed pixels. Consecutive samples changed both source hashes and scores. The active session and partial JSON had no reference labels.
* F01 retained both misses over 53 samples. F16 had one correct delivery at 1.25 s over 27 samples. F18 kept the miss over 18 samples. The E00 overlay matched both returned boxes. Changing the estimated camera width from 960 to 640 changed the preview. Four map layers rendered distinct images. The same starting pose produced 11, 12 and 12 observations with distinct camera sequences. The archived library, AI study, research dashboard, historical simulation and labels passed their own browser checks.
* The full local installation and clean source builds used verified local dependencies and archives. The smaller build replayed the one-worker Render startup locally with port 8935, 11 playable recordings and 73 image files. It passed the browser checks including the export of written reports with no private trial files. Local tests cannot verify the upstream Render network, cloud resource limits or production credentials.

### Hosting boundary

[Render configuration](../render.yaml) keeps automatic deployment off and the production branch on main. Use the pinned Python requirements, the site build above and `python -m uvicorn app:app --host 0.0.0.0 --port $PORT --workers 1`. The app is FastAPI. A service-level start command that still specifies a Gunicorn gevent WebSocket worker will fail. An existing service needs the corresponding settings when a deployment is approved. The local port was bound to loopback during verification. The token and the running production service were left unchanged. No Cloud environment or paid jobs are needed to reproduce these checks.
