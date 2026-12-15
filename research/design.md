# Simulator design and physical evidence

The question is whether the next search decision changes when the camera sees an incident. Recorded material holds the path fixed. Maple Crossing provides an exact comparison with two earlier experiments. The new synthetic worlds allow the planner to change the next image.

## Camera and scene choices

| Approach considered | Evidence and cost | Decision |
|---|---|---|
| Existing Blender views | Maple has 72 baked views for two conditions and four headings on nine cells. A 20 × 20 grid with four headings, five layouts, three weather settings and two target states already needs 48,000 views before changes to target placement, time or calibration. No local Blender command was available for a new benchmark. | Keep Maple intact for regression. |
| Headless 3D engine | [Godot server documentation](https://docs.godotengine.org/en/stable/tutorials/export/exporting_for_dedicated_servers.html) describes headless operation. Recording rendered pixels would still need a working rendering pipeline, engine installation and 3D assets. No comparable calibrated worlds were present. | Revisit for future offline rendering. No engine speed comparison was performed. |
| CPU pinhole camera | [Pillow perspective transform](https://pillow.readthedocs.io/en/stable/reference/ImageTransform.html#PIL.ImageTransform.PerspectiveTransform) samples a texture using an inverse mapping. Projecting simple solids adds depth cues with the same camera geometry. See [the pilot](evaluation.md) for measured costs. | Used for configurable views and matched CPU trials. |

[World generation](../flight_lab/world.py) assigns streets, lots, trails, sand, water, vehicles, vegetation, buildings and people to stable coordinates. [Rendering](../flight_lab/render.py) projects texture, silhouettes, shading and incident shapes from a selected pose. The nine themes cover urban, downtown, residential, forest, park, beach, river, floodplain and highway settings. The five evaluation layouts are fixed. All other settings are demonstrations. Map edges and occlusions matter. The terrain plane is flat, tree and solid occlusion uses boxes, some motion is cosmetic and hazard shapes are stylized. Thin features and overlap can differ between the renderer and the visibility calculation. There is no measured terrain model, fluid dynamics, smoke physics or validation of visual realism. Interpret recognition on these images as a synthetic stress test.

[Geometry](../flight_lab/geometry.py) uses a focal length in pixels of width divided by twice the tangent of half the horizontal field of view. The camera follows heading, mounting offsets and pitch. For a 480 × 270 image, resizing the short edge to 224 gives width 398. The input uses columns 87 through 310 inclusive. The default 18 m height, 66° horizontal field and 72° downward pitch give a central crop swath of about 14 m. A 9 m step creates overlap. Accelerating and braking at 2 m/s² takes about 4.24 s per 9 m stop before yaw and sampling. One 90 s trial cannot sweep a 180 m square at this cadence.

The map shows theoretical frusta. Coverage counts unobstructed ground samples, with 16 per cell. Repeated ground exposure, unique positions and the fraction of ground searched measure different behaviors. A capture is taken at a settled pose. The moving icon interpolates between captures. Timing uses simulation seconds. The exact source and model crop can be requested separately from compressed display previews.

## What each algorithm knows

[Planner](../flight_lab/policy.py) takes navigation geometry, timing, strategy, seed, camera footprint estimates and prior probabilities. It has no access to event locations or identities. A* connects adjacent traversable cells. Fixed grid approaches the southwest corner and starts a serpentine sweep. Greedy values the next action. MCTS estimates future value by simulating sequences. Both can turn in place. The revised planner penalizes repeated observations and time and provides an exploration fallback. Beliefs include probability that the target is absent. A single-target posterior is approximate when exploring multiple incidents.

In the [trial runner](../flight_lab/trial.py), the search-only planner receives negative evidence at each delivery. The evaluator checks the resulting path against hidden locations. This defines the time to a first opportunity without revealing earlier contacts to the planner. Later events are scored on that same path. For AI trials the update uses one minus the scene's normal probability over the footprint. It cannot localize an incident. Confirmation requires two qualifying consecutive deliveries. Decision, arrival and actual CPU times are separate. When the optional offline person detector runs, only its own boxes are used to test projected person centers. No model supports diagnosing distress.

The server limits active simulations to one concurrent research job, at most 120 s per browser flight, 40 m altitude and 1280 × 720 capture. Larger settings within the schema are available offline. Media inference and the statistical study are performed offline. The browser replays their timestamped results. The simulator uses active inference when selected. Phone messages stay inside the simulation.

## Stationary calibration

Plan 17 and project records identify the F450 platform, Raspberry Pi 4, Pixhawk, OV5647 and HC-SR04. Earlier shopping and planning documents describe other camera and frame options. Those entries, a proposed mass target, landing gear drawings and the nine suspension photos in `Drone_Center_of_Mass.jpg` do not supply a measured three-dimensional camera mount or a loaded mass. No usable bench log established a particular sensor error or Pi latency. No hardware was operated.

The local profile supports measured, calculated, manufacturer-specified, estimated and unavailable entries. Save or import a JSON profile in Prototype & Calibration and select it in Exploration Mode. Use the same seed, route and weather for a paired comparison. Research Mode always retains the frozen estimates.

| Quantity to record | How it changes the simulation |
|---|---|
| Loaded mass in g and a supported horizontal force estimate in N | When both are present acceleration uses force divided by mass in kg, capped at 5 m/s². Otherwise the estimated 2 m/s² remains. Mass alone cannot determine acceleration. |
| Actual capture resolution, lens field of view, pitch and forward, right and up offsets from the reference point | Change ground intersection, apparent scale, pixel dimensions and crop. |
| Repeated stationary sensor readings against known distances | Use reading minus reference bias, repeat standard deviation and validated maximum range. In range, the speed cap uses a lower clearance estimate of height plus bias minus two standard deviations. The coefficient 0.6 per second and 1 m/s floor are simulation assumptions. Typical short-range measurements cannot constrain an 18 m scene. |
| Pi acquisition time, CPU processing time and simulated message transit | Replace the 80, 250 and 100 ms estimates separately. Preserve distributions and software settings externally. Select a documented value for a given run. |

All entries need provenance. A specification is distinct from a bench observation. A measured-profile result remains unavailable until actual stationary records exist. The model has no connection to actuators or live emergency systems.
