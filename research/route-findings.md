# What did each route put in view?

The pilot compared 90 simulated flights over ten real aerial photographs. MCTS covered the most ground in the camera view. Fixed grid covered the most ground in the classifier input. **All nine searches of the positive map missed the centers of the four annotated flood landmarks.** None gave the classifier a chance to recognize a marked center. These results leave the 85% detection and 30-second alert targets unproven.

## What counted as a discovery

The annotation source was **blinded AI visual review**. The reviewer saw ten anonymous full maps and marked four examples of inundated streets on one. Seven showed no definite emergency. Roof damage and debris on the two overlapping Florida maps were ambiguous. The map review was locked before collection. Neither the review nor the map key entered the planners. The scoring program checked the completed flight logs before joining the key to the maps and checking all ten images against the original pixels.

The primary unit was a route and a marked emergency class. Four boxes on the same Houston map described examples of a single flood. A route had a camera opportunity when a saved observation contained at least one marked center. An input opportunity used the smaller ground area in the actual model crop. A correct delivery required the same emergency class and a center in the confirming crop. The first correct delivery minus the first camera opportunity measured delay. Missing times remain null. Each missed search stays in the denominator.

| Houston routes | Camera opportunities | Input opportunities | Correct deliveries within 30 s | Misses |
| --- | ---: | ---: | ---: | ---: |
| Fixed grid | 0/3 | 0/3 | 0/3 | 3/3 |
| Bayesian greedy | 0/3 | 0/3 | 0/3 | 3/3 |
| MCTS | 0/3 | 0/3 | 0/3 | 3/3 |

Across 110 Houston observations, only one camera footprint even partially overlapped a marked box. MCTS at seed 42 reached its edge at 69.437 s. Under the flat-ground geometry, the center fell about 0.6 m beyond the camera boundary and 18.4 m beyond the crop. No crop touched any marked box. These distances describe the simulation and inherit the uncertainty in the image registration and hand-drawn box. The pilot cannot estimate recognition conditional on viewing a marked center or time to correct delivery.

The whole-map annotations are sparse. Flooding could be visible elsewhere, so the nine Houston flood alerts require separate visual review. Fifteen structural-collapse alerts on the two ambiguous Florida maps remain unverified. The seven control maps yielded two apparent false alerts over 90.77 simulated minutes, both flood alerts on the Dallas forest scene with fixed grid, seeds 45 and 46. This is 0.022 alerts per minute across controls. A full-map review can miss local details. Treat the control rate as provisional and keep the 24 other unmatched alerts separate.

## Coverage and costs

Each policy flew 30 times, once from each of three paired starts on each map. Percentages average the fraction of each map covered at least once by a sampled view. Travel between capture positions did not add observations. Distance, elapsed time and repeat observations are means per route. The last column counts all notifications, including unmatched ones.

| Strategy | Captures | Camera | Input | Distance | Elapsed | Views overlapping prior views | Alerts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Fixed grid | 303 | 12.55% | 10.66% | 550.7 m | 84.78 s | 9.10 | 9 |
| Bayesian greedy | 372 | 13.71% | 9.60% | 483.3 m | 87.84 s | 11.40 | 7 |
| MCTS | 356 | 15.08% | 9.77% | 496.5 m | 86.92 s | 10.87 | 10 |

Every paired start had the same initial camera pixels and three distinct paths. No route repeated an edge. A view could overlap earlier ground even on a new path. Mean modeled information gain was 1.79, 1.68 and 1.80 bits respectively. This quantity depends on the planner's assumed likelihoods. It provides no independent measurement of detection accuracy. The 21 control routes per method yielded 2, 0 and 0 alerts in 29.57, 30.91 and 30.29 minutes respectively.

### Paired comparisons

Subtract the reference strategy within a common scene and starting position. Average the three differences within each scene, then average scenes within each acquisition area. Give Dallas including East Fork, Houston and Fort Myers equal weight. This prevents the seven Dallas-area scenes or two overlapping Florida maps from dominating the estimates. The weights therefore differ from the route averages above.

