# AIDER Flight Lab verification

This page preserves the original verification and two-flight study. The [expanded research report](research/REPORT.md) covers the subsequent simulator, patrols, uncertainty analysis and deployment checks.

**14 December 2026** · [Original website verification 60686ff](https://github.com/Ishan-M2011/drone_web_folder/commit/60686ff3f799592538332346e31c5a3324ecdde0) · [Reproduction commands](README.md#clean-build) · [Original experiment exports, private ZIP](https://github.com/Ishan-M2011/safety_drone_model/releases/download/flight-lab-assets-v1/aider-experiment-exports-v1.zip)

## Historical evidence

The [original records](EVIDENCE.md) report **94.25%** AIDER top-1 validation accuracy after three epochs. The 5,147 training and 1,286 validation images came from a per-class 80/20 split with seed 42. Events could overlap. The CPU export matched 10/10 winners on identical crops, with maximum absolute error **7.75 × 10⁻⁷** across all 50 scores. Nine references came from training and one from validation. These are historical checks. Training stayed paused.

## Independently reproduced

The checkpoint and ONNX hashes matched their full recorded values. The installed and distributed ONNX files matched byte for byte. The website uses the [pinned input code](flight_lab/model.py) unchanged. The archived AIDER validation flood image scored **98.7088%** flood in a separate local check.

[All four original comparisons](EVIDENCE.md#maple-crossing) and four reruns yielded the same observation sequences and outcomes. North used `14155c9` and south used `c668701`. The new executions use the latter engine with shared confirmation logic. All 72 rendered views ranked normal highest. The five scores matched exactly at **191/191** archived observations. Only **9/20** evaluator-visible views scored higher for flood than their matched wet-road controls.

| Flood departure and strategy | First visible in frame | First visible in crop | Correct alert |
|---|---:|---:|---|
| North · fixed grid / Bayesian greedy | 0.00 s | 5.90 s | Timeout at 90 s |
| North · MCTS | 0.00 s | 10.80 s | Timeout at 90 s |
| South · fixed grid / MCTS | 5.90 s | 5.90 s | Timeout at 90 s |
| South · Bayesian greedy | 12.80 s | 12.80 s | Timeout at 90 s |

Each strategy used A*. All six flood flights timed out. Six controls produced **0 alerts in 9 simulated minutes**. The historical evaluator requires 31 of 6,144 full-frame first-hit rays. The additional [geometric crop estimate](flight_lab/scenery/coverage.py) counts any flood hit at 224 × 224 pixel centers before interpolation.

At 5.90 s, coverage fell from 12.7% to 1.7% and the flood score was 0.00240%. At 12.80 s, coverage rose from 28.9% to 43.3%. Chrome verified the JPEG `dd0e41d6817d3f54d72e.jpg`, exact crop and five scores. They stayed pending through 13.04 s. At 13.05 s, normal won with 99.5285%, flood scored 0.01124% and the streak reset to zero. Cropping explains some lost evidence. The second observation shows recognition can fail even with substantial coverage. A synthetic appearance effect remains a hypothesis.

## New demo observations

| [Recorded excerpt](protocols/library.json) | Samples | Winning classes | Confirmed alerts |
|---|---:|---|---|
| Aqqala flood | 27 | 27 flood | One flood at 1.25 s |
| Edmonton yard fire | 24 | 24 normal | None |
| Tainan earthquake response | 31 | 29 normal, 1 collapsed building, 1 fire | None |
| Willamette Highway truck recovery | 34 | 34 normal | None |
| Siuslaw River Bridge | 22 | 22 normal | None |

The flood confirmation used captures at 0 and 1 s, delivered at 0.25 and 1.25 s. These are excerpt presentation times. Flood onset and human visibility were not annotated for the demo. The truck footage shows recovery. These five selected excerpts cannot estimate held-out accuracy.

## Verification and handoff

A fresh clone on macOS arm64 with CPython 3.13.5 installed the pinned requirements, downloaded and verified the private ZIP and 88 files, rebuilt the traces and started the Render command locally. Health reported five videos and 72 views. **20 tests passed.** Chrome 158 checked all 138 samples, source and crop identity, scores, alert history, pause, resume, seeking, replay, switching, route settings, JSON/CSV downloads and mobile layout. The initial review tests used substitutes. The completed study checks are below. The [Blueprint](render.yaml) passed [schema validation](https://render.com/schema/render.yaml.json). Live Render behavior remains unverified. Deployment needs the private build secret described in the [setup guide](README.md#render-configuration).

The exports ZIP includes the complete run JSON, observation CSVs, `baseline.json`, `acceptance.json`, two screenshots and checksums. In route names, 0 means north, 180 means south, v1 means flood and v2 means wet road. Compare each `saved` file with its `compare` rerun. ZIP SHA-256 is `c30ffb53634a2de4dbc2444de6284b9f9d2b5e7e80478515b971d581ff683972`.

The [reference repository history](https://github.com/Ishan-M2011/safety_drone_model/commits/main/flight_lab_web) records baseline reproduction `b338320`, asset loader `18936fa`, freeze `f25f727`, website `69a1db1`, Chrome checks `781a1a9` and `8a71795`, full tests `5391f63` and release instructions `b7d3dca`.

## Held-out experiment · completed 14 December 2026

**Annotation source** — blinded AI visual review. [Open the local results](http://127.0.0.1:8841/#results) · [Study exports, private ZIP](https://github.com/Ishan-M2011/safety_drone_model/releases/download/flight-lab-assets-v1/aider-blind-study-v1.zip) · [Reproduction](README.md#blind-study)

The [protocol](protocols/scoring.md) and [manifest](protocols/study.json) were frozen on 14 December at 21:18:02 UTC, SHA-256 `f0440cd16785994a3648802dceb270f05516c7625f60bb0df1a1d64fd1e83911`. The investigator authorized a [reviewer amendment](protocols/review-amendment.md) before inference. Four fresh visual reviewer contexts each received one anonymous sequence with frame indices and presentation times. They had no scenario labels, model outputs, prior findings or cross-view judgments. They inspected all 1,440 frames per sequence in contact sheets or individually. Original overviews were reduced for screening. Boundary checks used native 960 × 540 PNGs and the exact 224 × 224 crops, including adjacent frames. All intervals below include both endpoints.

| 60 s study excerpt | Uncertain frames and PTS | Clear frames and PTS |
|---|---|---|
| [Minnesota River approach](https://commons.wikimedia.org/wiki/File:Minnesota_River_Flooding_6-30-2024_Drone_Footage_Hwy_41.webm) · original | 285–359 · 11.875–14.958 s | 360–1439 · **15.000–59.958 s** |
| Same approach · crop | 280–455 · 11.667–18.958 s | 456–1439 · **19.000–59.958 s** |
| [Monongahela River navigation lock](https://www.dvidshub.net/video/946245/b-roll-drone-footage-john-p-murtha-locks-and-dam) · original and crop | None | Never visible in either view |

The approach gradually revealed water over the roadway and among roadside trees. Drainage, reflections and the obscured bend made the earlier views ambiguous. The control showed ordinary river and spillway water. The 4.00 s difference reflects two independent visual judgments. Its precise size is sensitive to the visibility criterion. The 24 fps times are relative to excerpt start. Add 36 s to locate an approach frame in the source recording.

**1 of 1 flood flight detected, 0 misses.** Two flights were evaluated. The only confirmed alert was correct. The normal flight produced **0 false alerts in 1.00 minute**, or **0.00/min**. There were no early or wrong-class confirmed alerts, no misses with a visible crop, no never-visible crop misses and no unresolved crop misses.

| A · first original | B · first crop | C · correct alert | B−A | C−B | C−A |
|---:|---:|---:|---:|---:|---:|
| 15.00 s | 19.00 s | **30.25 s** | 4.00 s | 11.25 s | **15.25 s** |

At 2 s, the flood score reached 94.64% before clear visibility. It dropped to 70.95% on the next capture, resetting the streak. At 15 s the score reached 75.06% but fell to 71.65% at 16 s. At 19 s normal won with 99.92%. The confirming pair came from captures at 29 and 30 s with flood scores of 93.30% and 99.35%. Their scores arrived at 29.25 and 30.25 s. The latter triggered delivery. The control's single traffic-incident winner at 12 s scored 46.38% and produced no alert.

**Lock and audit.** On 14 December Central time the combined marks were locked at 18:32:58, saved to the private release at 18:33:04 and verified before scoring began at 18:33:12. The [locked review](https://github.com/Ishan-M2011/safety_drone_model/releases/download/flight-lab-assets-v1/blind-review.json) has SHA-256 `c655a8534d051a3aa2bcf1ec8731f26b2005d2e565a28b6f68aa344443bfdec2`. The [scored replay](https://github.com/Ishan-M2011/safety_drone_model/releases/download/flight-lab-assets-v1/study-results.json) and both hashes are pinned in [study-result.json](protocols/study-result.json). The [scoring revision](https://github.com/Ishan-M2011/safety_drone_model/commit/bd9a841edacbd66eac0c8c897d59a3ffa6a06fd1) preserves the launch instructions and reviewer rules.

A separate decode verified all 2,880 presentation timestamps and all four RGB sequence hashes. A second CPU pass reproduced the 120 five-score vectors exactly. Chrome checked the published JSON, CSV, lock hash, original/crop boundary controls and mobile layout. On this Mac the original scoring took 7.611 s. The included browser session took 10.0 ms to load and parse the saved results and 64.4 ms to reach the next display cycle. These wall times do not enter A, B or C.

**Limits.** The two 2024 recordings postdate AIDER v1. Both are separate from the development clips. An earlier view of the same landscape in training cannot be ruled out. Sites, weather and pilots differ. With one flood, one minute of control footage and no independent human validation, these results cannot estimate general accuracy or a reliable long-run false-alert rate.

The 23 automated checks include modified-mark rejection, missing reviewer information and uncertain visibility. Chrome exercised the 9 start cells, 4 headings and 2 environments across all three strategies. The resulting 216 regression flights share one neighborhood and are excluded from the original experiment counts.
