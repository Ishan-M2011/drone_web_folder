# Earlier systems in the local comparison

All four scene classifiers run on the current RGB image. The application opens the original, read-only files. The historical CSVs below supply benchmarks and regression assertions only. A classifier's crop marks the extent of the image it saw. These classifiers provide no incident coordinates.

## Identifying the models

| System | Local model | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| AIDER | `assets/emergency_verified.onnx` | 6,163,270 | `2c6605dca4efbce148ffa76c7a3346a2ae262697a4e26469ea7d251c6dac7b7b` |
| Additional LADI component | `model.safetensors` | 94,116,688 | `5ff777c9d1580eb5bd2f03d0dc5318bdfa77876d49ee1cda14ed70d9c3f47e76` |
| Generation 1 | `exports/mnv3/exported/best.onnx` | 6,097,439 | `45286090d3120af42c96f8a9645083b1af176945309a8117b12bec4479a59c73` |
| Generation 2 | `exports/gen2/exports/weighted-448.onnx` | 6,109,883 | `edd150e9f8ec1491c8eb1df19e884ee758144696cdd29054bdb605e63309be33` |

The LADI files are in `~/Downloads/AIDER-CPU-20261216/models` on this Mac. To reuse an existing copy elsewhere, set `AIDER_LADI_DIR` to the directory containing the weights, `config.json` and `preprocessor_config.json`. All three must match the MITLL LADI v2 Small revision pinned in `research/mnv3/evaluation/paired.py`. The worker verifies each hash before first use. It reads only the expected FP32 weights and JSON. It never runs code from the model directory. The CPU PyTorch module comes from the existing local installation via `AIDER_STUDY_PACKAGES`. The unchanged AIDER ONNX export is shared by the two baselines.

## Decision rules

**AIDER** resizes the short edge to 224 px with bilinear interpolation, takes the center square with rounded offsets and scales NCHW FP32 RGB by 1/255. The probabilities describe collapse, fire, flood, normal and traffic, in that order. Its original default alert requires the same emergency to win at least 75% confidence twice in succession. See `flight_lab/model.py` and `flight_lab/observations.py`.

**Improved AIDER + LADI** follows `research/mnv3/evaluation/{paired,challenge,metrics,evaluate}.py`. It runs two passes on different views of the same source frame.

1. AIDER sees the image reduced to a width of 160 px, then restored to its original size before its usual preprocessing. Both resizes are bilinear.
2. LADI sees the native image resized bilinearly to a 448 px short edge, then cropped to the center 448 px square with floor offsets. Its NCHW FP32 RGB input spans −1 to +1. The fixed BiT network returns 12 independent sigmoid scores. Only `flooding_any` drives flood decisions. The implementation in `flight_lab/previous.py` standardizes the convolution weights once in working memory and reuses them.

A frame counts as flooded at a LADI score of at least 0.97. Otherwise the reduced AIDER winner supplies the frame label, with a flood winner treated as normal. Its normal score belongs solely to AIDER. The combined scores need not sum to one. Flood confirmation runs independently of the other three emergency checks. Those require the reduced AIDER winner at 0.75 or above, then at 0.55 or above. Two qualifying observations confirm an alert. Two consecutive misses rearm that class. Cooldown is 30 seconds on video and zero on maps. The default simulated delivery is 0.25 seconds after confirmation and expires beyond the trial limit. For edited or interrupted inputs the later `research/gen2/alerts.py` rule clears pending evidence on a shot change or gap over 1.55 seconds on video or 10 seconds on routes.

**Generations 1 and 2** use the original `g1` and `primary` controls from `research/gen3/runtime.py` and `exports/gen3/decision.json`. Both use bilinear `ImageOps.pad` with RGB (114, 114, 114) and ImageNet normalization. The order below is flood, fire, collapse and traffic. Each task has its own sigmoid output.