| Difference in percentage points | Camera, 95% interval | Two-sided p | Input, 95% interval | Two-sided p |
| --- | ---: | ---: | ---: | ---: |
| Bayesian greedy minus grid | −0.10 [−1.34, 1.47] | 1.00 | −1.97 [−3.16, −0.67] | 0.25 |
| MCTS minus grid | +2.92 [2.32, 3.51] | 0.25 | −1.71 [−2.83, −0.51] | 0.25 |
| MCTS minus Bayesian greedy | +3.02 [0.94, 4.61] | 0.50 | +0.26 [0.15, 0.33] | 0.25 |

Intervals are descriptive percentiles of all 27 ordered bootstrap draws of three area averages with replacement. The paired sign-flip test enumerates all eight sign patterns under area-level symmetry. Its smallest possible two-sided p is 0.25. With just three selected areas even narrow resampling intervals can be misleading. The experiment cannot establish general superiority. No route, frame or repeated start is an independent disaster.

## Flight and model settings

[Geographic sources and camera details](aerial.md) and the [pinned catalog](../protocols/aerial.json) describe the 73 source JPEGs. The simulation used static, georeferenced historical imagery of Texas and Florida. The camera looked straight down at a flat surface at a simulated 100 m with a 72° horizontal field of view. The 960 × 540 view covers approximately 145 × 82 m. The model receives only about 82 × 82 m after RGB conversion, bilinear resize to 398 × 224, center crop to 224 × 224, division by 255 and NCHW float32 conversion. This is a whole-scene classifier. It supplies no incident coordinates.

Fixed grid, Bayesian greedy and MCTS used four-neighbor A* from seeds 42, 45 and 46, corresponding to the northwest, southeast and southwest. Each had a 90 s ceiling, 12 m/s speed limit, 3 m/s² acceleration and at least 1 s between captures. Each score took 0.25 s of simulated delivery time. Flights ended when the planner returned no further feasible move. Elapsed time runs through delivery of the final score. Coverage uses separate unions of ground samples under camera and input footprints.

The verified ONNX model evaluated all 1,031 observations. Median inference time on this machine was about 4.36 ms for each method. The 95th percentiles were 15.65, 13.15 and 14.65 ms respectively. These are wall-clock measurements. The simulated clock determined the budget and alert times. Two consecutive top predictions of the same emergency at or above 0.75 triggered an alert. The image-coordinate boxes always coincide in center mode even as the camera moves. Two consecutive nonqualifying samples rearmed a class. This rule cannot establish that two observations show the same physical incident.

## Audit and replication

The original collection ran from 18:00:29 to 18:04:57 UTC on 2026-12-15. Keep the model, anonymous review, raw trials and generated report in local storage.

| Local evidence | SHA-256 |
| --- | --- |
| `assets/emergency_verified.onnx` | `2c6605dca4efbce148ffa76c7a3346a2ae262697a4e26469ea7d251c6dac7b7b` |
| `exports/local/blind-maps/marks.json` | `c32cd2278990ce174cebefb0d758e13190eac69546483b9e7f0862d0d1398e76` |
| `exports/local/map-key.json` | `ca20cb3d250fae2d231ff113045e6f31d3d9a93e603ace95e5952f4c4aba3ee3` |
| `exports/local/route-pilot/collected.json` | `ad63bef501b5ec53482d271431616a738f36e1616e6193378b198e4f2095856f` |
| `build/route-pilot.json` | `3fff688b4478fe462a32f9719c3eb32e25e728bbb5c531e05c7524bb1d200a91` |

The collection receipt records source fingerprints, settings, model identity and hashes of the 90 compressed logs. Each log includes poses, A* paths, camera and crop footprints, capture and delivery times, scores, pixel hashes, confirmation states and alerts. In the summary, each route's `path` uses normalized image coordinates from the top left. `poses` and `capture_s` pair the sampled locations and capture times. `events` separates geometric opportunities, first correct top prediction, confirmation and delivery. The `paired` array also includes distance and time contrasts.

With the local evidence installed, recompute the summary and verify the checks without running inference or generating new flights.

