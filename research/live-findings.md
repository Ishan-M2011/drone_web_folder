# Why live video alerts failed

**Both fixed methods caught 2 of 6 evaluation event appearances, all from the same Minnesota flood.** The two-scale scan improved sample accuracy by 12.6 percentage points, but added two false flood alerts and one duplicate. Keep the center crop as the reference. Neither method met the 85% goal or showed reliable transfer across sites.

The [pilot protocol](live-protocol.md) separated five development excerpts from six historically studied evaluation excerpts. Neither group establishes performance on previously unseen incidents. All visibility marks came from the existing **blinded AI visual review**. These pilots replay the camera paths that the original pilots flew. They test recognition and timing along those paths. They cannot compare route choices.

## Five development recordings

At each one-second presentation timestamp the verified AIDER graph read real pixels. Its five scores describe a whole scene and provide no coordinates. The rule required the same emergency class to win at ≥0.75 in two consecutive observations with overlapping views (intersection over union ≥0.10). Simulated delivery added 0.25 s. Two consecutive negatives rearmed a class. All four clear events began at 0 s in both the source and the locked center-crop review.

| Recording | Correct center winners | Peak reference score | First correct winner, center | First delivery, center | First delivery, two-scale |
|---|---:|---:|---:|---:|---:|
| Tainan collapse | 1/31 | 0.430 | 28 s | Miss | 30.25 s |
| Edmonton fire | 0/24 | 0.183 | None | Miss | Miss |
| Aqqala flood | 27/27 | 1.000 rounded | 0 s | 1.25 s | 1.25 s |
| Siuslaw River Bridge, ordinary | 22/22 | 1.000 rounded | 0 s | No alert | No alert |
| Willamette Highway truck recovery | 0/34 | 0.239 | None | Miss | 30.25 s |

The low peak scores in all three center-crop misses explain why moving the cutoff to 0.55 achieved nothing. A causal three-sample mean, single-observation confirmation and doubling cadence to 2 Hz also recovered no events. Single confirmation moved the flood delivery to 0.25 s and 2 Hz to 0.75 s. The faster trial classified 100/276 samples correctly, the same fraction as 50/138 at 1 Hz.

| Development view | Correct samples | Hits / 4 | Within 30 s / 4 | False alerts | Median model ms per observation |
|---|---:|---:|---:|---:|---:|
| Center | 50/138 | 1 | 1 | 0 | 4.38 |
| Full frame stretched to square | 56/138 | 2 | 1 | 0 | 4.42 |
| Three overlapping squares | 54/138 | 3 | 1 | 0 | 12.97 |
| Two-scale, full plus three squares | 54/138 | 3 | 1 | 0 | 17.35 |
| Center plus eight smaller squares | 96/138 | 3 | 3 | 1 | 38.63 |

The two-scale scan recovered Tainan and Willamette 0.25 s beyond the deadline. It misclassified 7/22 ordinary samples without confirming an alert. The small regions recovered Edmonton at 7.25 s and Willamette at 18.25 s but missed Tainan. During Tainan they produced a false traffic alert at 5.25 s and an uncertain fire alert at 30.25 s. Each view can independently support an alert. Sample accuracy uses the displayed view with the strongest emergency score. Model times sum graph execution per observation and exclude video decoding, display and delivery.

## What the pixels support

The [source manifest](../protocols/library.json) gives 960 × 540 frames. [Preprocessing](../flight_lab/model.py) resizes RGB to 398 × 224 and keeps columns 87 through 310 inclusive, about x = 210 to 750 in the original. Only 56.3% of the frame area remains. The following visual estimates are post hoc inspections of the opening images, independent of the locked marks used in scoring.

* In Edmonton the flames fall left of the crop, with smoke still at its edge. Fire scores on the first image were about 0.00000009 for center, 0.000097 for the left 540-pixel square and 0.350 for the upper-left 324-pixel square. At 20 s the center scored 0.0032, the left square 0.0434 and a 324-pixel square starting at (212, 216) scored 0.998.
* In Willamette the truck already spans roughly 136/224 pixels horizontally in the center input. The initial traffic score was 0.025 there and 0.826 in one inset. A large visible object alone did not secure a correct scene label or confirmation.
* In Tainan the distant tilted structure spans roughly 52 × 21 pixels in the center input amid dense buildings. Its opening collapse score was 0.00014. In Aqqala water surrounds housing across much of the view. At Siuslaw the bridge crosses water within its banks. The unmodified center distinguished these two water scenes throughout.

The 324-pixel windows increase apparent linear size by 1.67× relative to 540-pixel windows while changing context and location. These observations cannot isolate scale or identify the pixels that drove a prediction. Approach, orbit and pullback views also change angle and subject size together. The clips have no calibrated camera pitch, above-ground altitude or range for these observations. An altitude threshold would be speculative.

## Paired sensitivity checks

A new one-thread CPU replay matched 138/138 source images, model inputs, winners and delivery sequences. Across all 690 original scores the largest absolute difference was 0.000000626. Five additional passes each changed one image property before the original preprocessing. The same timestamps, annotations and confirmation rule were used throughout. These are exploratory stresses on development footage only.

| Change to source | Changed winners / 138 | Correct / 138 | Events delivered / 4 | Aqqala delivery | Additional errors |
|---|---:|---:|---:|---:|---|
| None | 0 | 50 | 1 | 1.25 s | None |
| Brightness ×0.5 | 2 | 49 | 1 | 1.25 s | None |
| Brightness ×1.5 | 19 | 40 | 1 | 1.25 s | One false flood |
| Bilinear to 160 × 90 and back | 58 | 79 | 3 | 15.25 s | One duplicate |
| Horizontal 19-pixel box blur | 8 | 51 | 1 | 15.25 s | None |
| JPEG quality 20, 4:2:0 | 3 | 49 | 1 | 1.25 s | None |

