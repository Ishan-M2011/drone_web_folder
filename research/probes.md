# Supplementary range challenge

Separate from the locked route study. At nadir above (5,5), present each target and an empty control in the same five development-independent layouts, three lighting conditions and three altitudes (9, 18, 36 m). This isolates camera scale from routing, subject to occlusion. No crowd. Forced target locations are geometric stimuli and can put an object on implausible terrain. No discarded probes. Each set has 15 person, 15 negative and 60 scene hazards per altitude. Measure AIDER top class for scenes, separately compute person box inclusion of the target's projected center when physically visible. A person box cannot classify distress. Keep the one-class E00 detector offline owing to its CPU cost and limited recall.

Use Python with OpenCV in the offline environment, python -m tools.probes PATH_TO_PINNED_E00_ONNX OUTPUT_JSON. Include the output in the private bundle. Never add a model binary to Git.
