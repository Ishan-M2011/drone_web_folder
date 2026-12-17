# Measuring a flight

The [flight evaluator](../flight_lab/measures.py) accepts recorded observations after inference. A recording keeps its own presentation clock. A geographic path uses the simulated camera clock. The reference join and the classifier operate separately. Neither the live model nor the navigation policy reads the saved benchmark predictions.

## Recheck the original Generation 3 numbers

From a prepared local checkout with the private research files already in place, run

```sh
.venv/bin/python -B -m tools.verify_gen3_metrics
.venv/bin/python -B -m unittest discover -s tests -p test_measures.py -v
```

[The audit](../tools/verify_gen3_metrics.py) reads the signed development choice, ordered image hashes, test scores and reference ledger. It checks the algorithm and test hashes against the delivery receipt. It restricts the analysis to independent samples with consensus review and an identified UAS platform. The all-platform selection has a different denominator. It uses the original hash-checked temporal rule and recreates decisions with the archived scene probabilities and support tensors. The released archive stores the selected region support in the compact branch, which copied that tensor unchanged. The audit joins annotations only after replay. It checks every review or delivery by sample ID, task, timestamp and final status. This process tests the decision and measurement logic on frozen scores. Separate same-image inference checks are needed for ONNX equivalence.

The verification reproduced the following figures from **23,843 samples across 107 recordings**. All 681 review prompts and all 96 simulated deliveries matched the archive.

| Measure | Reproduced calculation | Result |
| --- | --- | ---: |
| Incident recognition | 14 of 19 | 73.68% |
| Within 30 seconds | 12 of 19, with misses retained | 63.16% |
| Encounter recognition | 15 of 22 | 68.18% |
| Known alert precision | 15 first hits divided by 15 hits, 9 duplicates and 49 incorrect deliveries | 20.55% |
| Unknown delivery outcomes | 23 of 96 | 23.96% |
| Precision bounds | Assume all 23 unknowns fail or all succeed | 15.63% to 39.58% |
| Four-task frame macro F1 | Mean of four masked per-task frame F1 scores | 25.83% |
| False alerts during verified normal time | 28 divided by 4.041889 observed hours | 6.93/h |
| Historical Mac CPU throughput | 2,133 observations in 156.927 seconds on the separate historical replay | 13.59 FPS |

| Frame category | TP | FP | TN | FN | F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Flood | 463 | 3,367 | 18,620 | 36 | 21.39% |
| Fire or smoke | 246 | 272 | 22,265 | 54 | 60.15% |
| Structural failure | 358 | 3,183 | 17,769 | 155 | 17.66% |
| Traffic incident | 57 | 2,582 | 16,580 | 76 | 4.11% |

The original report rounds precision and recognition to one decimal. An incident groups all recordings of one underlying event and emergency category. A single incident is credited once if any eligible encounter succeeds. An encounter is a recording-specific appearance of that incident. Precision uses encounter hits because alerts arise within individual recordings. The historical CPU calculation uses the signed serial timing receipt. It measures archived CPU playback including reading costs. Website session measurements have different boundaries.

## Interpret an individual experiment

* **Review and scope.** A known source hash must match its visibility lock. The original two excerpts and the Austin and Ill River follow-up have flood-only references. Other labels remain unscored. A missing annotation never establishes absence. A clear appearance of an unsupported emergency remains in the overall incident denominator. Unknown or ambiguous spans have no negative credit. The [import format](imports.md) supports scoped, partial and fully reviewed intervals, with optional confidence and independent crop judgments.
* **Visibility.** The original inclusive frame indices become half-open intervals using source PTS. The first clear source time and the first reviewed original center-crop time stay separate. For a full-frame or letterboxed view, the field includes the entire source at onset. Whether a small detail survives resizing is a separate visual question. The first sampled observation inside that interval is recorded separately. LADI uses a different crop and an altered AIDER input. Its exact processed visibility remains unknown without matching marks. Camera timestamps can precede the first successful sample. Unknown timing is left blank.
* **Prediction and delivery.** The first correct image decision during clear source visibility is independent of temporal confirmation. An eligible hit requires a matching category at the confirming observation and delivery by the end of the recording. A later delivery for the same visible encounter is a duplicate. A review prompt does not count as an alert. A terminal confirmation without delivery is expired. A wrong alert before onset never becomes a hit retroactively. Multiple separately identified encounters can appear in one recording. One alert can cover only one encounter, matched to the first still-uncredited matching incident in review order. Simultaneous same-class localization cannot be established from a scene prediction.
* **Timing.** Delay starts at first clear source visibility and ends at the first credited delivery. Recognition within 30 seconds includes exactly 30 seconds. Missing deliveries remain in the denominator. Session FPS divides completed frames by summed per-frame model processing seconds. Wall timing also includes worker calls. These omit browser rendering, user pauses and network transit. Server clock time and inference delay are logged independently of the presentation clock.
* **Rates.** Frame counts treat each known sample and category as one binary decision. Frame false-positive rate divides FP by FP plus TN. Unanswered observations and unknown labels have their own counts. Per-task F1 requires positive support. Four-task macro F1 requires support for all four tasks. Supported-task F1 is a separate diagnostic. Known precision includes first credited hits, wrong alerts and repeats. Unknown outcomes enter separately reported bounds. Unreviewed categories are out of scope. Recognition and recall divide credited hits by eligible encounters in the recording.
* **Exposure.** All four tasks must be known negative for a normal hour. A flood-negative excerpt yields category-specific negative exposure only. Each answered sample contributes at most 1.05 seconds toward the next observation, clipped at applicable reviewed boundaries, observation end and recording end. Category-specific false-alert rates use each task's reviewed negative seconds. A zero denominator gives an undefined rate.
* **Route evidence.** Ground coverage, model coverage, distance, elapsed time, information gain, revisits and repeated edges come from the final recorded navigation state. For the [Houston review](route-findings.md) only exact RGB hash and dimension matches inherit camera labels. The signed pilot record and the ordered camera and crop timestamps and pixel signatures must pass verification first. The camera endpoint follows the Generation 3 historical comparison. Crop visibility requires the matching original input hash. Unsupported poses stay unknown. Marks at a sampled pose never imply visibility during transit, so mapped paths supply no continuous normal exposure. Different routes or repeated starts on one map are dependent evidence.

## Export structure

Flight JSON retains the raw observations and the revealed review when available. The CSV uses one `section` per row. `summary` holds run totals and performance. `category` has confusion counts, frame F1, timing and alert metrics. `event` holds visibility and correct-alert timing, including misses. `alert` holds individual outcomes. The `observation` rows include frame identity, clock, input checksums, probabilities, navigation measurements and any failure. A hidden or interrupted summary yields a `run` row with the available observations. The CSV encoder only exports data already provided by the caller and performs no reference lookup. Incomplete runs stay outside completed-study estimates. Raw models, video and private annotations remain local.