| Control | Square input | Frame thresholds | Confirmation thresholds | Consecutive observations |
| --- | ---: | --- | --- | ---: |
| Generation 1 | 320 | 0.14, 0.50, 0.50, 0.50 | 0.14, 0.50, 0.50, 0.50 | 2 |
| Generation 2 | 448 | 0.30, 0.61, 0.36, 0.31 | 0.75, 0.65, 0.55, 0.65 | 5 |

The second control applies the fitted per-task logit scale and offset from `exports/gen2/decision.json` before its sigmoid. Both controls use two misses to rearm and a 30-second cooldown in the Generation 3 comparison, including on routes. The earlier Generation 1 route study used zero cooldown. The separate `hires-384.onnx` control is also a component of Generation 3's selected `region` system.

## Keep the historical panels separate

The six historical recordings in `exports/mnv3/delivery/website/recording_metrics.csv` include six events and 75 seconds of reviewed normal video. AIDER recognized 2/6 within 30 seconds with 40% alert precision. AIDER + LADI recognized 4/6 within 30 seconds with 50% precision. Each had zero false alerts. Generation 1 recognized 3/6, including two within 30 seconds, with 50% precision and two false alerts. The normal exposure here is too short to establish a low false-alert rate. The separate `latency.csv` recording benchmark covers all 1,102 observations.

In `exports/gen2/independent/event-summary.csv`, the `primary` model with the revised policy recognized 31/49 events, 28 within 30 seconds. The alert counts were 33 correct encounters, 52 false, 11 duplicate and 37 unknown. Scored precision was 33/96.

The local model cards for Generations 1 and 2 use the **same 19-event drone panel** as Generation 3, from `exports/gen3/tests/alerts.csv` and `macro.csv` with scope `uav`. Generation 1 recognized 19/19, 15 within 30 seconds, with 4.39% precision, 23.05% frame macro F1 and 58.14 false alerts per normal hour. Generation 2 recognized 13/19, nine within 30 seconds, with 10.45% precision, 21.77% frame macro F1 and 17.81 false alerts per normal hour.

## Integration verification on this Mac

- `tests/test_previous.py` replayed 18 recordings (1,102 observations) and rebuilt 90 georeferenced routes (1,031 camera poses). The RGB digests and every reduced AIDER probability and LADI flood score agreed with `exports/gen2/historical/baseline-raw.csv`. Maximum absolute error was zero. Frame decisions and all 16 recording alerts and 31 camera alerts agreed with the Generation 1 website tables, including first evidence, confirmation and delivery times. A direct check against `paired.Original` and `challenge.LocalLadi` on P02 and P03 at 0 and 1 seconds also matched all five AIDER and 12 LADI outputs exactly.
- The measured median/mean AIDER + LADI processing time was 110.33/115.04 ms on recordings and 108.66/111.81 ms on poses. This measures the local adapter with one PyTorch thread and the existing ONNX session. It excludes video decoding, camera generation, interprocess transport and browser display.
- `tests/test_gen3_equivalence.py` independently instrumented the original Engine and compared 42 model observations across eight recipes on the same eight native P02/P03 frames. All 102 ONNX calls agreed on input tensor and raw output hashes. The test compared input pixels, logits, task probabilities, trained map outputs (120, including water and flame), vehicle boxes (34), linked track IDs (10 frame-to-frame matches), thresholds, five review flags and eight confirmations. The original private JPEG path also matched all 18 timestamps in `ill-river` with a test cut at 9 seconds. This checks implementation agreement, independent of recognition accuracy.

Run the short checks from the website root with the local research installation available. The full AIDER + LADI replay also needs the private archive and CPU PyTorch on the interpreter path.

```sh
export PYTHONDONTWRITEBYTECODE=1
.venv/bin/python -m unittest discover -s tests -p 'test_gen3_equivalence.py'
.venv/bin/python -m unittest discover -s tests -p 'test_previous.py'
AIDER_LADI_PARITY=1 AIDER_LADI_MAP_PARITY=1 nice -n 15 .venv/bin/python - <<'PY'
import sys, unittest
from flight_lab.generations import EXTRAS
sys.path.append(str(EXTRAS))
suite = unittest.defaultTestLoader.discover("tests", "test_previous.py")
sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
PY
```
