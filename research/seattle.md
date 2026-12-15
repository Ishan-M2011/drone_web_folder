# Seattle dispatch density for the simulated search experiment

Protocol fixed on December 14, 2026, before scoring the November dispatch file.

## What a call means

The [City of Seattle catalog](https://data.seattle.gov/Public-Safety/Seattle-Real-Time-Fire-911-Calls/kzjm-xkqj) describes one record per Seattle Fire Department 911 dispatch, identified by incident number. The [public-domain API](https://data.seattle.gov/resource/kzjm-xkqj.json) provides a response type, a call timestamp and coordinates. StudentResearchPlan-17 calls this crime data. A dispatch establishes neither a crime nor an independently verified emergency, visible victim, searched route or rescue outcome. No real emergency services are connected. The site uses aggregates only.

## Chronology and evidence already seen

* Use the archived August 1 through October 31, 2026 dispatch file for every historical map. Score the resulting maps on November 1 through 30, 2026. Midnight boundaries refer to the published floating timestamp, interpreted as Seattle wall time. Repeated clock hours at the fall daylight-saving transition remain distinct calls by incident ID.
* This is a retrospective chronological holdout. [Earlier Seattle work](https://github.com/Ishan-M2011/safety_drone_model/tree/6be69c713c1306a161779fa1ea6a25dc3f9acc17/drone_kaggle_training/seattle) already examined November 1 through 25 for a separate forecasting question. Report November 26 through 30 separately as a small sensitivity check. Respect the unrelated prospective water-rescue study by excluding December 2026 and later dates.
* In the earlier 60 × 47 study, the August–September model with time and dispatch type improved October count MAE from 0.08980 to 0.08714 per space–time cell. Its per-call location log loss worsened from 5.78240 to 5.78861. A later November development comparison also found worse location log loss under broader geographic smoothing. These archived comparisons motivate a simple static location prior here. The resolutions, windows and score units differ across studies.
* Require valid incident number, call time, coordinates and type. Record exclusions and daily coverage. Count the first eligible occurrence of an ID once. Reject dates outside the declared period and any cross-period ID overlap. A date with no eligible records fails the build. Nonempty days cannot guarantee complete reporting. Record source hashes, row counts and exclusions. Never tune on November.

## What is tested

Use the earlier geographic extent, latitude [47.45, 47.75) and longitude [−122.50, −122.1475). Divide each axis into 10, 20 or 30 equal intervals. Assign each accepted historical coordinate directly at each resolution. Intervals include their southern and western edges. The top left cell is northwest, with columns increasing east and rows increasing south. For grid width N, cell index = row × N + column.

Choose a fixed half-count for every cell. The historical spatial probability is (historical calls in cell + 0.5) / (all historical calls + 0.5 × N²). This prevents zero-probability blind spots. All types and hours contribute equally per call. Freeze the map before opening November. Compare against uniform probability 1/N² and a second comparison that spreads the historical prior's total mass on previously active cells equally among those cells, leaving unseen-cell probabilities intact. This helps separate the benefit of avoiding empty areas, including open water, from learning concentration within populated areas.

The primary outcome at 20 × 20 is mean negative natural log probability assigned to the observed November call cell. Lower values are better. Show the historical advantage as uniform loss minus historical loss, with a percentile interval from 2,000 paired calendar-day bootstrap draws seeded at 20261101. Resampling whole dates preserves within-day clustering but assumes days are exchangeable and does not account for seasonal shifts. Also report the sum over cells of squared probability errors against a one-hot outcome, averaged over calls (multiclass Brier score), capture among the top 10% of cells with fractional weight for cutoff ties, and mean absolute cell-count error over the entire evaluation period. Forecast the period total by scaling the historical calls per day by evaluation days. Include cells with zero observations. The other grid widths and the final five days are sensitivity checks.

Describe the 24-hour distribution, common response types, repeating locations, geographic concentration and selected text indicators for freeway, vehicle, brush and water settings. A shared reported coordinate may be a shared dispatch point or geocoding convention. There is no measurement of land cover, weather, population at risk, visibility or actual site of injury. Response-type strings provide limited context. No response type, future hour, future location or future frequency enters the historical map.

## How the fictional transfer works

The simulator scales the full latitude and longitude ranges to the full height and width of each fictional grid. Each cell receives the same probability as its Seattle counterpart. This preserves relative position and clustering while changing distances, area, roads, shorelines and land use. The assumption is deliberately testable and unsupported for field routing. One simulated cell is not a Seattle city block.

Only the historical arrays under `grids` can initialize a planner. The separate `test_grids` arrays contain empirical November cell fractions with no smoothing. They are restricted to generating synthetic target locations in a secondary transfer comparison. Encounters in those trials are simulated draws from a future distribution. They are not historical rescue replays. Keep independent placement trials and matched controls separate. Evaluate route results against the same placements, starts and camera conditions. A dispatch forecasting advantage does not establish a search or recognition advantage.

## Reproduction and frozen launch

Use Python 3.13 and the site's existing dependencies. Run from the web project root. Set `WORK` to an external folder. The original build used an existing archived August–October JSON and a November 2026 API download stored there. To reconstruct in a new folder, add `--download` to the first build command. This asks the City for only the five required fields. The resulting `seattle.json` is for the asset bundle. The source snapshots remain private working files.

```sh
WORK="$HOME/AIDER-lab-assets/seattle-work"
.venv/bin/python -B tools/seattle.py --directory "$WORK"
.venv/bin/python -B tools/seattle.py --directory "$WORK" --check
.venv/bin/python -B -m unittest tools.seattle
```

The builder refuses to overwrite an existing output. The check recomputes it offline and requires byte equality. Each input is sorted by datetime then incident number, encoded as compact UTF-8 JSON with sorted keys and a final newline, and verified against a pinned SHA-256. If the City later revises an observation, the build stops. Recover the archived snapshots to reproduce this version. Raw byte hashes can differ between the archive and the API due to formatting.

| Snapshot | Original file SHA-256 | Canonical SHA-256 |
|---|---|---|
| dispatch_2026-08-01_2026-11-01.json | `e456ad570391f5cc0d34e85c6f6c6f0b53debb8c282d2cdf65774ad1376ef435` | `4fc2911aa0e89bed66593a61680c211efb58e518f70f9c804ba81c29deecb3ac` |
| dispatch_2026-11-01_2026-12-01.json | `caa5cda73565eeab9ee7fe7cd83044f2fdc2efe5a59386ade7a0b6233d95dd4e` | `c07d42fc7264d17e9c43b37341b2e9775d60b166af9b013524585bf998e27517` |

The protocol above the reproduction heading was frozen before the November query, SHA-256 `4fb1a53c3a00574dbaa05b67d7c81410deab95f26a93167989983b392217b6fd`. AI assisted in code, analysis and interpretation. No annotations of individual cases were made.

## Findings from the frozen calculation

Across all 92 historical days, 29,530 of 29,672 rows qualified, or 321 calls per day on average. Coordinates were missing or invalid on 128 records and 14 fell outside the rectangle. November contributed 9,519 of 9,528 rows over 30 days, averaging 317 per day. Nine had unusable coordinates. No date was empty, no eligible ID repeated within a period and no ID crossed periods.

The primary 20 × 20 forecast assigned more probability to later dispatch cells than either baseline. The mean improvement over uniform was **1.876 nats per call** with a 95% paired day-bootstrap interval of **1.847 to 1.904**. The 40 highest-probability cells contained 7,205 November calls. Only two calls fell in previously inactive cells.

| November on 20 × 20 | Log loss ↓ | Brier ↓ | Top 10% capture ↑ | Calls per cell MAE ↓ |
|---|---:|---:|---:|---:|
| Uniform | 5.991 | 0.9975 | 10.00% | 35.68 |
| Equal weight within previously active cells, unseen mass retained | 4.947 | 0.9929 | 28.57% | 22.84 |
| Historical counts | 4.115 | 0.9685 | 75.69% | 2.58 |

The second baseline shows why a simple comparison with uniform can overstate what history adds. Just 140 of 400 cells had any calls in August–October. Accounting for this alone reduced loss by 1.044 nats per call. Weighting the active cells by their call frequency reduced it a further 0.832. The busiest historical cell (zero-based row 9, column 9, latitude 47.600–47.615, longitude −122.341375 to −122.323750) contained 3,644 historical and 1,184 November calls. In a fictional world this produces a strong central concentration regardless of its terrain.

| Sensitivity analysis | Eligible calls | Uniform log loss | Historical log loss | Historical top 10% capture |
|---|---:|---:|---:|---:|
| 10 × 10, November | 9,519 | 4.605 | 2.978 | 68.27% |
| 30 × 30, November | 9,519 | 6.802 | 4.788 | 79.54% |
| 20 × 20, November 26–30 | 1,427 | 5.991 | 4.132 | 74.28% |

Compare losses within a row. Increasing grid resolution changes the number of outcome classes. The five-day subset is nested within November and offers limited evidence about long-term changes.

### What the dispatch mix implies

* Of 11,620 distinct historical coordinate pairs, 3,984 appeared more than once. These accounted for 74.1% of calls. In November, 6,858 calls (72.0%) shared exact reported coordinates with a historical call. This makes repeated reporting locations an important alternative explanation for apparent forecasting skill.
* Historical calls peaked in the 13:00 hour at 1,656 and reached their lowest count in the 04:00 hour at 616. In November the corresponding peak and minimum were 528 at 15:00 and 208 at 04:00. These are counts by published clock hour, without daylight-saving exposure adjustment.
* The historical file had 112 distinct eligible response types. Aid Response accounted for 14,603 calls (49.5%). Medic Response added 3,271 and Auto Fire Alarm added 1,699. These broad response labels dominate the probability map.
* Labels containing MVI accounted for 766 historical and 229 November calls. Freeway appeared on 154 and 56, Brush Fire on 194 and 22, and Water Rescue Response on 25 and four. The groups overlap. Four water-rescue calls provide little evidence for using this all-call map in a water search. An alarm or aid dispatch can also occur indoors and be invisible to an aerial camera.

### Verification

[Research source and launch](https://github.com/Ishan-M2011/safety_drone_model/commit/24c92f7d965d61722b8f7d42dce6e3095de24009) produced an aggregate of 48,978 bytes, SHA-256 `a73ec8373eb17c08478903c8c108b5cac15dfaeec8d69da3ce6f01cb13efa5b4`. The canonical digest of the historical grids alone was `d8fa738e2f5acf6f2d5a3c108edf16090b26b6f5ee481968dd94d387c69d8d48` before and after evaluation. A fresh download into an empty directory and a separate offline check both reproduced the aggregate exactly. All three unit tests passed, covering map orientation, boundary handling, invalid and duplicate records, date coverage, cross-period overlap, a change in simulated holdout locations and known uniform scores. Raw records and generated maps are excluded from Git.
