# Generation 3 in AIDER Flight Lab

**Local verification · 17 December 2026 · Apple M1 Pro · 16 GiB · Python 3.13.5**

The [local patrol](http://127.0.0.1:8943/#live) defaults to the selected Generation 3 system. Use [Compare Models](http://127.0.0.1:8943/#models) to vary recognition along one path. Use [Compare Algorithms](http://127.0.0.1:8943/#strategies) to hold recognition fixed while the search policy changes. Only simulated alerts are possible. The low precision measured in the study makes automatic emergency dispatch inappropriate.

## What is running

The [registry](../flight_lab/generations.py) offers ten systems. The [CPU worker](../flight_lab/generation_worker.py) imports the existing, hash-checked `research/gen3/runtime.py` implementation on demand. It reuses ONNX Runtime sessions with separate gates, frame histories, camera registration and vehicle trackers per run. The worker receives RGB pixels, a clock, shot boundaries and run configuration. It never receives event identities, marks, annotations or a map of incident locations. The earlier AIDER observer runs in the application process. Model switches start a fresh history.

| Selector | Active components | Use |
| --- | --- | --- |
| Generation 3 · Shared spatial | `hires-384` and `shared`, both 384 × 384 | Selected `region` system, 10,009,958 graph bytes |
| Generation 2 · Weighted | `weighted-448`, 448 × 448 | Published calibrated comparator |
| Generation 1 · MobileNetV3 | `best`, 320 × 320 | Published Study 03 comparator |
| Specialists + vehicle tracking | `hires-384`, `flood`, `fire`, `damage` and `road` | Separate task heads and vehicle motion |
| Temporal specialists + vehicles | Same five graphs | Study's causal video readout |
| Compact temporal | `hires-384` and `shared` | Temporal variant |
| Scene-only control | `hires-384` and `scene` | Whole-scene control |
| High-resolution control | `hires-384` | Earlier appearance model |
| Improved AIDER + LADI | Reduced AIDER input at 224 and native LADI at 448 | Standalone previous system |
| Original AIDER · YOLO11n | `emergency_verified.onnx` at 224 × 224 | Five-class classifier and previous optional experiment controls |

The [generation lock](../protocols/generation-lock.json) records graph paths, sizes and SHA-256 digests. The selected recipe matches `exports/gen3/decision.json` with digest `e0f73037a6984f79abfaf916f0a2cb35aa6c7017d1df7c146809ebe355452500`. The algorithm lock begins `f2bd6ef3f866`. [Earlier systems](previous-systems.md) covers the original digest beginning `2c6605dca4ef`, model paths, label order, older calibration and cooldown differences.

**Provenance.** I checked the delivery receipt against the five delivered files in `exports/gen3/delivery/`. The 60-page report, workbook and offline replay describe the study. The two ZIP archives passed CRC checks on 342 and 222 members. [The audit](../tools/verify_delivery.py) checks nine installed graphs and all six new checkpoint hashes. It compares 43 installed graph, checkpoint and implementation files with the kit. The kit's receipts list 80 export checks per scene or spatial graph and 62 for the vehicle graph. These counts describe the original exports. The integration audit reads checkpoint bytes without loading or retraining them.

### Input and decisions

* Built-in archival flights and mapped poses use the archived decoded RGB path. New library recordings and browser uploads use the study's private video path for Generation 3. The decoder applies orientation, uses the first displayed PTS as zero, and selects the first frame at or after each 1 Hz target. The study thumbnail fits inside 768 px with Lanczos resampling, followed by the original JPEG quality 94, 4:4:4 round trip. The systems start with the same source RGB. Their own transformations can differ. The inspector shows the resulting pixels and the digest of the floating-point input.
* The spatial branch uses aspect-preserving 384 px padding with RGB 114 and area or linear interpolation. The older controls use the study's bilinear padded view. Inputs are RGB float32 NCHW with 1/255 scaling and ImageNet means and standard deviations. The dedicated road graph uses 384 × 640 input. Generation 3 combines a learned readout of scene logits and spatial evidence with the high-resolution traffic score. Its independent probabilities can yield zero or multiple positives.
* The raw shared field is 7 × 96 × 96. Five display layers use trained channels 0, 3, 1, 6 and 2 for flooded land, water, smoke, flame and damage. Overlays show sigmoid support after padding removal. Water may be naturally present. Flame evidence comes from RGB alone. These estimates have no validated boundary accuracy in this application. Only the specialist paths draw the road model's tracked boxes at its saved 0.50 cutoff. A box alone does not establish a crash. Original AIDER can separately use its optional person detector.

| Selected task | Image positive | Review | Alert | Immediate | Ordinary votes |
| --- | ---: | ---: | ---: | ---: | --- |
| Flood | 0.42 | 0.66 | 0.89 | 0.975 | 2 of 3 |
| Fire or smoke | 0.50 | 0.745 | 0.975 | 0.975 | 2 of 3 |
| Structural damage | 0.47 | 0.63 | 0.86 | 0.994 | 3 of 4 |
| Traffic incident | 0.44 | 0.52 | 0.75 | 0.99 | 2 of 3 |

The study gate applies a 0.045 reduction on adaptive tasks with registered support of at least 0.35. The damage gate uses the confidence rule. Active episodes suppress repeats, three consecutive readings below the review threshold rearm the gate, and a 45 s per-task cooldown applies. Review hints are spaced by at least 15 s. A shot change or a gap over 1.55 s for video or 10 s for routes clears the vote window. The saved gate governs all decisions. Video notifications are delivered 0.25 s after confirmation if within the recording. Routes use the saved prototype delay. Processing delays do not advance the evidence clock.

## Verification results

| Check | Result |
| --- | --- |
| Direct comparison with the original Engine | 42 observations, 102 graph calls, exact tensor and output hashes, 120 overlay images, 34 vehicle boxes, 10 linked track IDs, five review flags and eight confirmations |
| Private replay | All 18 Ill River timestamps matched the original private preprocessing path with a supplied cut at 9 s |
| Full Generation 3 CPU replay | 1,102 observations on 18 recordings plus 1,031 poses from 90 archived routes. Maximum absolute difference was zero for all probabilities and support scores. All image decisions, 31 confirmations and 183 review flags agreed. No expired deliveries |
| Full AIDER + LADI replay | All 2,133 archived observations and 47 alerts agreed. The earlier system uses a separate reference table |
| Automated tests | All 127 passed in 345.58 s with both opt-in full AIDER + LADI replays enabled. The later five-layer verification also passed both cross-implementation tests. The base interpreter alone runs 125 tests and skips the two optional replays |
| Local Chrome | Desktop and mobile patrol, model switches, input hashes, tracked boxes, five toggled layers, blind reveal, upload, interrupted job recovery, synchronized lossless replay, exports, maps and prototype controls passed |
| Responsive layout | The seven primary pages fit widths of 320, 390, 820, 1,024, 1,120, 1,240 and 1,440 px in headless Chrome |

**New timing measurement.** The final 2,133-observation CPU replay took 164.71 s, or **12.95 observations/s** including decoding, pose reconstruction and transport. Median model pipeline time was 35.82 ms, with 41.41 ms at the 95th percentile. An earlier run took 164.63 s (12.96 observations/s). Both benchmarks omit browser rendering. Model cards and flight reports distinguish graph latency, pipeline throughput and worker overhead. Browser playback defaults to one sampled observation per second of source video.

### Matched recording

The [comparison](http://127.0.0.1:8943/#models) ran five systems on the same 27 RGB digests and PTS values from F16, an existing Aqqala recording. The original reference places clear flooding at time zero. The table includes all simulated errors on this clip.

| System | First correct delivery | False alerts | Median inference | Pipeline observations/s |
| --- | ---: | ---: | ---: | ---: |
| Generation 3 | 0.25 s | 1 | 17.13 ms | 27.5 |
| Generation 2 | 4.25 s | 1 | 10.60 ms | 58.0 |
| Generation 1 | 1.25 s | 2 | 6.11 ms | 93.6 |
| AIDER + LADI | 1.25 s | 0 | 115.11 ms | 7.9 |
| AIDER | 1.25 s | 0 | 4.64 ms | 125.8 |

Every system recognized this flood. Generation 3 also confirmed structural damage incorrectly. No duplicate alerts occurred in this sample. This recording already appears in the archive, so the comparison checks integration and cannot establish generalization. The imported three-second remux of real video returned four sampled frames including its final partial interval. With no review, it produced performance measurements and no accuracy claim.

### Misses and controls

The same five systems ran on three additional recordings with identical timestamps and camera hashes within each comparison. The files are in `exports/integration/{F06,F15,F18}.{csv,json}`. Their IDs can be reopened under **Local experiments**.

* **F18 · Ill River.** The locked flood review starts at 0 s for both source and center view. Generation 3 made its first correct image prediction at 0 s, confirmed at 2 s and delivered at 2.25 s. Generation 1 and AIDER + LADI also delivered at 2.25 s. Generation 2 and original AIDER missed the event. Generation 2 classified the visible frames correctly but peaked at 0.723, below the 0.75 threshold required five times in a row. The Generation 1 fire alert and AIDER + LADI damage alert are outside the flood-only reference.
* **F06 · Austin.** No notifications from any of the five systems across 53 samples. The review covers flooding only. It cannot certify all categories as normal.
* **F15 · Siuslaw River Bridge.** All five systems recorded zero alerts in 22 s of reviewed normal video. This short control gives little information about a population false-alert rate. The much longer study provides a better estimate.

### Autonomous and controlled searches

The controlled Houston grid comparison passed identical RGB checks at all ten poses for Generation 3 and Generation 2. The independent strategy trial used Generation 3 with A*, seed 42, a common starting view, 90 s limit, 100 m altitude, 72° field of view, 960 px camera, 12 m/s speed and 0.25 s sensor delay. The planner receives only observed footprints and the strongest independent emergency probability. Original AIDER retains its existing one minus normal priority. Recorded flights always follow their pilot.

| Houston policy | Observations | Exact reviewed views | Travel | Ground coverage | Clear reviewed flood encounters |
| --- | ---: | ---: | ---: | ---: | --- |
| Fixed grid | 10 | 10 | 551.7 m | 14.0% | None |
| Bayesian greedy | 14 | 12 | 429.1 m | 16.9% | 1, recognized |
| MCTS | 13 | 10 | 459.8 m | 17.9% | 1, recognized |

Only matching reviewed camera pixels qualify for scoring. The grid run had no confirmed clear exposure in the reviewed views. It remains in the search records with zero recognized encounters. Unknown observations cannot count as verified normal time. Three paths through one site are insufficient to rank strategies. The original [simulator archive](http://127.0.0.1:8943/archive#overview) remains separate.

### Historical recognition evidence

[Recomputing the locked drone panel](measurements.md) from its archived predictions and reference ledger reproduced 14/19 incidents recognized, 12/19 within 30 s, 15/73 judged alerts correct, 25.83% frame macro F1 and 28 false alerts in 4.041889 normal hours. The 96 total notifications include nine duplicates, 49 incorrect alerts and 23 with unknown outcomes. All five missed incidents stay in the denominator. The published CPU rate was 13.59 FPS on the separate 2,133-observation benchmark. The 23,843 panel observations across 107 recordings were rescored from saved evidence. Only the smaller CPU replay is claimed as a complete new inference pass.

## Reproduction and private data handling

Keep the original research checkout and asset directories in place. The [local build guide](live-site.md) covers the original private installation. This branch additionally depends on the uncommitted original study source in `research/gen3/` and its prior-generation dependencies, the pinned files in `exports/{gen3,gen2,mnv3}/`, and the separately pinned LADI files in `~/Downloads/AIDER-CPU-20261216/models/`. No weights, videos or original private evidence travel with the commit.

[Optional dependencies](../requirements-study.txt) describe the tested CPU installation. This Mac uses the existing website environment with `/opt/anaconda3/lib/python3.13/site-packages` appended in the isolated worker for missing study libraries. `AIDER_STUDY_PACKAGES` can supply another compatible directory. Current website requirements remain unchanged. Use one worker so that live state and the comparison queue stay together.

```sh
cd ~/drone_web_folder
.venv/bin/python -B -m tools.verify_delivery
.venv/bin/python -B -m tools.verify_gen3_metrics
.venv/bin/python -B -m tools.check_generation
.venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/python -B -m uvicorn app:app --host 127.0.0.1 --port 8943 --workers 1
```

For the optional long checks, use the two parity flags in [earlier systems](previous-systems.md). With the website running, use Chrome, ffmpeg and the existing browser environment in another terminal.

```sh
cd ~/drone_web_folder
~/.aider-flight-lab-venv/bin/python -B tests/generation_browser.py
~/.aider-flight-lab-venv/bin/python -B tests/live_browser.py --base http://127.0.0.1:8943 --out exports/integration/legacy-browser
```

The [import guide](imports.md) and [manifest](../protocols/import-example.json) describe shot boundaries, rights, multiple incidents, visibility intervals, confidence, locked-test assignments and authorized URLs. Remote authorization and digest checks used mocked HTTP in automated tests. The local file and browser upload checks used real video. The two example entries reuse existing recordings. They are aliases, so exclude them from counts of independent flights.

Private receipts and browser exports live in `exports/integration/`. See `receipt.json`, `heads.log`, `final-parity.log`, `release-parity.log`, `benchmark.json`, `complete-suite.log`, `legacy.log`, `browser.log` and `browser/{controlled,live,fixed-grid,autonomous}.json`. The comparison database checkpoints aligned samples. Resume creates a new attempt and reconstructs causal history from frame zero. Prior attempts remain available. One-off live sessions expire after four minutes of inactivity. Export a live trial before leaving its page. The browser limits uploads to 128 MiB per file. The private library and experiment store have separate 192 MiB and 45 MiB limits.

## Hosting assessment

**Ready for local research. Production Generation 3 remains unapproved and unprovisioned.** The current [Render blueprint](../render.yaml) uses one Uvicorn worker and the base requirements. A local process with the Render environment flag returned the original AIDER system only, with private uploads and comparisons disabled. No production request, setting, credential or deployment was needed.

In one warm run after several models had loaded, the app and worker reported about 117 MB and 836 MB resident memory. These are point-in-time process readings and may include shared pages. They do not establish peak demand or a hosting capacity guarantee. A public version needs authorized packaging of the private code and model files, compatible Linux CPU dependencies, verified memory and latency under concurrent traffic, storage and retention controls for any persistent jobs, and a separate review of redistribution rights. Keep personal imports local. No automatic emergency notifications or physical control paths should be enabled.