```sh
.venv/bin/python -m tools.route_pilot score
.venv/bin/python -m unittest discover -s tests -p test_route_pilot.py -v
```

An independent repeat needs a fresh directory name, the same reviewed images and the verified model. The first stage collects three flights for inspection. Check `exports/local/repeat-1/smoke.json` before continuing. The second stage keeps those three and adds 87. A repeat writes its own `summary.json`. Timing measurements and compressed bytes can vary.

```sh
.venv/bin/python -m tools.install_aerial --offline
.venv/bin/python -m tools.route_pilot smoke --name repeat-1
.venv/bin/python -m tools.route_pilot collect --name repeat-1
.venv/bin/python -m tools.route_pilot score --name repeat-1
```

## Checking for flooding beyond the landmarks

A separate retrospective review set contains all 110 Houston camera observations and their 110 original model inputs, including repeated poses. There are 76 distinct pairs of pixel hashes. The script reconstructed the exact recorded poses without invoking a planner or classifier and checked both pixel hashes against every receipt. Eighteen independently randomized sequences in `exports/local/route-review/` contain images, frame numbers and simulated capture times. The private `exports/local/route-review-key.json` stays separate. Its SHA-256 is `6d9bc895d1e4c79cc6c00c05da16372e07a94ce427073f32b2e8212c0dc0c898`. To verify a replica in a fresh folder, run `.venv/bin/python -m tools.route_review --name review-replica --reuse-key`.

Keep any new pixel-level judgments separate from the original landmark endpoint. A stronger prospective experiment would use independently reviewed incident sites with both central and peripheral hazards and matched ordinary terrain. Freeze the sites, starts, review criteria and rules before scoring. Keep all missed searches and ambiguous observations.

### Secondary analysis rules

The following rules were set before examining the new judgments. The pilot's observed outputs motivated the review. It is retrospective even though the new reviewer remains blind.

* Include all three policies and three starts at Houston. Count one event per route with any clear camera evidence of flooding. Keep routes with only uncertain evidence or a crop-only sighting separate from clear events and from definite negative observations. Record first and last visible capture independently for each channel.
* For this second endpoint require **both** camera and input clear at the confirming capture. A correct top prediction is a flood winner when both are clear. A correct discovery is the first delivered flood alert meeting that criterion. Record further such alerts as duplicates. Conflicting judgments and uncertainty at confirmation are unresolved. Alerts on jointly negative views remain unmatched. Keep all alerts, including early ones. Do not use the first high score as a substitute for delivery.
* Measure delay from the first clear camera capture. Count deliveries within 30 s among all eligible routes. A route with clear camera evidence and no correct discovery is a miss even if there was no clear crop or only one opportunity. Report the median delay among discoveries separately. Keep paired differences descriptive because all routes used one site.
* Preserve the independent judgments even when the same pixels receive different marks across runs. Count these disagreements. There is no assumption that floodwater is absent outside the landmarks or during unobserved travel.

## Secondary results

**Four of seven routes with a clear flood view delivered an alert while flooding was clear in both images. Three of the seven delivered it within 30 seconds.** Across all nine Houston starts there were four discoveries, three misses after seeing flooding and two routes with no clear evidence. Counting every start gives four discoveries out of nine. The median delay among discoveries was 11.57 s. A successful-only median leaves out all five unsuccessful starts.

A fresh **blinded AI visual review** used the anonymous image sequences and locked the judgments before the scoring program joined the cases. The marks show flooding in 63 of 110 camera images and 53 of 110 input crops. All 53 clear crops coincided with clear camera views. Twenty-one camera observations and 30 crops were uncertain. In each channel, 25 of 76 distinct images recurred and none received conflicting marks. All seven routes with any clear evidence had at least two consecutive captures that were clear in both channels.

The original map review identified four street landmarks. The second review considered *any* visible flooding on normally dry land in the captured images. Both results stand. A map that marks a few examples can miss what the camera actually shows.