Brightening made 11/22 bridge samples wrong and produced a flood alert at 1.25 s. Resampling recovered Willamette at 2.25 s and Edmonton at 16.25 s, repeated the traffic alert at 10.25 s and delayed Aqqala by 14 s. A gain from removing detail suggests sensitivity to image statistics. It gives no basis for a deployment change. These manipulations approximate exposure, resolution, motion smear and compression. They do not establish original capture conditions or recreate video codec artifacts.

A separate land person detector processed the first eight 1 Hz observations per clip. Greedy matching at intersection over union ≥0.30 produced 36 boxes and 33 track IDs. Only two IDs persisted across observations. Edmonton had 15 boxes with no repeated ID. Siuslaw had 16 with one two-observation ID and Willamette had five with one three-observation ID. Tainan and Aqqala had none. Sparse sampling and camera motion can break overlap. Without identity labels these counts measure continuity only. They establish neither person accuracy nor distress. No detector output influenced AIDER.

The [model audit](models.md) found 1,212/1,286 correct AIDER validation images (94.25%). The seed-42 split used individual images, with 5,147 for training and 878 ordinary images in validation (68.3%). The 98 near-match flags warrant caution about scene overlap. They do not prove shared events. Different viewpoints, subject sizes and scene context plausibly contribute to transfer loss. Validation accuracy alone cannot predict confirmed video alerts.

## Fixed evaluation comparison

The original evaluation records were checked for paired source hashes and timestamps. No perturbations, alternative cutoffs or new predictions were run on these clips. Times below are seconds from each excerpt's start. The source and baseline crop have separate reviews. Full and tiled coverage uses source onset as a geometric estimate. Visibility after resizing every individual tile was never separately judged.

| Event | Source / crop onset | First correct winner, center / two-scale | Delivery, center / two-scale |
|---|---:|---:|---:|
| P01 flood | 10.75 / 11.125 | 29 / 27 | Miss / miss |
| P02 collapse | 0 / 0 | None / none | Miss / miss |
| P02 fallen structure, unsupported | 0 / 14.625 | None / none | Miss / miss |
| P03 Minnesota flood | 0 / 0 | 0 / 0 | 1.25 / 1.25 |
| P04 fire | 0 / 0 | None / none | Miss / miss |
| Study A, flood-only control | Never / never | None / none | No alert / no alert |
| Study B, Minnesota flood | 15 / 19 | 15 / 15 | 30.25 / 16.25 |

Study B's center winner at 15 s preceded clear crop visibility by four seconds. It cannot locate the flood. The two-scale scan reduced delivery delay there from 15.25 to 1.25 s, but also sent false flood alerts at 2.25 and 11.25 s. Both methods missed four events, including the unsupported structure. On the four patrols alone the result was 1/5, or 1/4 for supported events. The study excerpts evaluate flood alone.

| Evaluation metric | Center | Two-scale |
|---|---:|---:|
| Hit / missed / delivered within 30 s | 2 / 4 / 2 | 2 / 4 / 2 |
| False / duplicate / uncertain alerts | 0 / 3 / 1 | 2 / 4 / 1 |
| Precision / recall / F1 | 40.0% / 33.3% / 0.364 | 25.0% / 33.3% / 0.286 |
| Correct scored samples | 213/661 | 296/661 |
| False-positive samples on clear negatives | 4/75 | 15/75 |
| False alerts per reviewed negative minute | 0 | 1.60 |
| Median model ms per observation | 4.41 | 17.29 |

Each method sampled 708 frames, excluding 47 uncertain samples from accuracy. Duplicate deliveries count against precision. The 75 negative seconds all come from the flood-only study, including 15 s before onset. The patrol-only false-alert rate is undefined. P03 accounted for 81 of the 83 additional correct samples.

P03 and Study B share a flood site. Grouping them gives four positive sites. The paired event recall difference was zero at every site, with exact two-sided sign-flip p = 1. The site bootstrap interval [0, 0] is degenerate because every observed paired change was zero. It cannot establish equivalence. Development showed +50 percentage points across four sites, 95% interval [0, +100] points, p = 0.50. Both intervals used 4,000 whole-site resamples with seed 7321. A useful next test would freeze both methods and acquire independently reviewed flights at new sites with measured height, pitch and ordinary water controls.

## Reproduction

Use the local private assets, sealed reviews and completed `exports/local/paired-v1` records with [the pilot runner](../tools/live_pilot.py), [observer](../flight_lab/observations.py) and [scorer](../flight_lab/assessment.py). The [diagnostic runner](../tools/live_diagnostics.py) reads the pilot and creates a new directory without overwriting existing runs. Omit `--tracker land` to skip the optional private person model.

```sh
.venv/bin/python -B -m tools.live_diagnostics --pilot paired-v1 --name diagnostics-repeat --tracker land
```

The original run used ONNX Runtime 1.32.0 and Pillow 12.3.0. `exports/local/diagnostics/summary.json` records software versions, model, script and input digests, plus per-clip scores and totals. The adjacent clip files preserve timestamps, all five scores, input digests, confirmations and detector traces. Generated evidence stays local. SHA-256 receipts at analysis time follow.

| File | SHA-256 |
|---|---|
| `emergency_verified.onnx` | `2c6605dca4efbce148ffa76c7a3346a2ae262697a4e26469ea7d251c6dac7b7b` |
| `paired-v1/summary.json` | `b26233bf8b833fb7b7f6eab2f6d8bf5c2663775c484ecef713cccb638909145b` |
| `diagnostics/summary.json` | `d8e01a3803bd4c4bedca4da9390bf92b7a39d05ddabaac2c87ff0317b060ea8b` |
