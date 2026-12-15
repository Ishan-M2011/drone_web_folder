# Reproduce the Flight Lab study

Begin with the [clean build](../README.md#clean-build) and Python 3.13.5 on a clean checkout of the website. Use the committed requirements. The private [release](https://github.com/Ishan-M2011/safety_drone_model/releases/tag/flight-lab-assets-v1) supplies `flight-lab-v1.zip`, `study-results.json` and `aider-research-v2.zip`. A fine-grained token with read-only Contents permission for `Ishan-M2011/safety_drone_model` can fetch the assets. Put it only in the build environment. For offline use, keep all three files together and point `AIDER_BUNDLE` at the first ZIP.

The [research inventory](../protocols/research-assets.json) fixes the 153,849,839-byte supplemental archive by SHA-256 `6f47e629fc75470a988eefafd9e237d7cc5e39c303a7f9e6235239c9aa2b65e5` and 623 individual file hashes. The server uses the archive contents at `assets/research/`. Keep generated evidence outside Git. Source paths in the research repository are under `flight_lab_web/` for the current studies. The original `flight_lab/` tree remains separate.

## Check the evidence without replacing anything

From the website root, with the Python environment active and normal assertions enabled, run these commands. The optional CPU audits decode all study and patrol clips. Exact equality can depend on runtime kernels. Require identical winners and decisions and absolute differences no larger than 0.0001 per score.

```sh
python -m pip check
python -m unittest discover -s tests -v
python -m tools.audit_study
python -m tools.audit_release
```

The last audit re-decodes all nine patrol and legacy demonstration videos, repeats CPU inference and rescoring, compares crop hashes, delivery clocks and locked incidents, and independently counts synthetic exposures. The first study and new patrols have different annotation locks. Never ask a new reviewer to inspect a scored export before recording marks.

| File under `assets/research` | What to check |
|---|---|
| `trials.jsonl.gz` | One JSON object per trial including samples, scores when available, capture positions and times, outcomes, hidden evaluation events and source lock. |
| `flights.csv` | One row per trial. Blank timestamps are missing events. A deadline is a censoring time. Controls have zero targets even when a target type appears in the configuration. |
| `stats.json`, `pilot.jsonl` | Group counts, sensitivity, raw timing summaries, conditional distributions, paired intervals and curve points. |
| `patrol.json`, `patrol.csv` | Individual events, misses and timelines. The CSV gives times in each shot's clock. Normal exposure and false counts appear once per shot. For composite membership and duplicate alerts use the JSON. |
| `manifest.json`, `P01.pts.csv` through `P04.pts.csv` | Credits, source cuts, file hashes, decoded playback and source time mapping. See [footage](footage.md). |
| `blind-lock.json`, `agreement.json` | Inclusive intervals by channel and event, disagreements, evidence and reviewer type. The [receipt](../protocols/patrol-lock.json) precedes scoring. |
| `loop.json`, `compare-cpu.json`, `transforms.json`, `probes.json`, `seattle.json` | Original route investigation, probability replay, image ablations, scale challenge and geographical prior. |

For independent validation, keep a separate review directory. Use `python -m tools.anonymous DIRECTORY FILES...` locally. Give the reviewer only the anonymously named image sequences and presentation times. Keep the key separate. To export adjacent native frames, run `python -m tools.anonymous DIRECTORY --pixels ANONYMOUS_ID FIRST_INDEX LAST_INDEX` with inclusive indices. Follow [the blinded rules](patrol-protocol.md) and preserve the human or AI reviewer identity, independent marks and lock time in a separate sidecar. The prior two-flight form also supports a fresh human review. Do not replace the published lock. Avoid pooling composite and individual footage.

## Rerun the frozen simulation

Use a dedicated working directory with space for 6,300 records. Science analysis uses SciPy 1.17.1 in addition to the server requirements. Keep the scientific dependencies out of the Render build. The bootstrap seed is 5009. [Evaluation parameters](evaluation.md) and [file hashes](../protocols/evaluation.json) were committed [before execution](https://github.com/Ishan-M2011/safety_drone_model/commit/ec3fcc48dd875c4e3939ee36f4a2db6e3f1b1e72).

```sh
python -m pip install scipy==1.17.1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
work=$(mktemp -d)
echo "$work"
python -m tools.loop_audit "$work/loop.json"
python -m tools.pilot "$work/pilot.jsonl"
nice -n 10 python -u -m tools.batch "$work/eval"
python -m tools.batch "$work/eval" --verify
python -m tools.statistics_v2 "$work/eval" "$work/result" "$work/pilot.jsonl"
```

To resume a batch, reuse the same `work` value and repeat the batch command. Existing matching rows remain in place. Verification fails on a missing trial or changed protocol. Aggregate into a new directory each time. Do not run `--freeze` on this version. A change to experimental source requires a new version and fresh seeds. Wall times and CPU metrics vary across machines.

To recompute all charts without performing new inference, expand the released trial log in a new directory, then use the same analysis. The loader allows only expected keys in design order.

```sh
work=$(mktemp -d)
export work
python - <<'PY'
import gzip, json, os
from pathlib import Path
from tools.batch import design, validate, locate
from flight_lab.core import ASSETS
root = Path(os.environ["work"]) / "recorded"
protocol, sha = validate()
with gzip.open(ASSETS / "research/trials.jsonl.gz") as f:
    for line, (key, *_) in zip(f, design(protocol), strict=True):
        row = json.loads(line)
        assert row["key"] == key and row["lock"] == sha
        dst = locate(root, key)
        dst.parent.mkdir(exist_ok=True, parents=True)
        with gzip.open(dst, "xb") as out:
            out.write(line)
PY
python -m tools.batch "$work/recorded" --verify
python -m tools.statistics_v2 "$work/recorded" "$work/recalculated" assets/research/pilot.jsonl
cmp assets/research/flights.csv "$work/recalculated/flights.csv"
cmp assets/research/stats.json "$work/recalculated/stats.json"
```

Identical local versions produced matching summaries. Investigate architecture-specific numerical differences at the level of decisions and individual statistics. See [Seattle](seattle.md) for chronological downloads, [models](models.md) for the private native checkpoint experiments and [range probes](probes.md) for the optional person detector. The public application does not ship training archives, raw dispatch records or the E00 model.

## Browser acceptance

Start one Uvicorn worker following the README. In a separate shell with Chrome, install `requirements-dev.txt` and run the [legacy browser checks](../README.md#reproduction-and-tests) plus the following. The output directory is external to the site.

```sh
python tests/research_browser.py http://127.0.0.1:8841 "$(mktemp -d)"
```

The checks cover both viewport sizes, the shared playback clock, back-seeking, repeated route requests, a sampled crop digest, disabled ground truth until the end, profile import, composite edits and downloadable evidence. A single temporary 429 is injected by the local browser. No rate limit is triggered deliberately on the live service. An optional `--smoke` flag limits checks on a hosted deployment.
