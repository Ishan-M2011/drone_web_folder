# Optional person detectors and action research

A box marks a possible person in source-image pixels. It does not establish distress, injury, a missing person, or a need for rescue. An empty frame can contain missed people. The water model can also respond to people on shore. These ONNX adapters operate independently of the AIDER scene classifier.

## Local setup

Run these commands from the web checkout after staging the operator's private exports. The first command installs all three detectors and both Aeriform components. To select individual models, append any of `e00`, `land`, `water`, or `aeriform`.

```sh
.venv/bin/python -B -m tools.install_people
.venv/bin/python -B -m unittest discover -s tests -p test_people.py -v
```

The installer reads only named ONNX files and JSON receipts under `exports/cloud-intake/assembly/`. It checks every selected export before it replaces files in `assets/detectors/`. Both directories are ignored by Git. There is no download, pickle loading, model training or fallback to substitute weights. Keep all model files private.

| Installed file | Staged source relative to the assembly | Checks |
| --- | --- | --- |
| `e00.onnx` | `01-start/models/land-e00.onnx` | Package checksum, embedded E00 source digest and graph contract |
| `land.onnx` | `03-models/models/land/person_dynamic_fp32.onnx` | Source and export checksums in both parity receipts, person class, stride, license |
| `water.onnx` | `03-models/models/water/person_dynamic_fp32.onnx` | Independent water source and export checksums, person class, stride, license |
| `encoder.onnx`, `temporal.onnx` | `03-models/models/aeriform-early/{frame_encoder,temporal_head}.onnx` | Package checksums, 8-frame input, 13-label order and tensor signatures |

[The runtime](../flight_lab/people.py) pins each SHA-256 and checks it before ONNX Runtime parses the graph. Both dynamic exports carry an Ultralytics AGPL-3.0 notice. The E00 and Aeriform files have no embedded license. Their presence establishes no redistribution permission. Check applicable model and dataset rights before any public use. The early Aeriform package lacks an independent source-checkpoint lock. Its metadata reports a one-clip parity comparison.

## Image inference

`people.available()` lists installed detectors with verified signatures. `people.detect(id, image)` accepts a PIL RGB image. Each entry in `boxes` has a `person` label, a confidence and `xyxy` coordinates from the original frame, ordered left, top, right, bottom. A score represents model output and has no calibrated interpretation as risk.

| ID | Input | Confidence cutoff | NMS IoU | Intended comparison |
| --- | --- | ---: | ---: | --- |
| `e00` | 1280 square | 0.25 | 0.50 | COCO epoch-zero person comparator |
| `land` | 960 long edge with minimal stride-32 padding | 0.07884404808282852 | 0.60 | Historical unified NOMAD and MOBDrone land route |
| `water` | 768 native tiles, stride 576, resized to 960 square | 0.45112302899360657 | 0.60 per tile, 0.45 across tiles | One-frame MOBDrone screen, experimental cutoff |

The local receipt `03-models/reference/receipts/archives.json` records the historical land and water settings. The water cutoff originally applied after registering three earlier frames and combining evidence. The website processes a single frame and borrows only the cutoff. The archived temporal performance and the separate epoch-10 swimmer results cannot be attributed to this adapter. The water checkpoint and early action exports are separate experiments.

Water tiles start at zero and end flush with the far edge. Short frames are extended at the bottom or right with RGB 114. Box centers in padding are discarded. The adapter clips edges to the image and suppresses duplicates using the source coordinates. A frame requiring more than 32 tiles is rejected to bound the size of the in-memory input sheet.

The `input` image shows the actual model pixels before conversion to NCHW float32 and division by 255. Water results use a row-major sheet of all tiles. `tile_origins` pairs each tile with its source offset. `inference_ms` sums the single-threaded CPU graph calls. `processing_ms` includes preprocessing, decoding, waiting, and any first-use model initialization. Neither timing includes video capture, transport, or browser rendering.

### Preprocessing check

The historical scripts used OpenCV linear interpolation. The website uses a NumPy half-pixel bilinear kernel with 11-bit weights and RGB 114 padding. On Austin frame zero at 1280 × 720, resizing to 960 × 540 differed from rounded float64 bilinear interpolation by at most one intensity unit, with a mean absolute difference of 0.0481 over all channels. Pillow's antialiased bilinear resize differed from the website kernel by up to 24 units on that same input. The web environment has no OpenCV, so these checks do not establish bitwise parity with the earlier pipeline. Small score differences can move boxes across a threshold.

## Supplied-track action experiment

`people.classify_track(samples)` is a separate research function. Each sample is a tuple of source frame number, nonempty track identifier, PIL RGB frame and source-pixel person box. Supply eight observations of the same person at four-frame intervals within one continuous shot. The caller must verify identity and continuity. The function checks the identifiers, frame spacing, image geometry and box bounds. A single image, duplicated snapshot or scene label cannot supply a track.

The early Aeriform preprocessing expands each box by 18% per side, fits it on a black 112 × 112 canvas and passes RGB values in [0, 1] to the encoder. The graph includes its own normalization. Eight 576-dimensional embeddings feed the 13-class temporal head. The result includes the full softmax vector and both export hashes. The model must select among its training labels even for unfamiliar behavior. A high score gives no assurance of correctness. The later multi-model action fusion and the fixed-camera traffic classifier are outside this interface.

## Local smoke test

The tests use original media from `assets/recordings/` when both the clips and relevant graphs are installed. They skip the corresponding private checks on a source-only checkout. The geometry, interpolation, input validation, threshold and NMS tests use no private files.

| Observation | Result from one CPU run |
| --- | --- |
| `austin.webm`, frame 0 | E00 returned two boxes at 0.866 and 0.336. The unified model returned one at 0.108. |
| `orange-county-817014.mp4`, frame 0 | Two overlapping water tiles produced zero boxes above cutoff. |
| Austin frames 0, 4, …, 28 | A manually inspected track at [580, 390, 644, 506] yielded the action label “carrying” at 0.9999. |

In a browser spot check of Austin frame 0, the 0.866 E00 box aligned with a person and the 0.336 box enclosed a basketball backboard. That apparent false positive remains visible in playback. This was a single unblinded visual check.

These are execution checks. The box counts and action prediction have no independent accuracy labels. See [the model audit](models.md) for historical cohorts and their limitations.
