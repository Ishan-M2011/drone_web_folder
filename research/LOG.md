# Experiment log

## Inventory and preservation

Plan 17 PDF SHA-256 987091849b66dd4a770b7ecb3bd74a3ddfddf161a6ffa3a690778bb9b08e0d17. Reviewed the research procedure and analysis plan locally. Personal details omitted. Website base 4b654b3e8dbf5bd6e2fd2dcda322b7b24a9e6ba9, research mirror base 9595ad1345c025e234a39b0b8bdaba0f3db9d9e1. Installed Flight Lab verification and data, original c668701 and north 14155c9, and website protocol locks retained.

The pre-change Render service returned 200 on healthz, api/study, api/library and api/checks. It reported 0/191 exact vectors and maximum absolute deviation 1.1920928955078125e-7. The earlier transient 429 did not recur on this pass. Captured responses locally. Do not infer a platform-specific cause without testing.

Work streams in progress include footage inspection, source-model audit and chronological Seattle validation. No underlying training or physical flight.

## Reference and data preparation

Ran tools/check_reference.sh on the local Mac from dd4aa1f with the external baseline image and previous live checks. Observed 191/191 exact local, 0/191 exact remote. Each had 191/191 top, confirmation and all-score tolerance agreement. Both one-thread session variants reproduced 0 exact at the same maximum deviation. Processor, thread and kernel effects remain possible. The server versions of Pillow, NumPy and ORT matched. No evidence of an alert change.

Seattle launch per research/seattle.md, followed by --check and a fresh --download replay in a second directory. Prepared anonymous previews via python -m tools.anonymous REVIEW assets/video/*.mp4 and a second invocation for P01–P04. Historical AIDER native rerun by the independent model auditor produced 1212/1286, identical validator result.

## Instrumentation and final launch

The unchanged Maple planner reproduced 9, 3 and 8 distinct visited south-start waypoints for grid, greedy and MCTS. Seven greedy decisions had uncovered cells but no unseen center in any candidate. Neutral evidence still yielded 3 waypoints and 5 covered centers. Standalone turns raised covered centers to 9, first visibility to 1.25 s, but greedy stayed at 3 waypoints. Adding exploration reached 9 waypoints and 9 covered centers. This also restored 9/9 from the center east start. No correct confirmations. These are development ablations in tools/loop_audit.py, independent of the new final comparison.

Development sheet tools/scene_check.py showed occlusions in forest and downtown, and implausible placement of a vehicle over water in the forced test. Random placement now prefers appropriate terrain for scene hazards. Five geometry and leakage contracts passed. Runtime and pilot decisions are in evaluation.md.

Verified freeze commit ec3fcc48dd875c4e3939ee36f4a2db6e3f1b1e72 SHA-256 297aaea6dfd7a63199e07aa2bf837d03e46c4d3062ed8e5978fa735030f6dd45. Launched with OMP_NUM_THREADS, OPENBLAS_NUM_THREADS and VECLIB_MAXIMUM_THREADS set to 1, nice -n 10 .venv/bin/python -u -m tools.batch "$HOME/AIDER-lab-assets/research/eval", followed by --verify. No analysis of final outcomes before freeze.

## Outcome audit

The primary single-process campaign and the read-back verifier both completed 6,300 trials. Started tools.statistics_v2 with external directories research/eval, research/outcome and pilot.jsonl, one BLAS thread. Independent audit requested. Side study tools/probes.py got 15 of 75 scene cases right at each altitude, all normal controls. No person center was matched in 45 probes. First preview serialization attempt failed on the profile object and was corrected before a new development preview was created.

## Recorded patrol launch

All 18 primary stream reviews and four independent original-channel repeats locked with mode 0444. Every reported clear interval had the adjacent native-frame checks at its bounds. Frozen blind-lock SHA-256 2bef7efe95f31aa39d8d408df83dcaf85f018a71efeb00db0e8b5dfe38f58b57 verified on main at fcc2e8ff1ca453a9c59e9e94c9713c5197cd5d7a before launching nice -n 10 .venv/bin/python -u -m tools.patrol --score. Existing five published demonstrations remain retrospective. The four new excerpts have no earlier scoring in this study. Native marks, disagreements and clock evidence go in the private asset release.

## Results, replay and release

Committed the campaign launcher at 12968c4, analysis at 621c91b, post-lock patrol scoring at e309f2a and the release verifier at 077bc96. See [the report](REPORT.md) for all results and deviations. Five layouts with randomized starts produced 9, 21 and 21 sufficient observations in 300 searches per primary method. Correct synthetic hazard alerts were 0/900. One of 900 matched controls falsely alerted. The four new shots had one detected event of five and no known normal exposure. The seven-edit composite had one of seven and zero false alerts over 22 normal seconds. The prior two-flight result is unchanged.

The numerical seed overlap was discovered during independent review after freezing the study. The original protocol and all draws are retained. The report discloses the limitation. The audit in tools/audit_release.py counted 35 search start and planner overlaps and 54 AI start and search placement overlaps. Only 64 positive AI trials provided paired visible crop samples in time to alert. The software recomputed 726/726 patrol and demo vectors with zero maximum error and tools.audit_study matched all 120 two-flight vectors exactly. Recalculation from the compressed campaign log regenerated the identical flight CSV and statistical JSON.

The versioned supplement contains 623 files. Private release asset 883029479 verified with SHA-256 6f47e629fc75470a988eefafd9e237d7cc5e39c303a7f9e6235239c9aa2b65e5. The first isolated build fetched three private files, passed dependency checks and 34 tests on Python 3.13.5. A separate cross-check of the 6,300 replay presets, CSV and gzip keys, blinded receipt, video hashes and saved crop bytes passed.

Chrome exercised nine sections at widths 1320 and 390 px, seek and replay, changed settings, profile upload, a controlled transient HTTP 429, real footage edits, downloads, and an actual recorded false notification on a dusk control. Corrected a mobile header collision and an occasional early animation tick before the initial timestamp. The browser regression explicitly exercises the early tick. The prior library, study and 72-start Maple suite passed. The isolated final acceptance build used the tree at research revision 819454e, fetched all three files again and passed 38 tests. Chrome passed the nine-section regression, all five demos, all 120 sealed study samples, 72 departures and 216 Maple flights. Local AI comparisons on 30, 20, 10 and 30 cells per side took 1.82, 1.47, 1.28 and 1.69 seconds respectively including HTTP and response transfer. The sampled worker RSS peak was 152.8 MiB on this Mac. These figures cannot establish the hosting limit. The commands are in [REPRODUCE.md](REPRODUCE.md). The website push at 21b1880 matched the Flight Lab tree in research revision 20d9b00 and triggered an automatic Render update. A fresh clone fetched all three assets, passed 38 tests and opened five sections in Chrome. See the [report](REPORT.md) for hosted observations. The first hosted assertion used a 5 s wait and timed out while a comparison computed. A 60 s wait succeeded. The hosted smoke test now explicitly allows for network and CPU waits. No changes to scoring, simulator clocks, model or trials.
