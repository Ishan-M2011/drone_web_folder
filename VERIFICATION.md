# AIDER Flight Lab verification

**14 December 2026** · [Tested website revision 60686ff](https://github.com/Ishan-M2011/drone_web_folder/commit/60686ff3f799592538332346e31c5a3324ecdde0) · [Reproduction commands](README.md#clean-build) · [Experiment exports, private ZIP](https://github.com/Ishan-M2011/safety_drone_model/releases/download/flight-lab-assets-v1/aider-experiment-exports-v1.zip)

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

A fresh clone on macOS arm64 with CPython 3.13.5 installed the pinned requirements, downloaded and verified the private ZIP and 88 files, rebuilt the traces and started the Render command locally. Health reported five videos and 72 views. **20 tests passed.** Chrome 158 checked all 138 samples, source and crop identity, scores, alert history, pause, resume, seeking, replay, switching, route settings, JSON/CSV downloads and mobile layout. The review and scoring tests used substitutes. The [Blueprint](render.yaml) passed [schema validation](https://render.com/schema/render.yaml.json). Live Render behavior remains unverified. Deployment needs the private build secret described in the [setup guide](README.md#render-configuration).

The exports ZIP includes the complete run JSON, observation CSVs, `baseline.json`, `acceptance.json`, two screenshots and checksums. In route names, 0 means north, 180 means south, v1 means flood and v2 means wet road. Compare each `saved` file with its `compare` rerun. ZIP SHA-256 is `c30ffb53634a2de4dbc2444de6284b9f9d2b5e7e80478515b971d581ff683972`.

The [reference repository history](https://github.com/Ishan-M2011/safety_drone_model/commits/main/flight_lab_web) records baseline reproduction `b338320`, asset loader `18936fa`, freeze `f25f727`, website `69a1db1`, Chrome checks `781a1a9` and `8a71795`, full tests `5391f63` and release instructions `b7d3dca`.

## Held-out experiment pending human review

Two reserved 60 s flights are ready for [blind review](README.md#blind-study). The [protocol](protocols/scoring.md) and manifest were frozen at 21:18:02 UTC before scoring. Manifest SHA-256 is `f0440cd16785994a3648802dceb270f05516c7625f60bb0df1a1d64fd1e83911`. The control contributes one planned minute. No reserved footage was scored. A human still needs to mark all visible intervals or choose **Never visible** separately for each original and crop. Visibility, correct-alert timing, delays, misses and control false-alert rate remain pending.
