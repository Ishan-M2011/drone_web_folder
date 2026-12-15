# Two new recordings with a locked flood reference

A fresh reviewer saw only anonymous image sequences and their presentation timestamps, with original views and exact 224 × 224 crops separated. The **blinded AI visual review** covered all 4,046 frame presentations on numbered sheets with native-resolution inspection around transitions. Water needed to extend across normally dry ground. The reviewer locked the marks read-only before either method ran on these sources. These are visibility judgments from one AI reviewer. There was no independent human adjudication.

The [review protocol data](../protocols/visibility.json) bind the source files, sequence identifiers, intervals and reviewer notes to receipt SHA-256 `1463350b88d7672df27af2ee01b1d9f1af08d3dbd6ecf8b7d4f6355c010850ce`. Both full and crop clocks matched every packet presentation time. Indices are zero-based and inclusive. All times start with the first displayed frame of each selection. [Credits, licenses and source windows](real-recordings.md) apply.

| Recording | Original view | Center crop | Uncertain | First correct winner | First confirmed / delivered |
| --- | --- | --- | --- | --- | --- |
| Ill River, F18 | 0–220, 0.00–8.80 s | 0–218, 0.00–8.72 s | Original 221–348 and crop 219–348, through 13.92 s | Both at 0 s | Neither method confirmed. Both missed. |
| Austin, F06 | Never visible in 1,574 frames | Never visible in 1,574 frames | None | No flood event | No alerts with either method |

The Ill River excerpt begins already flooded. The time the flooding began in the world is unknown. The camera loses the boundary between pasture and water. At frame 349, moving water alone no longer establishes flooding on land. Austin is a 52.519-second flood-negative control, with zero false alerts per minute observed. This short exposure does not establish a zero long-term error rate.

## Two fixed rules, no tuning on these clips

The [pre-existing comparison](live-protocol.md) sampled the first frame at or after each second. Both methods require two consecutive overlapping views above or equal to 75% for the same winning emergency class. Delivery follows confirmation by 250 ms on the source clock.

| Measure | Original center | Full plus overlapping tiles |
| --- | ---: | ---: |
| Winner was flood during the nine clear samples | 4/9 | 6/9 |
| Other reviewed samples correctly negative | 57/57 | 57/57 |
| Uncertain samples excluded | 5 | 5 |
| Flood-only sample accuracy | 61/66 | 63/66 |
| Sample false-positive rate | 0/57 | 0/57 |
| Deliveries within 30 seconds | 0/1 | 0/1 |
| Event recall and F1 | 0, 0 | 0, 0 |
| Delivery precision | Undefined | Undefined |
| False alerts per reviewed negative minute | 0 in 56.519 s | 0 in 56.519 s |
| Median model processing per sample | 4.48 ms | 17.39 ms |

The original flood score at 0, 1, 2 and 3 s was 89.8%, 59.9%, 71.4% and 75.6%. At 4 s it fell to 11.0%. The two-scale selected scores started at 90.3%, 64.1%, 72.9% and 86.2%. No view confirmed twice in succession. Flooding survived the crop at onset. This miss cannot be explained by initial crop loss alone. High sample accuracy here mostly reflects negative samples. There is no finite delivery delay for either miss.

Run `python -m tools.score_supplement` after installing the two verified recordings. The scorer writes a new private directory under `exports/local` with raw observations, per-view hashes, UTC timestamps, latency, five scores, alerts, a summary and SHA256SUMS. The original run is `supplement-pilot` with summary SHA-256 `44e12c74d2cc3497ab7ab58c040c55bc1db5eae2ec6e32c999e031ccfcc65cc3`. Each new run updates the local dashboard copy in `build/new-pilot.json`. Timings vary by host. The browser exports session evidence independently.
