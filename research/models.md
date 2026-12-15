# Vision model audit

These checks use local, private research archives. The website can replay the evidence without PyTorch or OpenCV. Never use a person box to label distress.

## Decision

Keep the original AIDER classifier as a five-class scene baseline. Use the optional one-class land detectors only as person-finding comparators. Their coordinates come from actual detector boxes in the source frame. The scene classifier supplies no boxes. Neither model establishes injury, disappearance or need for rescue. Water, action and fixed-camera traffic results remain separate offline comparisons. No checkpoints were trained or replaced.

## Historical AIDER replay

The [original training program](https://github.com/Ishan-M2011/safety_drone_model/blob/c668701126559ef97772431f407347f691e778a2/archive/original-project/kaggle/aider_optimized/train.py) sorts and shuffles each class independently with seed 42, reserving the first floor of 20% for validation. Replaying [the authors' image archive](https://zenodo.org/records/3888300) produced this inventory.

| Class | Train | Validation | Correct on the current native prediction path |
|---|---:|---:|---:|
| Collapse | 409 | 102 | 76 |
| Fire | 417 | 104 | 98 |
| Flood | 421 | 105 | 100 |
| Normal | 3512 | 878 | 861 |
| Traffic incident | 388 | 97 | 77 |
| Total | 5147 | 1286 | 1212 |

The unmodified CPU validator reproduced **1,212/1,286 = 94.25% top-1**. Normal accounts for 68.3% of validation. Images were split without grouping by flight or event. The prior similarity audit flagged 98 validation images near training examples. Similarity alone does not prove shared events. The score cannot be used as a search success probability.

All run times below are UTC on December 15, 2026. Only file checksums, counters and diagnostics are reported here. Full receipts and generated files remain outside version control.

* 02:43:54–02:44:37 native Ultralytics validator, 02:49:28–02:50:01 native predictor. Both used batches of 16 and returned 1,212 hits with Pillow 12.3.0 and libjpeg-turbo. The 02:51:55–02:52:07 ONNX single-image replay agreed with all 1,286 native winners. The maximum absolute probability difference was 0.00000298, within 0.0001.
* 02:55:27–02:56:40 native predictor then validator. Switching just the Pillow package to 12.0.0 linked with IJG JPEG 9 reproduced **both original JSON files byte for byte**. The predictor produced 1,213 hits, the validator 1,212. The predictor uses Pillow to reopen the quality-85 JPEG thumbnails. The validator reads them with OpenCV. Batch size does not explain this difference.
* Relative to the historical predictor, the current ONNX replay changed three winners. Two ordinary images changed in opposite directions, and traffic image 0356 changed to normal. The affected validation paths are normal/58.jpg, normal/360.jpg and traffic_incident/14.jpg. All three original prepared JPEG hashes matched the older build and differed from the current build. In the current build Pillow and OpenCV agreed on all 1,286 decoded rasters.

| Artifact | SHA-256 |
|---|---|
| AIDER.zip | `5c5c1eb25653642da7ee79ef30dfd3eb82eccaeb1e7a5ee587b3582bf056ba00` |
| AIDER native checkpoint | `f1dfdb4f35c2a2a7bdcc9ca2c5330a8f7527e268ee2eed4559dbc42aa903dd56` |
| Original website ONNX | `2c6605dca4efbce148ffa76c7a3346a2ae262697a4e26469ea7d251c6dac7b7b` |
| Historical validator JSON | `2ce363b82becf50e700ff65fe6852a803b9dff0eed7e0633e55c0a5d4a743701` |
| Historical predictor JSON | `c008dc649e09fea901d1ce3af116e17a6573341e0ba467dfec0ce9a9e325d357` |
| One-class COCO E00 source | `e9ec95b69ebabad97b42590b8b6c80209ba239273075bf6f1491df3748c3d4d7` |
| Local CPU E00 export | `1f8f9247fa851f4df0514754a13d06875676748e516a109ec5e5b163be5ef094` |
| NOMAD + MOBDrone unified source | `39ba1eb91790a8bc642a5a5ea59c06a467c1de359fdad1aaf5fd1cddeb9dabd1` |
| Archived unified ONNX | `edab7d1ca1eb7a36da106788a1ae9933ab48754b7ec3de83f993cd1ee6ba2bd4` |

## Development-only transform results

The [02:52:19–02:52:38 experiment](https://github.com/Ishan-M2011/safety_drone_model/commit/212af04) reproduced **138/138** saved demo vectors exactly with the center crop. Full receipt `transforms.json` has SHA-256 `39c23045a0f6ec8ab4baabca684f32cfeab77d26b1da154faed55a49546e3efa`. Still-image entries count correct top-1 labels. The last column gives additional confirmed demo alerts beyond Aqqala, which alerted at simulated 1.25 s under every transform.

| Transform | Collapse /2 | Fire /3 | Flood /2 | Traffic /2 | Normal /16 | Total /25 | Additional confirmed alerts |
|---|---:|---:|---:|---:|---:|---:|---|
| Original center | 0 | 0 | 2 | 1 | 16 | 19 | None |
| Full stretch | 0 | 0 | 1 | 1 | 16 | 18 | Willamette traffic 30.25 s |
| Padded resize | 0 | 0 | 2 | 0 | 11 | 13 | False flood on bridge 1.25 s and Tainan 9.25 s |
| Mean over tiles | 0 | 0 | 0 | 1 | 16 | 17 | None |
| Strongest non-normal tile | 1 | 1 | 2 | 2 | 14 | 20 | Edmonton fire 6.25 s, Willamette traffic 19.25 and 23.25 s, Tainan mislabeled fire 30.25 s |
| Brightness ×0.75 | 0 | 1 | 2 | 1 | 16 | 20 | None |
| Brightness ×1.25 | 0 | 0 | 2 | 2 | 15 | 19 | None |

The 25 photos include 16 ordinary views from disaster-survey flights and nine visually accepted hazards across eight events, including a staged traffic incident. They were selected from 42 qualified images. The 17 with ambiguous hazard content were excluded by the historical review before this ablation. The earlier broad-label score was 19/42. Neither sample estimates a field rate.

The center crop covers about 56.3% of each demo's width. Original peak nominal scores in Edmonton, Willamette and Tainan were 18.29%, 23.87% and 42.97%. No single observation met the 75% threshold, so reducing confirmations alone cannot fix those failures. In Edmonton at 20 s the original fire score was 0.32%, while a 360×360 tile scored 99.61%. The changed field of view, context and enlarged detail all contribute possible explanations. Tiling recovered six of nine hazards at top-1 while falsely flagging two ordinary photos above threshold. Tainan had only one above-threshold collapse sample even with strongest-tile selection. The second Willamette alert repeats the same recovery scene. The video shows recovery activity, so a nominal traffic prediction does not demonstrate crash onset recognition. No method correctly confirmed Tainan.

## Detector export and scope

The 11,138,156-byte E00 export preserves the original COCO YOLO11n class-zero head before land fine-tuning. At 02:50:59–02:51:55 the check verified all 93 frame hashes, every preprocessed tensor against the native predictor, and 24 reported boxes against current PyTorch, with maximum absolute differences of 0.0002442 source pixels and 0.00000430 confidence. Median ONNX model time was 239.9 ms on this Mac, excluding decoding and postprocessing. This is not a Raspberry Pi measurement.

The first comparison against older CPU records at 02:47:58–02:48:34 failed strict parity. Two confidence ranks swapped, inflating the maximum coordinate difference to 145.64 px by rank. Pairing spatially instead reduced this to 1.65 px but still exceeded tolerance. Counts agreed. Keep both receipts and use the same decoder build for comparisons.

At confidence 0.25 and IoU 0.50 the 93-frame land development set yielded 21 TP, 3 FP, 407 FN for E00, versus 12 TP and 3 FP for the later two-epoch NOMAD-containing land fit. E00 precision of 87.5% coexists with **4.91% recall**. By projected shorter box side on the 1280 input, E00 found 0/300 below 8 px, 6/90 at 8 to below 16 px, 8/23 at 16 to below 32 px and 7/15 at 32 px or larger. This association does not isolate distance from scene, posture or visibility. The sample spans 14 recording groups and only five empty views. These are person instances, not independent victims or successful rescues.

At 02:57:07–02:57:44 switching only Pillow back to the IJG build restored strict E00 agreement with the archived CPU outputs. All 24 boxes retained their ranks, with maximum errors 0.0002442 px and 0.00000203 confidence. At 02:57:45–02:58:10 feeding the same historical JPEGs to one fixed ONNX classifier while changing the decoder reproduced the three AIDER flips exactly. Only 3/1,286 rasters and crops were byte-identical between IJG and OpenCV. The older Pillow route matched all 1,286 historical predictor vectors within 0.0001, with maximum difference 0.00000316. The two offline discrepancies were traced to image-library differences. No inference about the separate Render vector discrepancy follows from these tests.

## Other models and disposition

The original routing file `goal_closeout/land/independent/person_routing.json` selected a unified detector for land and a separate temporal water detector. Both missed the project's historical 50% precision and 80% recall gates. Detection scores measure person or swimmer appearance. They do not identify distress.

| Archived route | Evaluation unit | TP / FP / FN | AP50 |
|---|---|---:|---:|
| NOMAD + MOBDrone unified | 288 NOMAD tiles from two actors | 42 / 67 / 102 | 28.17% |
| NOMAD-only | Same 288 tiles | 39 / 88 / 105 | 23.97% |
| Temporal water | 600 water frames, 16 groups | 189 / 253 / 514 | 22.20% |
| Water specialist | Same water frames | 243 / 2,337 / 460 | 15.84% |

At 02:58:11–02:59:00 the archive audit recomputed all seven archived precision–recall curves' AP50 and operating counts. Both archived exports matched their own pipeline receipts on count in all 18 listed cases. A new CPU replay of the 288 previously scored NOMAD tiles using the unified ONNX produced 42 TP, 66 FP and 102 FN at the locked cutoff, one fewer FP than the archived GPU comparison. It found **0/48, 8/48 and 34/48** at 10, 30 and 90 m respectively. These two actors show the reverse of the expected distance trend. Repeated images, target scale, pose and backgrounds limit generalization. The original GPU and current CPU results are both retained.

On the newer 268-view swimmer development set with 320 people and 77 empty views, the adapted epoch-five CPU scores gave 145 TP, 282 FP, 175 FN. The COCO initialization had 95 TP and 99 FP, while COCO epoch six had 31 TP and 110 FP. These are different experiments from the 600-frame reserve. Do not merge denominators or choose a threshold on the reserve.

**Video experiments.** Recounting all temporal output probability vectors gave 1,944/2,693 correct across five Aeriform recording groups (72.19%, macro F1 57.45%). Walking contributed 1,307 samples. Running was 0/7 and lying was 61/61, with 11 other actions mislabeled lying. These labels cannot establish medical status. TU-DAT yielded 7/14 across seven paired recording groups, only 1/7 anomalies recognized and 6/7 ordinary clips rejected.

The independent field check of the saved Aeriform pipeline got 0/3 actions right. Its candidate got 1/3. Both missed the standing track at NTU and labeled a Baylands runner as walking. Only the candidate recovered the Ohio walking event. The original temporal model was evaluated with supplied person crops, a substantially easier task than acquiring and tracking a body. The newer field labels contain actions, with no known emergency outcome.

The later R3D-18 traffic correction selected epoch 14 on fixed-camera development data. On the 64-window final file, 58 ordinary sliding windows and one verified contact have direct labels. Four qualitative cases and a timing scan supply no additional independently labeled contact. The model missed the one verified contact, and routine positives decreased from 48/58 to 43/58. Overlapping windows do not represent separate incidents. The VIDI download report lists 4,533 valid candidate clips but zero downloads from 80 attempts. The empty manifest and later metadata probes supply no validated VIDI model or traffic accuracy.

The video and water measurements above were recomputed from saved probabilities, detections and score curves or read from hash-linked field decisions. Only the AIDER, unified NOMAD and one-class E00 model evaluations here ran new inference. Checkpoint presence and score consistency alone cannot establish real-world reliability. See the [research run source](https://github.com/Ishan-M2011/safety_drone_model/tree/12968c45bc9cc49405b808f7947e66fba3ff1b09/flight_lab_web) and the retained offline `archives.json` for model and prediction hashes.

## CPU replay

The initial detector command records the historical parity failure and exits nonzero with the default Pillow build. Continue with the current-native and older-library controls below to reproduce its resolution. The optional offline audit uses Python 3.13 with NumPy 2.4.6, Pillow 12.3.0, OpenCV 5.0.0.93, ONNX Runtime 1.32.0, ONNX 1.23.2, PyTorch 2.13.0, torchvision 0.28.0 and Ultralytics 8.4.92. The original archive paths below are relative to the operator's home directory. Substitute equivalent paths for an independent copy. Keep output files outside Git. Choose a fresh output folder each time to preserve evidence.

```sh
out="$HOME/AIDER-lab-assets/model-work"
cycle="$HOME/drone_project-full-cycle/training_results/emergency_search/full_cycle"
records="$HOME/Library/Mobile Documents/com~apple~CloudDocs/drone_project/training_results/emergency_search"
zip="$HOME/drone-aider-accuracy-cache-20261129/AIDER.zip"
mkdir -p "$out"
export OMP_NUM_THREADS=2 VECLIB_MAXIMUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 YOLO_AUTOINSTALL=false YOLO_OFFLINE=true
# On this Mac the local environment supplies ONNX packages to the existing CPU stack.
export PYTHONPATH="$HOME/.aider-flight-lab-venv/lib/python3.13/site-packages"
nice -n 12 python3 -m tools.model_audit --output "$out/detector.json" detector "$cycle/land" "$out/land-e00.onnx"
nice -n 12 python3 -m tools.model_audit --output "$out/classifier.json" classifier assets/emergency_verified.onnx "$zip" "$records/cross_site_improvements_20261127/aider"
```

To reproduce the two native AIDER receipts, set `source` to an original research checkout containing the scripts at `c668701` and set `checkpoint` to the original `emergency_best.pt` or a byte-identical copy. The native scripts check this file's hash. The export check compares both the historical detector scores and a new CPU invocation on exactly the same tensors. Maximum tolerances remain 0.05 source pixel and 0.0001 confidence for reported detections in score order.

```sh
source="$HOME/drone-land-successive-src/drone_kaggle_training/aider"
checkpoint="$HOME/drone-successive-dev-cache/marshall/ordinary-inputs/historical.pt"
mkdir -p "$out/historical"
ln -s "$zip" "$out/historical/author-original.zip"
nice -n 12 python3 "$source/historical_validation.py" "$checkpoint" "$out/historical"
nice -n 12 python3 "$source/frozen_replay.py" "$checkpoint" "$out/historical" historical
nice -n 12 python3 -m tools.model_audit --output "$out/detector-current.json" detector "$cycle/land" "$out/land-e00.onnx" --fresh
nice -n 12 python3 -m tools.model_audit --output "$out/classifier-current.json" classifier assets/emergency_verified.onnx "$zip" "$records/cross_site_improvements_20261127/aider" --current "$out/historical/historical-scores.json"
```

## Transform protocol

Only the 25 previously visually accepted external images and five original demo excerpts enter this comparison. The code pins the panel manifest, library and every source by SHA-256. These development cases were seen before. Do not use them as a new independent test or as the basis for changing the deployed threshold.

Compare the original 224-pixel center crop with bilinear full-frame stretch, a padded full-frame resize (RGB 114), two brightness multipliers applied before the center crop (0.75 and 1.25), and square tiles of side 2/3 the shorter source dimension with at least 25% overlap. Compare the mean tile vector against the entire vector from the tile with the highest individual non-normal class score. The latter has more opportunities to generate false positives. The grid depends only on image size. A tile never supplies a ground location. The clip names are scenario descriptions, not independent labels for each second.

```sh
# Use the website environment with PyAV, after restoring baseline assets.
env -u PYTHONPATH nice -n 12 .venv/bin/python -m tools.transforms "$records/cross_site_improvements_20261127/aider" "$out/transforms.json"
```

The five excerpts are sampled at integer presentation seconds starting at zero. Preserve the original decision rule of two consecutive same-category non-normal winners at confidence ≥0.75, a nominal 0.25 s simulated delay and one alert at the confirming sample. The recorded CPU times do not change that fixed simulated clock. A still image supplies only a class prediction.

## Legacy image-library control and archive checks

The recovered land encoding audit identified an older Pillow build. Re-run both original AIDER scripts with only that package switched, retaining the same interpreter, model, source archive and batch size. Use separate folders for all receipts. The commands below reference this Mac's existing Pillow 12.0.0 linked to IJG JPEG 9. The default build uses Pillow 12.3.0 with libjpeg-turbo 3.1.4.1.

```sh
mkdir -p "$out/ijg-native" "$out/ijg"
ln -s "$zip" "$out/ijg-native/author-original.zip"
ln -s /opt/anaconda3/lib/python3.13/site-packages/PIL "$out/ijg/PIL"
export PYTHONPATH="$out/ijg:$PYTHONPATH"
nice -n 12 python3 "$source/frozen_replay.py" "$checkpoint" "$out/ijg-native" historical
nice -n 12 python3 "$source/historical_validation.py" "$checkpoint" "$out/ijg-native"
nice -n 12 python3 -m tools.model_audit --output "$out/land-ijg.json" detector "$cycle/land" "$out/land-e00.onnx"
nice -n 12 python3 -m tools.model_audit --output "$out/aider-ijg.json" classifier assets/emergency_verified.onnx "$zip" "$records/cross_site_improvements_20261127/aider" --current "$out/ijg-native/historical-scores.json"
nice -n 12 python3 -m tools.model_audit --output "$out/archives.json" archive "$records" "$cycle" "$HOME/aeriform-tracking-cache-20261130"
```

The archive check verifies the original land and water checkpoint identities and sealed archives, recomputes their precision–recall curves' 101-point interpolated AP50 and locked operating points, and runs the archived unified ONNX person detector on all 288 previously evaluated NOMAD crops. The older detector uses a 960-pixel long edge, stride-32 padding, NMS IoU 0.60 and the original land confidence cutoff. The newer E00 profile keeps a fixed square 1280-pixel letterbox, confidence 0.25 and NMS IoU 0.50. Source-pixel box matching is one-to-one in descending confidence order at IoU ≥0.50.
