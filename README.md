# AIDER Flight Lab

**Environmentally Adaptive Emergency Search UAV** compares two questions. When does a classifier recognize an emergency along a recorded pilot’s path? How does changing a route change visibility and alert timing in a simulated environment?

[Verification report](VERIFICATION.md) · [Experiment exports (private ZIP)](https://github.com/Ishan-M2011/safety_drone_model/releases/download/flight-lab-assets-v1/aider-experiment-exports-v1.zip) · [Build and start](#clean-build)

## Visitor guide

- **Flight library** opens a real flood flight. Choose any of five recordings and press Play. Select the crop to compare the sampled input with its exact source frame. Use the timeline, replay, crop guide, and alert history to inspect the evidence. The known scene and the winning class are independent.
- **Route simulator** opens the saved south-facing experiment. Choose a start, heading and flood or wet-pavement control. **Run all three** executes the policies under the same settings. Switch routes on the shared clock, select a capture or delivery, and export JSON for the complete run or CSV for the observation table. Saved baseline is available at (0, 0) facing north or south.
- **Blind review** reserves two flights for a human reviewer. Complete the [review instructions](#blind-study) before reading the study manifest or looking at the source credits. The site does not require uploads.
- **Methods** explains the hypotheses, limitations and [historical evidence](EVIDENCE.md).

## Clean build

Use CPython 3.13.5. The build needs the [private asset release](https://github.com/Ishan-M2011/safety_drone_model/releases/tag/flight-lab-assets-v1) in the reference repository. Its 98,380,374-byte `flight-lab-v1.zip` contains the verified CPU export, the complete 72-view pack, four original logs, and seven licensed excerpts. No model, footage, checkpoints, credentials or generated results are committed. Visitors need only a browser with H.264 playback.

Give the build a short-lived read-only GitHub token for the reference repository, with Contents read access, via the `AIDER_ASSET_TOKEN` environment variable. Alternatively download `flight-lab-v1.zip` from the release and set `AIDER_BUNDLE` to its absolute path. An existing, unpacked `AIDER_ASSETS` directory is supported too. Keep secrets outside the checkout.

```sh
git clone --branch main https://github.com/Ishan-M2011/drone_web_folder.git
cd drone_web_folder
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m tools.build
python -m uvicorn app:app --host 127.0.0.1 --port 8841 --workers 1
```

Open [Flight Lab](http://127.0.0.1:8841/). The build verifies the ZIP, [88 individual asset hashes](protocols/assets.json), pack geometry and original traces. It decodes all presentation timestamps, runs the verified graph on each sampled demo frame, and generates lossless PNG crops and playback traces under `build/`. Only the five demos get video predictions. Runtime serves a fixed allowlist of movies, images, traces and site resources. It never serves the model or reads credentials from a visitor. For reproducibility, keep `assets/` and `build/` together. Run the build again after changing versions.

## Render configuration

[render.yaml](render.yaml) describes the Python web service on `main`. Configure `AIDER_ASSET_TOKEN` as a private service secret before the first build. Keep automatic deploys off. Only the build needs to fetch assets. The [Render FastAPI guide](https://render.com/docs/deploy-fastapi) and [Blueprint reference](https://render.com/docs/blueprint-spec) describe these settings.

- Build with `python -m pip install -r requirements.txt && python -m tools.build`.
- Start with `python -m uvicorn app:app --host 0.0.0.0 --port $PORT --workers 1`.
- Check `/healthz` for readiness, five demo flights and 72 views. Run one worker to share one CPU graph. Use an instance with adequate CPU and memory for video decoding.
- The site needs no live drone, socket relay, graphical display, training libraries, external media player, separate web build or persistent database. New comparison and study results are returned to the browser. Download them before closing the page.

## Reproduction and tests

```sh
python -m tools.baseline
python -m unittest discover -s tests -v
python -m pip install -r requirements-dev.txt
python tests/browser_acceptance.py --url http://127.0.0.1:8841
```

Run the last command with the application running and Google Chrome installed. It writes browser JSON, CSV and screenshots to `exports/`. It checks all demo samples and exercises review controls using substituted demo media. Synthetic test marks never reach the study scorer. The baseline command writes `build/verification/`. If you have the archived AIDER validation image, pass `--validation PATH_TO_IMAGE` to verify the historical example. The expected artifact is documented in [EVIDENCE.md](EVIDENCE.md).

[Demo manifest](protocols/library.json) records clip identities, authors, licenses, time cuts, conversion commands and hashes. Original material remains under its respective licenses. The source commands use FFmpeg 9.0.2. Playback and the normal build use the distributed MP4s and the pinned PyAV decoder. The traffic clip shows post-crash recovery. It cannot measure crash-onset timing. The former Socket.IO clients listened on different events, ran YOLOv8n and drew boxes. The current data path is `flight_lab/media.py` → `flight_lab/model.py` → `flight_lab/engine.py` → `app.py` → `static/player.js` and `static/library.js`. The 1 s sample interval and 0.25 s simulated delivery delay use presentation time. CPU inference, server processing and browser paint timing remain separate.

## Blind study

Use [Blind review](http://127.0.0.1:8841/#review). Review each complete flight. In the original and in the crop independently, mark first and last visible frames for every interval of clear inundation of normally dry ground. Pause for the exact decoded pair, step by one frame, use **Through end** for a continuing interval or **Never visible** for none. Check the declaration and choose **Lock marks & score** only when all four judgments are final. Select **Save marks** and **Export results** to download `blind-review.json` and `study-results.json`. Review state is local to this browser and origin. The reviewer must independently attest to a blind review.

The [protocol](protocols/scoring.md) defines A, B, C, missing values, exposure and correctness. The [locked manifest](protocols/study.json) contains event identities, author credits, independence checks and hashes. The files predate any study scoring. Missing human annotations leave all outcomes pending. To reproduce a submitted review locally, use `python -m flight_lab.study blind-review.json study-results.json`.

The appearance of U.S. Department of Defense visual information does not imply or constitute DoD endorsement.
