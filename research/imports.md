# Importing drone recordings

The local Flight Lab accepts a single video in the browser or a versioned JSON manifest for a whole library. The latter preserves provenance, visibility reviews and role assignments. Registration never starts inference. Use only footage you are authorized to analyze. Keep private recordings and manifests under an ignored directory such as `exports/integration/intake/`. Run the site on loopback, not an externally shared network interface.

## Add a recording from the browser

Choose a local file through the upload control. The Mac receives the file as a raw request body and validates one frame sequence at a time. Import time includes decoding the complete first video track to check the display clock. When registration succeeds the site selects a new recording code beginning with U. Playback and inference use the registered media.

The route is `POST /api/live/upload?filename=flight.mp4`. Send bytes directly rather than a multipart form. The server accepts only loopback requests and rejects cross-origin uploads. It ignores the original filename except for its extension. The browser cannot ask the server to fetch a URL. Uploads and private entries are disabled when the Render environment marker is present.

An upload has no reference annotations. Rates requiring reviewed labels must remain unavailable. To add independently prepared marks later, register the same bytes with a new manifest ID and the appropriate split. Local uploads stay under `exports/integration/library/` using the full SHA-256 plus file extension as the filename. Register that file in place.

## Register an existing collection

Run these commands from the website repository. The [working example](../protocols/import-example.json) uses the optional Ill River and Austin recordings already listed in the [original inventory](../protocols/recordings.json). It creates two registry entries and reuses the files in place. Its reviews come from the [earlier locked flood-only study](../protocols/visibility.json). They illustrate the format and are the same reviewed observations, so never count these aliases as fresh test data.

```sh
.venv/bin/python -m tools.import_library protocols/import-example.json
```

For a new collection, prepare a private manifest and compute each file digest with `shasum -a 256`. Include the source clips inside this repository. Local paths are resolved relative to the manifest. The importer reads clips in place. It rejects paths outside the repository. Keep originals in place after import.

```sh
.venv/bin/python -m tools.import_library exports/integration/intake/manifest.json
```

For authorized remote media, use `url` in place of `file` and explicitly permit each source host. The following command illustrates the syntax. Replace the example host and manifest with the approved source. The CLI accepts direct HTTPS links on port 443 that use a supported extension. It rejects embedded credentials, private destinations, redirects, playlists and HTTP links. The expected digest is required in advance. The importer stores only verified media and does not include the download URL in the catalog. Cite a public attribution page separately in `source`. Never put access tokens in attribution fields or commit a private manifest.

```sh
.venv/bin/python -m tools.import_library exports/integration/intake/manifest.json --allow-host media.example.org
```

Refresh the local site after CLI import. Each successful entry prints its U code, recording identifier, frame count and digest. Every completed record commits separately to the private SQLite index. An identical manifest can be rerun following an interruption. A changed registration needs a new recording identifier. The index refuses an identical file in both development and locked-test splits. Different edits of the same event can have different hashes. Keep the full incident, site and parent recording in one split.

## Manifest version 1

The root object contains the number `version` equal to 1 and a nonempty `recordings` array. Each entry describes one chronological recording.

| Field | Meaning |
| --- | --- |
| `recording_id` | Required stable ID of 1–96 letters, digits, underscores or hyphens, beginning with a letter or digit. |
| `file` or `url` | Exactly one local path or direct, authorized HTTPS media URL. |
| `sha256` | Required 64 lowercase hex digits for the precise media bytes. |
| `split` | Required `development`, `locked-test` or `unassigned`. Assignment records study purpose. It does not establish that a clip is independent or previously unseen. |
| `source`, `credit`, `license` | Required source citation, attribution and reuse terms. Public links use HTTPS. |
| `license_url`, `location`, `date`, `title`, `description`, `changes`, `limitations` | Optional metadata. Keep location neutral during blind demonstrations. Avoid personal details. |
| `rotation` | Optional clockwise correction in degrees, 0, 90, 180 or 270. Omit to use the encoded rotation metadata. |
| `cuts` | Increasing array of shot boundaries in elapsed seconds. Omit for one continuous shot. |
| `review` | Optional reference object, specified below. Omit entirely if unreviewed. |

### Recording a visibility review

Times are seconds from the **first displayed frame**. Each interval is a two-number array `[start, end]` that includes start and excludes end. Use the first display time after the last marked frame for the end, or the video duration at the end of a clip. For example, at 25 fps a last clear frame of 220 means the clear interval ends at 8.84 s. Frame 220 itself is displayed at 8.80 s. Intervals within each array are ordered and disjoint.

