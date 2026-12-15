# Real aerial recordings

The [recording inventory](../protocols/recordings.json) lists **18 playback options** with 27,757 frames across 1,097.345 seconds. Each opens with its own playback clock. P03 and study-b are disjoint excerpts of the same Minnesota flight. Count them together when measuring independent flights.

These recordings show what the camera captured along an existing path. A different route cannot be tested by reordering the frames. Source descriptions provide context. They do not establish when a particular hazard became visible, who needed help, or whether a detector was correct.

## New footage

| ID and public source | Seconds | Credit | Visible details and limits |
| --- | ---: | --- | --- |
| [lake-charles](https://www.dvidshub.net/video/770004/aerial-footage-near-roosevelt-street-neighborhood-lake-charles-louisiana) | 74.474 | Kenneth Matheson and Michael Baker, USACE ERDC | Full released video track. The camera turns across blue-covered roofs after Hurricane Laura. |
| [orange-county](https://www.dvidshub.net/video/817014/drone-overflight-footage-orange-county-oil-spill-response-oct-6-2021) | 66.333 | Richard Brahm, U.S. Coast Guard | Shoreline crews during an oil spill response. The excerpt ends before the first transition. The amount of oil cannot be determined from the frames. |
| [key-bridge](https://www.dvidshub.net/video/918042/b-roll-key-bridge-response-drone-footage-and-incident-command-post) | 9.843 | Brandon Giles and drone operator Claudio Giugliano, U.S. Coast Guard | One angle of the collapsed bridge and ship. The date field and identifier indicate 2024. The caption says 2023. |
| [pine-island](https://www.dvidshub.net/video/861566/operation-blue-roof-flamingo-bay-pine-island) | 12.479 | Thomas Spencer and the SAJ UAS Team, USACE Jacksonville District | A single pass over damaged waterfront homes after Hurricane Ian. The source disagrees on the day in October 2022. |
| [kilauea-rescue](https://www.usgs.gov/media/videos/kilauea-volcano-uas-mission-aid-rescue) | 19.319 | USGS and DOI Office of Aviation Services, with Hawaiian Volcano Observatory and NASA Ames support | Moving lights near homes during a rescue. Low light, bright glare and the USGS watermark remain. The selected shot avoids an explanatory graphic. |
| [austin](https://commons.wikimedia.org/wiki/File:Austin,_Texas_filmed_with_a_drone.webm) | 52.519 | [Lars Plougmann](https://www.flickr.com/photos/criminalintent/10747664346/) | Original WebM ascent through the tree canopy toward a skyline. A locked, flood-only review found no clear flooding. |
| [ill-river](https://commons.wikimedia.org/wiki/File:2018-01_Ill_flood_drone.webm) | 17.960 | Antoine Lamielle | Single silent excerpt of the Commons 480p VP9 rendition distributed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). |

The five federal sources designate their work public domain in the United States. The MP4s keep a contiguous range of the published H.264 video packets with no audio, re-encoding or stitched shots. Austin is an unchanged [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/) work. Credit the author and source, identify changes and preserve share-alike terms for adaptations.

Keep the [DVIDS usage conditions](https://www.dvidshub.net/about/copyright) and the following notice with DVIDS material. Public release does not waive privacy, publicity or trademark interests.

The appearance of U.S. Department of War (DoW) visual information does not imply or constitute DoW endorsement.

## Existing recordings and exclusions

The [four research recordings](footage.md), [five library clips](../protocols/library.json) and [study pair](../protocols/study.json) retain their original files, licenses, credits, timing and historical records. Their exported playback copies use 24 fps. P01, P03 and P04 had pending Commons community license review when audited. The original audit records matching creator pages offering Creative Commons reuse. Study-b shares the P03 source. Keep original attribution, license links and edit disclosures with playback.

The inventory separates excluded leads from playable IDs. The San Francisco FPV license review was unresolved. The full Ill River montage includes ground footage, titles and music. Only the separately verified silent shot is playable. The Coast Guard helicopter hoist and the Los Angeles County Fire deployment are context only. The [King County thermal rescue](https://www.kirklandwa.gov/Whats-Happening/News/Missing-Woman-Safely-Recovered) and [Franklin Fire rescue site](https://www.franklintn.gov/Home/Components/News/News/9803/1354?arch=1&npage=10&seldept=1) have viewing links without a verified grant to package them. AI inspection of sampled frames and checks for abrupt visual changes support continuity screening only. They cannot rule out subtle edits or certify an entire flight.

## Local installation

From the project root, run the following commands with the existing Python environment.

```sh
.venv/bin/python -B -m tools.install_recordings
.venv/bin/python -B -m tools.install_recordings --check
.venv/bin/python -B -m unittest discover -s tests -p test_recordings.py
```

The default installer reads the seven additions under `exports/cloud-intake/government/` and `exports/cloud-intake/work/`. A directory with the same filenames can be supplied via `--source PATH`. It also recognizes a `footage/` subdirectory. It stages copies under the ignored `assets/recordings/` directory, checks byte counts and SHA-256, then publishes each file without replacing an existing one. Repeating the command verifies previously installed copies. The asset root follows `AIDER_ASSETS`. The eleven older films stay in `research/`, `video/` and `study/` under that root. The check command verifies all eighteen and lists any missing or modified files.

Use `--download` to allow a fallback to the pinned public sources for missing additions. Use `--only austin` or repeat `--only ID` to limit the selection. Downloads use no credentials. Reproducing a federal MP4 from the original public release uses the existing FFmpeg 9.0.2 command line in stream-copy mode. A different muxer build may write a different container. The installer rejects changed hashes. For Key Bridge the checks cover the fixed HLS playlist, intermediate video-only MP4 and final selected clip. Copying ready-made playback files, previewing and sampling require no external FFmpeg executable.

## Reproducing the Ill River excerpt

The installer first looks for a verified `ill-river.webm`. If only the original `ill.webm` is available in the intake, the installer verifies it and copies one video stream from source PTS 66.124 s inclusive to 84.084 s exclusive. The first source video PTS is 0.004 s. At 25 fps the selection covers source frames 1,653 through 2,101, beginning at a keyframe. Playback PTS run from 0 to 17.920 s. All 449 compressed packet hashes match the source in order. Audio and source container metadata are removed. The full source never becomes a playback option.

To reproduce the file with FFmpeg 9.0.2 in a fresh working directory containing the pinned source, run

```sh
ffmpeg -v error -nostdin -threads 1 -protocol_whitelist file -ss 66.124 -i ill.webm -frames:v 449 -map 0:v:0 -an -c:v copy -map_metadata -1 -fflags +bitexact ill-river.webm
shasum -a 256 ill-river.webm
```

The output SHA-256 is `e848b5492ed69c36b4d4063f1b69653b77769fdc5b5cf0f58f2bda5263adb058`. Retain the source link, credit, edit description and CC BY-SA 4.0 terms for the excerpt.

## Frame timing

`Flight(id, hz)` decodes in presentation order with one PyAV decoder thread. It emits an RGB image, elapsed seconds since the first decoded presentation timestamp and a zero-based frame index. The first frame at or after each fixed sampling time is used. Gaps skip missed ticks. A frame is emitted at most once. Sampling runs until exhaustion, retaining ticks inside the final partial second. No timestamps are inferred from the average frame rate.

`preview(id, seconds)` returns the frame displayed at that position. At the end it returns the last frame and its measured time. It uses a packet timestamp index for the registered one-packet-per-frame streams, seeks to a preceding keyframe and checks the decoded timestamp. Preview reads do not advance a running flight.
