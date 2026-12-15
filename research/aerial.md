# Mode B · Search over aerial photographs

## Install and check

From the repository root, run these commands in the project environment.

```sh
python -m tools.install_aerial
python -m unittest discover -s tests -p test_aerial.py -v
```

The installer checks [73 pinned JPEGs](../protocols/aerial.json) in the ignored `assets/aerial` directory. It imports missing files from `exports/cloud-intake/geo` before trying the original HTTPS URLs. Use `--offline` to forbid downloads. A changed mosaic or corrupt file fails verification. Keep the original intake for reproducibility because USGS periodically updates its imagery. No network request occurs when a flight starts.

## Source and scale

| Photographs | Date | Approximate ground sampling | Credit and reuse |
| --- | --- | --- | --- |
| Dallas downtown, residential streets, highway, lakeside park, forest, meadow and the East Fork wetland near Combine | 2022-07-04 | 0.60 m per pixel, 960 m per side | [USGS, USDA, The National Map, NAIP](https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPImagery/ImageServer), US public domain |
| Houston streets after Hurricane Harvey | 2017-08-30 | 0.52 m per pixel, 664 m per side | [NOAA National Geodetic Survey](https://www.fisheries.noaa.gov/inport/item/59048), CC0 |
| Fort Myers Beach damage and shoreline after Hurricane Ian | 2022-09-30 | 0.27 and 0.53 m per pixel, 342 and 547 m per side | [NOAA National Geodetic Survey](https://www.fisheries.noaa.gov/inport/item/67923), CC0 |

The two Florida scenes overlap. Keep them together in any study split. NAIP uses NAD83 UTM zone 14N. For NOAA, multiply Web Mercator pixel spacing by the cosine of the center latitude to estimate local ground spacing. The latitude and longitude readout is approximate. NOAA advises against using these historical photographs for navigation, critical decisions or litigation.

## Why mosaics

A fixed video constrains the pilot path. Indexed individual photographs and multi-view reconstructions need dense coverage, compatible poses and adequate overlap. Terrain or photogrammetry could improve oblique viewing if matching elevation or multi-angle source data become available. A north-up orthomosaic already covers every ground point in each selected square. A single CPU perspective transform can sample a fresh view for any supported pose. No people, incidents, annotations or scenery are added.

The camera is stabilized toward map north. Tilt is measured from nadir and offset is forward in metres. The full field must fit the photograph. The assumed range controller applies one seeded, bounded error per flight only within its configured range. All defaults are estimates. The reconstruction assumes flat ground. It cannot restore missing detail, reveal occluded surfaces or resolve people simply by increasing output resolution.

## Replaying a decision

`Search.observation()` describes the pending capture and `observe()` returns RGB pixels. Run inference on those pixels. Pass the scores, selected crop and all evaluated input boxes to `advance()`. Positions and polygons use normalized image coordinates from the upper left. The returned pose and clock belong to the evaluated frame. The next pose is in `next_observation`. Travel includes acceleration, cruise, braking, delivery delay and minimum sampling interval. Actual inference duration is measured separately by the caller.

The planner sees geometry, time and delivered scores. A uniform 5% independent cell prior avoids transferring Seattle geography to Texas or Florida. The selected crop updates occupancy odds using one minus normal probability and an assumed 80% sensitivity and specificity. Fractional overlap and prior exposure discount evidence. The 24 × 24 heat map uses these uncalibrated probabilities to guide search. Information gain sums posterior-to-prior relative entropy in bits. Camera and classifier coverage count separate unions on a denser subcell grid. Revisits count frames overlapping previously seen ground. Repeated edges track path reuse.

All methods use the existing four-neighbor A* over the same bounded, obstacle-free lattice. Fixed grid sweeps alternating rows. Bayesian greedy ranks estimated gain per second. MCTS uses 24 UCT forecasts up to three moves deep with diminishing returns. Neither adaptive policy resamples a visited destination. No simulated classification enters the real update.

Tests use explicit score fixtures to isolate decision logic and real JPEGs for registration and camera checks. Incident accuracy and first visibility require independent review of map regions before examining predictions. Coverage alone cannot establish recognition.