| Seed | Method | Camera first–last (s) | Input first–last (s) | First joint flood prediction (s) | Confirmation (s) | Delivery (s) | Delay (s) | Outcome |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 42 | Grid | — | — | — | — | — | — | No clear view |
| 42 | Bayesian | — | — | — | — | — | — | No clear view |
| 42 | MCTS | 28.08–89.37 | 28.08–89.37 | 56.15 | 62.79 | 63.04 | 34.97 | Late |
| 45 | Grid | 0–84.23 | 9.36–84.23 | 9.36 | 9.36 | 9.61 | 9.61 | Timely |
| 45 | Bayesian | 0–79.71 | 6.64–79.71 | 6.64 | 6.64 | 6.89 | 6.89 | Timely |
| 45 | MCTS | 0–86.36 | 19.93–86.36 | 26.57 | — | — | — | Miss |
| 46 | Grid | 46.79–84.23 | 46.79–65.51 | 65.51 | — | — | — | Miss |
| 46 | Bayesian | 53.14–86.36 | 53.14–86.36 | 53.14 | — | — | — | Miss |
| 46 | MCTS | 6.64–73.07 | 13.29–73.07 | 13.29 | 19.93 | 20.18 | 13.54 | Timely |

First and last are the extrema among observed clear frames. They do not imply continuous visibility. Dashes indicate there was no qualifying observation or delivery. The underlying alert rule needs two top predictions. Only the confirming frame had to be jointly clear for scoring. The preceding vote could therefore come from an uncertain crop. Every route with a clear view eventually had a correct top prediction, yet three had no qualifying delivery.

Of nine Houston alerts, four were first discoveries, two were duplicates on seed 45 and three occurred during uncertainty. At 6.89 s on MCTS seed 45 and 75.12 s on grid seed 46 the camera had shown clear flooding but the crop left the usual shoreline unclear. Bayesian seed 46 delivered at 6.89 s while both views were uncertain. Ordinary channels, muddy strips and partially submerged trees made it hard to distinguish inundation from normal banks. None of these three alerts counted as a verified discovery. No Houston alert occurred on a jointly negative capture. The separate Dallas control rate above is unchanged.

MCTS reached clear evidence on all three starts and made two discoveries. Grid and Bayesian greedy each reached it twice and made one discovery. Every method had one timely delivery across its three starts. With one site, shared views and only three paired starts, the observed differences give little evidence for choosing a policy. None reached 85% among eligible routes. The most informative next test is to repeat these paired starts on independently reviewed flood sites with matched normal waterways, keeping the rule fixed and recording outcomes even when a route never sees flooding.

### Reproduce the secondary review

The first table of hashes identifies the landmark-only summary before augmentation. The combined `build/route-pilot.json` has SHA-256 `ad487ceae92e2e8ec10a4f0856888eae42636d61490539705e2c64cc6de7d251`. Only the top-level `pixel_review` member was added. It contains the per-capture marks, route times and outcomes, per-policy statistics, totals and checks for disagreement. The original report and secondary rules above this section were recorded before scoring, with SHA-256 `91565b33c5e78430c42078ff2649c79c876e28f121fd155bbc8201bc47faea0e`. The locked `exports/local/route-review/marks.json` has SHA-256 `65281118f7638d0e504b65e52657357df335cdad9cdc63ef8c74d64c3ffaa073`.

For the original local evidence, run `.venv/bin/python -m tools.route_review --score` after the primary score command. Both steps only audit stored observations. For a fresh checkout, [the compact annotation protocol](../protocols/route-annotations.json) contains the locked map and frame judgments, anonymous mappings, RGB map digests and one ordered timestamp-and-pixel digest per sequence. It contains no photographs, weights, predictions, alerts or flight results. Keep labels out of route selection. Install the verified model and source imagery, use the named repeat commands above, then run the following.

```sh
.venv/bin/python -m tools.route_review --score --name repeat-1
```

The named repeat checks the map pixels and all 18 ordered sequences against the reviewed evidence before applying the marks. An altered pose, image or timestamp requires a fresh blinded review. Tests reproduced the same scores from the stored trials using the compact annotation protocol with the local review files disabled. No completed route was rerun.
