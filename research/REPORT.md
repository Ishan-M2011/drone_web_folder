# Environmentally Adaptive Emergency Search UAV

**Science fair completion report · December 14, 2026, Central time**

**Can an uncertainty-guided route find a simulated victim faster than fixed grid?** The hypothesis favored Bayesian greedy + A* over fixed grid + A* and MCTS + A*. This experiment did **not establish a speed advantage**. With uniformly placed targets, greedy and MCTS each found 7% within 90 seconds and grid found 3%. MCTS had the shortest observed restricted time. The differences could reflect the particular starts and targets drawn.

The 85% recognition target was missed. The five-class model delivered **zero correct alerts on 900 synthetic hazard flights**. In the four added recordings it recognized **one of five visible incidents**. These are distinct tests. Neither percentage describes rescue performance.

[Study design](evaluation.md) · [Reproduction](REPRODUCE.md) · [Experiment log](LOG.md) · [Private research archive](https://github.com/Ishan-M2011/safety_drone_model/releases/download/flight-lab-assets-v1/aider-research-v2.zip)

## 1. What was built

The website opens with the question and a synchronized comparison. Nine sections cover the overview, interactive simulator, comparison, recorded patrols, AI laboratory, prototype, results, methods and exports. Select a fixed draw, weather and study block in Research Mode. Exploration Mode permits other cameras, starting poses, routes and zero to five incidents with configurable time windows. The interface displays A* paths, heading, coverage, full and cropped footprints, updated risk, decisions, scores and simulated notifications. Ground truth can be revealed at the end. The original Maple Crossing simulator, five recordings and two-flight review remain accessible.

The [CPU simulator](design.md) supports 10 × 10, 20 × 20 and 30 × 30 worlds, nine terrain themes and three observation conditions. It generates a new perspective for each sampled pose. The [planner](../flight_lab/policy.py) receives geometry and observations. A separate evaluator holds event locations. In search-only mode, all strategies follow their no-hit path until the evaluator sees sufficient target evidence. In active AI mode, the verified model processes the generated pixels. Recorded patrols replay precomputed predictions along the original camera path.

## 2. What failed and what changed

**Baseline.** [Historical evidence](../EVIDENCE.md) and [legacy verification](../VERIFICATION.md) pin the north experiment at `14155c9` and south at `c668701`. All 72 Maple views ranked normal first. Six flood flights timed out. Six wet controls produced zero alerts over nine minutes. South first full-frame visibility was 5.90 s for grid and MCTS and 12.80 s for greedy. The historical evaluator used 31 of 6,144 full-frame rays. The added crop measurement uses input-pixel centers.

At 5.90 s an estimated 12.7% flood area fell to 1.7% in the crop. At 12.80 s view `dd0e41d6817d3f54d72e` rose from 28.9% to 43.3%. After RGB bilinear short-edge resize to 224, center crop, division by 255 and NCHW float32 conversion, the probabilities in class order were as follows.

| Collapse | Fire | Flood | Normal | Traffic incident |
|---:|---:|---:|---:|---:|
| 0.00036180 | 0.00006073 | 0.00011236 | 0.99528545 | 0.00417973 |

The 13.05 s result reset the streak. Matched wet-road view `f240aab18ec195bdede3` scored 0.00001421 for flood. Only 9/20 visible pairs increased. A historical AIDER flood image scored 0.987088. Cropping removes some evidence, yet substantial flood coverage can also fail. Material, viewpoint and training-domain differences are plausible contributors. The experiments cannot assign a causal fraction to each.

**Model identity.** The [model audit](models.md) reproduced 1,212/1,286 correct on the historical AIDER validation split, **94.25%**, with 5,147 training images. A near-duplicate screen flagged 98 validation examples. The original ten-image export compared all 50 scores with identical input crops, ten matching winners and maximum absolute error 7.75 × 10⁻⁷. Nine images came from training. A newer validation replay matched all 1,286 CPU winners. A JPEG decoder difference reproduced the old one-image disagreement between two validation paths.

| Binary | SHA-256 |
|---|---|
| `emergency_best.pt` | `f1dfdb4f35c2a2a7bdcc9ca2c5330a8f7527e268ee2eed4559dbc42aa903dd56` |
| `emergency_verified.onnx` | `2c6605dca4efbce148ffa76c7a3346a2ae262697a4e26469ea7d251c6dac7b7b` |

**Render replay.** The previous local replay matched 191/191 exact vectors. The deployed replay matched 0/191 exactly. Both matched 191/191 within 0.0001 across all five scores, with identical winners and alert decisions. The largest deployed difference was 1.1921 × 10⁻⁷. Two local one-thread variants reproduced zero exact matches at the same maximum error. This supports CPU execution differences without identifying a unique kernel. The site now displays both measures. It uses Uvicorn with one worker, checksum-verified downloads, bounded inference and recoverable reads for transient errors. Chrome reproduced and tested recovery from a 429. The original rate-limit source remains unknown. An early animation timestamp could produce a negative playback position. Clamping it and testing back-seeks corrected that fault.

**Five recorded demos.** Aqqala confirmed at 1.25 s. Siuslaw Bridge stayed normal. The peak intended scores for Edmonton fire, Tainan collapse and Willamette traffic recovery were 18.29%, 42.97% and 23.87%. None even reached one 75% qualifying sample. Requiring one confirmation alone could not fix these misses. On 25 separate development photos the center crop got 19 correct, including 3/9 hazards and 16/16 normal. Selecting the strongest tile got 20, including 6/9 hazards and 14/16 normal. It recovered Edmonton and Willamette but labeled Tainan as fire. Full stretch got 18, padding 13 and mean tiles 17. These results justify retaining the locked baseline while testing alternatives on fresh material.

## 3. Data and blinded annotation

The [source audit](footage.md) records licenses, cuts, continuity, rejected candidates, Chula Vista and the two suggested DVIDS videos. Four additions total 14,074 frames and 586.417 s. They include three new recordings and a continuation of a study flight. No reviewed reusable take established multiple emergency types on a continuous patrol. The seven-shot experience is explicitly a **composite**. It preserves edits and resets streaks at each cut.

**Annotation source — blinded AI visual review.** Anonymous PTS-indexed source and model-input streams were reviewed independently, with full-sequence screening and adjacent native pixels at boundaries. Reviewers received no AIDER outputs or incident labels. Eighteen channel reviews and four additional independent source reviews were [locked](https://github.com/Ishan-M2011/safety_drone_model/commit/fcc2e8ff1ca453a9c59e9e94c9713c5197cd5d7a) before [scoring](https://github.com/Ishan-M2011/safety_drone_model/commit/e309f2adb92ef8f7e8261f324b246314d26f0b9d). The five previously published demos remain retrospective. The [receipt](../protocols/patrol-lock.json) records the hash and time. Agreement on clear source frame–category pairs, measured by intersection over union, was 0.992, 0.999, 0.838 and 1.000 in P01–P04 order. Agreement does not establish human validity. The lower P03 agreement reflects ambiguous water boundaries. Preserve disagreements and invite optional independent human sidecar reviews.

| Shot and visual evidence | First–last clear source time | First crop time | First correct prediction available | Correct delivery |
|---|---:|---:|---:|---:|
| P01 Louisiana, flooded fields and tracks | 10.750–235.000 s | 11.125 s | 29.250 s | Miss |
| P02 Rolling Fork, structural collapse | 0–52.875 s | 0 s | None | Miss |
| P02 downed tower, other | 0–45.333 s | 14.625 s | Outside label set | Miss |
| P03 Minnesota River flooding | 0–156.417 s and 182.375–225.958 s | 0 s | 0.250 s | 1.250 s |
| P04 Pomona, dark smoke | 0–62.083 s | 0 s | None | Miss |

Times are excerpt presentation seconds with inclusive ends. Full masks, possible gaps and uncertainty are preserved in `blind-lock.json`. A crop reviewer categorized the tower as collapse. We retained the separate original-channel event under other and linked the corresponding crop explicitly. P03 shares an event and source file with the earlier experiment, with no shared frames. The five events include one beyond the classifier's vocabulary. Performance on supported categories alone was 1/4. There were four duplicate alerts and one uncertain alert. No new recording supplied unambiguous normal exposure, so the new false-alert rate is **undefined**. The composite found 1/7 and had zero false alerts over 22 normal seconds. It reuses footage and cannot be pooled with its sources.

The earlier [two-flight study](../VERIFICATION.md#held-out-experiment--completed-14-december-2026) remains separate. First clear flood, crop and alert times were 15.00, 19.00 and 30.25 s. The delay was 15.25 s from original visibility and 11.25 s from crop visibility. The normal flight had no visible flooding and zero false alerts over one minute.

## 4. Matched experimental results

The [locked protocol](evaluation.md) followed a 236-run development pilot. Five fixed layouts × 20 starts and placements × three weather conditions were shared across methods. All use 18 m altitude, 5 m/s speed limit, 90 s and one target for positive trials. The batch preserved 1,500 uniform-placement searches, 1,500 spatial-transfer searches, 1,500 shared empty searches, 900 AI hazard flights and 900 AI controls. The **6,300** count includes the primary 900 victim searches. The 100 deployment draws each have three weather observations.

### Primary comparison with uniform target placement

Success requires at least 10 of 25 probes in the crop and 60 equivalent contrast-weighted pixels. This is a visibility proxy for one mannequin. Each miss contributes the 90 s censoring limit only to the restricted mean. Times among successes describe a selected subset.

| Strategy + A* | Any view / crop | Sufficient / 300 | Success, 95% interval | Restricted mean | Mean / median when found | Mean distance | Unique ground / repeat exposure |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fixed grid | 33 / 9 | 9 | 3% [0, 7] | 89.09 s | 59.59 / 84.31 s | 171.54 m | 9.84% / 29.45% |
| Bayesian greedy | 36 / 21 | 21 | 7% [3, 12] | 87.70 s | 57.17 / 59.44 s | 111.69 m | 9.67% / 65.13% |
| MCTS | 30 / 21 | 21 | 7% [3, 12] | 86.80 s | 44.28 / 45.66 s | 128.52 m | 10.27% / 47.78% |

Timeout rates were 97%, 93% and 93%. Finds per kilometer were 0.175, 0.627 and 0.545. Weather repeats produced equal primary success rates. This limited proxy did not resolve a weather effect.

Greedy minus grid restricted time was **−1.39 s** (95% interval −3.72 to +1.31, paired sign randomization p = 0.312). The success difference was +4 percentage points (−2 to +10, p = 0.342). Greedy beat grid on time in seven draws, tied in 90 and lost in three. Greedy minus MCTS was +0.90 s (−1.88 to +3.94, p = 0.570). Most pairs were censored, so testing only successes would select different cases for each strategy.

Weather was averaged within draw. We used 2,000 paired bootstrap resamples within layout and 20,000 random sign flips. Complete secondary coverage differences between greedy and MCTS had Shapiro–Wilk p = 0.601. A paired t-test gave t(99) = −3.86, p = 0.00020, mean difference −0.593 percentage points (−0.867 to −0.303). This exploratory coverage comparison depends on draw independence and says little about speed. See section 6 for the seed caveat.

### Recognition and alert latency

| Synthetic hazard | Flights | Physically visible | Appeared in crop | Delivered correctly |
|---|---:|---:|---:|---:|
| Structural collapse | 225 | 30 | 28 | 0 |
| Fire | 225 | 43 | 31 | 0 |
| Flood | 225 | 42 | 39 | 0 |
| Traffic | 225 | 21 | 21 | 0 |

Only 64 flights provided two successive crop exposures with enough time for delivery. This counts opportunities for sustained evidence, without assuming both exposures are required for a model to guess correctly. Of 45,553 sampled frames, 569 results arrived too late. Of 249 frames with a target in the crop, one ranked the correct hazard first, below threshold. No correct recognition was confirmed. Delivery within 30 s was **0/136 visible and 0/900 overall**. Mean correct alert latency is undefined. The recorded patrol result within 30 s was 1/5.

The synthetic flight confusion counts were TP 0, TN 899, FP 1 and FN 900. Accuracy was 49.94%, precision, recall and F1 were zero and control false-positive rate was 0.111%. One false notification in 1,350 normal minutes gives 0.000741/min. Its dusk highway background also generated a wrong-class alert on the paired emergency run. Count that as a missed emergency plus an incorrect notification. The dashboard links the control replay at 69.106 s.

Binary frame accuracy was 98.62% owing to the predominance of background. Frame ROC AUC was 0.732 and average precision 0.014 using one minus normal probability. These descriptive frame summaries include late frames. Median measured processing was 5.23 ms with 95th percentile 6.83 ms on the local CPU. Simulated delays use fixed parameters. The separate [270 range probes](probes.md) got 15/75 scenes correct at each of 9, 18 and 36 m, all controls. The optional person detector matched zero of 45 mannequin centers. There is no observed closer-range benefit here.

## 5. Before and after the navigation changes

The archived south grid, greedy and MCTS routes visited 9, 3 and 8 distinct waypoint cells. Seven greedy decisions left unobserved cells yet had no new cell centers in any candidate view. Probability mass stayed normalized. Neutralizing evidence still gave three waypoints and five covered centers. The combination of camera direction, available actions and repeated cheap paths explains the loop better than a normalization failure.

| Maple greedy intervention | South waypoints | South observed centers | First full-frame flood |
|---|---:|---:|---:|
| Original | 3/9 | 5/9 | 12.80 s |
| Add in-place turns | 3/9 | 9/9 | 1.25 s |
| Add turns and exploration | 9/9 | 9/9 | 1.25 s |

Turns and exploration also reached nine waypoints and nine centers from the center facing east. All still missed recognition. These [controlled ablations](../tools/loop_audit.py) preserve the original code. They measure coverage on one small development scene.

On the larger layouts the revised greedy strategy still repeated 65.13% of exposures. MCTS searched more ground and repeated less. This is a possible reason for its shorter observed time. Grid spent much of the budget approaching its designated start. Only 45/100 uniform draws reached that corner and no complete first row was observed. The study compares this particular conventional implementation. Greedy, MCTS and grid averaged 13.41, 15.26 and 19.65 waypoints respectively. Repeated turns can cover new ground without visiting another cell.

The original 0.85 hit and 0.15 false-positive assumptions were uncalibrated. The revised planning model uses 0.75 and 0.10. On a separate small pilot, greedy found 3/30 targets across each of four tested likelihood pairs. MCTS found 1–3/30. At fixed likelihood, 8 × 1, 20 × 3 and 48 × 4 simulations by depth found 2, 1 and 2 of 30. There is little support for a best setting.

**Seattle transfer.** [Fire dispatch study](seattle.md) used 29,530 qualifying August–October 2026 calls and 9,519 November calls. Historical cell log loss was 4.115 versus 5.991 for uniform. The top tenth held 75.69% of November calls. Earlier work had seen part of November. The dated split is retrospective. The planner used only the earlier map. A secondary test deliberately sampled fictional locations using the later spatial pattern.

| Target distribution | Grid | Greedy | MCTS | Greedy with history | MCTS with history |
|---|---:|---:|---:|---:|---:|
| Uniform | 9/300 | 21/300 | 21/300 | 9/300 | 18/300 |
| Imposed November pattern | 15/300 | 15/300 | 15/300 | 113/300 | 117/300 |

On the imposed pattern, history reduced restricted time by 12.37 s for greedy (95% interval 7.72 to 17.48 faster) and 11.49 s for MCTS (6.47 to 16.68 faster). The advantage depends on the placement distribution. Dispatch concentration can reflect reporting locations. These calls are neither a crime dataset nor verified victims.

## 6. Remaining limitations

Five synthetic maps offer limited generalization. Weather measures repeat the same placements. Seed arithmetic initialized separate generators within each draw but reused some numeric seeds across roles in other draws. Of 100 search start seeds, 35 also occur as planner seeds. Of 100 AI start seeds, 54 also occur as search target seeds. The audit found no target values passed to planning. The matching check reproduced identical search-only paths for target, transfer and empty cases. Nevertheless, absolute independence between draws cannot be assumed. Treat intervals and p-values as conditional exploratory evidence. Bootstrap intervals at zero successes collapse to zero and cannot establish a population bound.

The AI reviewers could share systematic errors. Few independent flights, edited sources, uncertain visibility, field-of-view differences, limited normal exposure and synthetic simplifications prevent estimating real rescue reliability. The optional E00 person detector recovered 21/428 annotated persons on its development comparison. A real box represents a person only. The [NOMAD, swimmer, Aeriform and VIDI audits](models.md) document label, viewpoint and validation constraints. There is no validated unified distress detector or calibrated aircraft response.

## 7. Physical measurements still needed

The F450 remained stationary. The profile accepts values and provenance, but the project records did not establish loaded mass, actual camera resolution and field of view, pitch and offsets, stationary range bias, repeat variation and usable range, or Pi capture and processing times. [Calibration details](design.md#stationary-calibration) specify the units and effects. A measured-versus-estimated comparison requires those observations. No propeller operation or flight is needed.

## 8. Check against StudentResearchPlan-17.pdf

The [log](LOG.md) identifies the local PDF by digest. The original question, three A* methods, matched control variables, simulated notifications, stationary constraint, accuracy measures, confusion matrices, ROC and precision–recall curves, latency and comparison tests are covered. The following differences warrant an update to the written plan.

- The experiment proceeded despite missing the proposed 85% gate, as directed by the revised goal. It measures search opportunity, frame classification and delivered alerts separately. No threshold was optimized on final outcomes.
- Censoring required restricted time and paired randomization. The planned paired t-test was used on a complete secondary measure.
- Historical priors use Seattle Fire dispatch. The geographic transfer is an assumption. A single model cannot identify every proposed emergency. Existing model comparisons replaced new training.
- The present camera and mobility profile is estimated. Physical calibration, true multi-emergency continuous field footage, independent human validation and a reliable multi-category detector remain outstanding. The interface uses a simulated phone. All searches were virtual.
- AI assisted with implementation, source review, analysis and testing. Event timestamps came from blinded AI visual review. These marks carry uncertainty and can be independently checked.

## 9. Website and repository verification

The [source history](https://github.com/Ishan-M2011/safety_drone_model/commits/main/flight_lab_web) preserves the experiments and launch configurations. The [website](https://github.com/Ishan-M2011/drone_web_folder) includes the source, manifests, tests and reports. Large release files and credentials stay outside Git. The build checks three private files, individual contents, model identity, baseline vectors and study locks. The final isolated build downloaded all three release files and passed 38 tests. Four local three-route AI comparisons used up to 152.8 MiB sampled worker RSS. Local Chrome checks covered all nine sections on desktop and mobile, repeated comparisons, exact crops, seeking, profile import, the false notification and composite edits. The legacy browser checks covered 72 start configurations and 216 strategy flights. All 6,300 trial settings and exported rows reconciled. The offline replay regenerated both `flights.csv` and `stats.json` byte for byte. The [Render blueprint](../render.yaml) uses one Uvicorn worker and disables automatic deployment by default. The existing service picked up [21b1880](https://github.com/Ishan-M2011/drone_web_folder/commit/21b188076db7610a0ca041f4079f63545b839771) automatically. A fresh GitHub clone passed all 38 tests. The hosted flight CSV, patrol CSV, study replay and statistics matched the local copies byte for byte. Live Chrome checks verified the three-route demo, a false notification at 69.11 simulated seconds, an exact input crop and a patrol seek back to zero. The demo took 5.94 s to load and the active AI comparison took 25.69 s in single observations. Server and network time do not alter the experimental clock.

## 10. Next experiment

**Preregister one matched budget and start-position study on fresh layouts.** Compare the frozen southwest-start grid with a nearest-corner serpentine grid, greedy and MCTS on 90 s and 240 s budgets. Derive separate random streams by role and draw. Keep the visibility rule, matched controls, observation cadence and all misses fixed. Report approach time, coverage and paired restricted search time. This isolates the cost of reaching the grid start from the value of adaptive planning before changing the classifier.
