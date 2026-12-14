# AIDER Flight Lab research evidence

## Historical image validation

The [training script](https://github.com/Ishan-M2011/safety_drone_model/blob/c668701126559ef97772431f407347f691e778a2/archive/original-project/kaggle/aider_optimized/train.py#L55-L108) trained YOLO11n classification for three epochs. It shuffled each AIDER class separately with seed 42 and reserved 20% of each class, rounded down, for validation. The training log at `archive/local/early-training/models/drone-ai-aider-optimized.log` records **5,147 training images** and **1,286 validation images**. The split did not separate events.

The [historical validator](https://github.com/Ishan-M2011/safety_drone_model/blob/c668701126559ef97772431f407347f691e778a2/drone_kaggle_training/aider/historical_validation.py) reproduced **94.25% top-1 accuracy** (1,212/1,286) on this split. Its record, `historical-validator.json`, and the split inventory, `image-inventory.csv`, are in the research archive under `training_results/emergency_search/cross_site_improvements_20261127/aider/`. One historical validation image, `historical-validation-input/val/flooded_areas/0.jpg`, scored 98.7088% for flood in the local baseline check. These still-image results cannot establish performance on unfamiliar flights.

## Classifier and CPU export

| File | SHA-256 |
|---|---|
| Original `emergency_best.pt` | `f1dfdb4f35c2a2a7bdcc9ca2c5330a8f7527e268ee2eed4559dbc42aa903dd56` |
| Website `emergency_verified.onnx` | `2c6605dca4efbce148ffa76c7a3346a2ae262697a4e26469ea7d251c6dac7b7b` |

The [input pipeline](https://github.com/Ishan-M2011/safety_drone_model/blob/c668701126559ef97772431f407347f691e778a2/flight_lab/model.py#L53-L67) converts to RGB, resizes the short edge to 224 pixels using bilinear interpolation, center-crops 224 × 224, divides by 255 and supplies NCHW float32. The classifier returns five scene probabilities without incident coordinates.

The [export check](https://github.com/Ishan-M2011/safety_drone_model/blob/c668701126559ef97772431f407347f691e778a2/flight_lab/verify_export.py#L46-L93) compared Ultralytics CPU against ONNX Runtime CPU. Input crops were byte-identical, and winning classes agreed on 10/10 photographs. Across all 50 scores the maximum absolute difference was `7.748603820800781e-07` (about **7.75 × 10⁻⁷**), within the 0.0001 tolerance.

The parity record in the ONNX metadata field `aider_flight_lab` matches `config.model_info.parity` in all four archived runs. Matching the ten reference hashes from `flight_lab/local/reference/` to the inventory confirmed **nine training images and one validation image**. This check measures export consistency.

| Reference JPEG | Split | SHA-256 |
|---|---|---|
| collapsed_building_image0001.jpg | Train | `65ebcf4218fae611f0a5912db7205662dee630dd6549fc6c65c5426fdb704c4f` |
| collapsed_building_image0002.jpg | Train | `f4bb275960d7feae7347597affc92e55ecc346a0ed15b3fd38383f6962a17fc5` |
| fire_image0001.jpg | Train | `1e8433ab1b1a740e11460773c8ee97b7c78414aee0d8efad75a291e503911a39` |
| fire_image0002.jpg | Train | `d3fbacded5b7e7236fc505bf4084ad3475d0dddb56f581a351625bca90dd42cf` |
| flood_image0001.jpg | Train | `03a6df364defb970411fd2f5868172c0b6ab8bc59a1c1a66ddef2ba50fd6c308` |
| flood_image0002.jpg | Train | `5178020053f18beab8b8030e71a0ecca7d13ceba49871e86df4b941573f194d1` |
| normal_image0001.jpg | Validation | `c34a6c06a7792a26a5474344ffa36bc0fca6320fe1e844950618bce78318c3e3` |
| normal_image0002.jpg | Train | `ef02043d5ffe6df8eb6d465df9d2797f1696aa88c0ac7129c8631f88502514c0` |
| traffic_incident_image0001.jpg | Train | `65a6b3642695609944e2261073f586efe453a6e7f2744456b7cd9df99e233c45` |
| traffic_incident_image0002.jpg | Train | `01531682008cdee6a0e1b4a250429caa858ec24e5485198f4247780c86c18002` |

## Maple Crossing

The original installation’s `Verification.md` identifies each source revision. Each `baseline/<run ID>.json` in the asset bundle preserves the original three flights byte-for-byte.

| Departure and pinned settings | Flood run ID | Wet-road run ID |
|---|---|---|
| [North · 14155c9](https://github.com/Ishan-M2011/safety_drone_model/blob/14155c95aa7bf772dac4d8356405db6c31a4c022/flight_lab/experiments/maple-demo.json) | `36719d0b1c6242a3` | `ae63e7bf9993419a` |
| [South · c668701](https://github.com/Ishan-M2011/safety_drone_model/blob/c668701126559ef97772431f407347f691e778a2/flight_lab/experiments/maple-south.json) | `270173b742454f62` | `2e453027b40443c3` |

The [evaluator](https://github.com/Ishan-M2011/safety_drone_model/blob/c668701126559ef97772431f407347f691e778a2/flight_lab/scenery/render_pack.py#L241-L245) requires 31 of 6,144 full-frame rays to hit floodwater first. North met this criterion immediately. Facing south, fixed-grid and MCTS reached it at 5.9 s and Bayesian greedy at 12.8 s. The south departure was selected after the north trial on the same layout.

All 72 views ranked normal first. All six flood flights timed out at 90 s. Six controls had zero alerts in nine simulated minutes. The local baseline check matched all five scores exactly for 191 logged observations. Earlier visibility alone cannot rank recognition reliability. Differences in synthetic and real appearance remain a hypothesis.