- `annotation_source` names the actual method, such as “blinded AI visual review”. `source_lock` optionally records the original SHA-256 receipt. A separate registration digest binds the normalized review to the file, ID and split. The register cannot verify the independence of an outside review.
- `scope` lists all reviewed categories drawn from `flooded_areas`, `fire`, `collapsed_building` and `traffic_incident`. Fire includes smoke. For a normal control, give the reviewed categories and put the reviewed negative spans under `normal`. A flood-only review makes no assertions about other emergencies.
- `events` holds one entry per incident. Include a distinct `id` and a `label` from the scope. Keep separate events of the same type separate. Multiple incidents can overlap in time.
- Each event requires `clear` intervals in the full source and can include `uncertain` spans. An ambiguous event can have an empty clear list and nonempty uncertainty. Optional `crop` and `crop_uncertain` arrays are independently marked baseline center-crop intervals. A missing or null crop means unreviewed. An empty crop list records no clearly visible crop frames. Never infer those marks from a model score. Optional `confidence` is reviewer confidence from 0 to 1, or null if unavailable.
- `reviewed_intervals` is optional. Supply it only for complete reviews covering all scoped categories in those spans. It establishes absence outside the marked events within those intervals. If provided, it must include every mark. Otherwise unmarked time stays unknown unless explicitly identified as `normal`. Unknown observations are never silently counted as correct negatives.

## Media and storage limits

MP4, M4V, MOV, WebM and MKV files require a decodable first video stream with strictly increasing presentation timestamps, known final duration and fixed dimensions. Registration retains integer display times, original time base and initial offset. The average frame rate is descriptive. It does not control scoring. Playback can use sampled frames for containers, rotations and codecs that do not play directly in the browser. An edit or cut does not become a new camera path.

Uploads and downloads have a 128 MiB per-file limit and a 192 MiB library storage budget including the index. Larger local media can be registered by reference within the repository. Supported recordings are at most two hours, two million frames and 8,192 pixels on either side, with up to 34 million pixels per image. The original media and model weights are never duplicated by manifest registration of a local file. Reloading a changed or missing source marks the entry unavailable. The private index stores no precomputed classification scores.

[Import tests](../tests/test_imports.py) cover a variable-rate, nonzero-start clip, multiple simultaneous events, independent crop labels, conflicting split assignments, permissions, cached remote fetches with mocked HTTP, a rejected checksum and the two real sample videos.

## Compare a registered recording

Choose the imported flight in model comparison and select two or more installed systems. Each model has its own confirmation state and sees the same decoded sample on the original pilot's path. The server checks the frame number, camera hash, dimensions, cut index and timestamp before accepting a matched group. Controlled comparisons over an orthophoto use fixed grid with seed 42. Autonomous strategy comparisons remain separate.

Only one local comparison runs at once. Pausing allows the current matched group to finish. If the process exits, the saved run becomes interrupted. Resume starts a new attempt on the same inputs, verifies model identities and recomputes from the beginning to rebuild tracking and confirmation state. Previously committed observations remain available under the earlier attempt number. The server checks recovered source timestamps and hashes against the saved prefix. Failed model answers stay unanswered. Accuracy and timing against the review are available only after a complete pass and explicit reveal.

The local experiment endpoints use `/api/experiments`. POST a JSON plan with `source` set to the assigned U code, `mode` set to `video` and `models` such as `["g3","g2","aider"]`. GET the same route for recent jobs. For a particular job ID, use the following suffixes.

| Request | Purpose |
| --- | --- |
| `GET /{id}` | Current attempt, progress and sample count |
| `POST /{id}/pause` or `POST /{id}/resume` | Pause at a matched frame or repeat an unfinished attempt |
| `GET /{id}/result?fmt=json&reveal=0` | Blind replay data with no reference join |
| `GET /{id}/result?fmt=csv&reveal=1` | Download observations and completed scoring when available |
| `GET /{id}/frame/{index}?lossless=1` | Rebuild the source frame by zero-based sample index, verify its RGB digest and return lossless PNG. Default playback uses JPEG. |

Use the optional `attempt` query parameter on result and frame requests to read earlier attempts. The replay header `X-Source-SHA256` hashes decoded RGB pixels. It differs from the PNG or JPEG file digest. A changed or missing source can prevent replay without erasing the original measurements.

The comparison store under `exports/integration/experiments/` is capped near 45 MiB. It retains compressed measurement records and timestamps without copying camera images. If the store fills, export the results, stop the local server and archive the complete directory in a private location before starting a new store. Keep all evidence inside authorized storage.
