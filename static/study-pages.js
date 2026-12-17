import {
  q,
  svg,
  pct,
  sec,
  num,
  api,
  names,
  labels,
  download,
  escapeText as esc,
} from "./widgets.js";

const fields = {
  fov_deg: ["Horizontal field of view (°)", 72, 20, 110],
  tilt_deg: ["Tilt from vertical (°)", 0, 0, 55],
  altitude_m: ["Simulated altitude (m)", 100, 10, 250],
  resolution: ["Camera width (px, 16∶9)", 960, 224, 1920],
  offset_m: ["Forward camera offset (m)", 0, -10, 10],
  speed_mps: ["Travel speed (m/s)", 12, 0.5, 50],
  accel_mps2: ["Acceleration (m/s²)", 3, 0.1, 30],
  sensor_range_m: ["Sensor range (m)", 30, 0, 300],
  uncertainty_m: ["Range uncertainty (m)", 0, 0, 10],
  delay_s: ["Processing delay (s)", 0.25, 0, 30],
  budget_s: ["Flight budget (s)", 90, 5, 180],
};
const key = "aider.physical.1";
const defaults = () =>
  Object.fromEntries(
    Object.entries(fields).map(([k, r]) => [k, { value: r[1], basis: "Estimated" }]),
  );
export function settings() {
  try {
    return { ...defaults(), ...JSON.parse(localStorage.getItem(key) || "{}") };
  } catch {
    return defaults();
  }
}
export const calibration = () =>
  Object.fromEntries(Object.entries(settings()).map(([k, v]) => [k, v.value]));
function prototype(root) {
  const profile = settings();
  root.innerHTML = `<div class="head"><div><h1>Physical Prototype</h1><p>Stationary measurements and simulation settings</p></div><a href="/archive#prototype">Open the bench calibration workflow ↗</a></div>
 <section class="card inset"><div class="row"><h2>Camera and aircraft profile</h2><span class="tag">Simulation only</span></div>
 <p>Enter values from stationary tests and identify their source. Save to apply them to both mapped modes in this browser. The recorded pilot’s view and the original video protocol stay fixed.</p>
 <form id="profile"><div class="fields">${Object.entries(fields)
   .map(
     ([k, [label, , min, max]]) =>
       `<label>${label}<span class="pair"><input type="number" required name="${k}" min="${min}" max="${max}" step="${k === "resolution" ? "1" : "any"}" value="${esc(profile[k].value)}"><select name="${k}-basis" aria-label="${label} provenance"><option>Estimated</option><option ${profile[k].basis === "Measured" ? "selected" : ""}>Measured</option></select></span></label>`,
   )
   .join("")}</div>
 <label>Measurement notes<input name="notes" maxlength="500" placeholder="Instrument, date and setup" value="${esc(profile.fov_deg.notes)}"></label>
 <p id="width"></p><div class="actions"><button class="primary">Save profile</button><button type="button" class="btn" id="reset">Restore estimates</button><button type="button" class="plain" id="saveProfile">Export saved profile</button></div><p id="saved" role="status"></p></form></section>
 <section class="card inset"><h2>How settings affect the image</h2><p>Field of view, height, camera mount, tilt and resolution change what reaches the model. Within range, sensor uncertainty perturbs simulated height using the same seed for each policy. Above the sensor range the simulation uses the configured height. Delay, speed and acceleration change how many observations fit the budget. This flat-ground projection cannot establish safe clearance.</p><a href="#search">View autonomous search →</a></section>`;
  const form = q("#profile");
  const hint = () => {
    const v = Object.fromEntries(new FormData(form));
    q("#width").textContent =
      `Nominal ground width at zero tilt is ${num(2 * v.altitude_m * Math.tan((v.fov_deg * Math.PI) / 360))} m. Range sensor ${+v.altitude_m <= +v.sensor_range_m ? "in range" : "out of range"}.`;
  };
  form.oninput = hint;
  hint();
  form.onsubmit = (e) => {
    e.preventDefault();
    const d = new FormData(form),
      obj = defaults();
    for (const k in fields) obj[k] = { value: Number(d.get(k)), basis: d.get(k + "-basis") };
    obj.fov_deg.notes = d.get("notes");
    if (obj.delay_s.value > obj.budget_s.value) {
      q("#saved").textContent = "Delay exceeds the flight budget.";
      return;
    }
    if (Object.values(obj).some((x) => x.basis === "Measured") && !obj.fov_deg.notes.trim()) {
      q("#saved").textContent = "Include a note about the stationary measurement.";
      return;
    }
    localStorage.setItem(key, JSON.stringify(obj));
    q("#saved").textContent = "Profile saved for the next mapped search.";
  };
  q("#reset").onclick = () => {
    localStorage.removeItem(key);
    prototype(root);
  };
  q("#saveProfile").onclick = () => download("aider-profile.json", settings());
}
const link = (url, title) =>
  /^https:\/\//.test(url)
    ? `<a rel="noopener noreferrer" target="_blank" href="${esc(url)}">${esc(title)} ↗</a>`
    : esc(title);
export function sourceNote(r, full = false) {
  return `${full ? link(r.source, r.title) + " · " : ""}${esc(r.credit)} · ${link(r.license_url, r.license)}${r.notice ? "<br>" + esc(r.notice) : ""}${full ? "<br>" + esc(r.changes) : ""}`;
}
function table(head, rows) {
  return `<div class="overflow"><table><thead><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
const time = (s) => (s == null ? "—" : num(s, 2) + " s");
export function evidenceTable(r) {
  if (!r.reviewed) return `<p>${esc(r.reason)}</p>`;
  return `<p>${esc(r.annotation_source)} · ${esc(r.scope)} · ${r.hits} detected · ${r.misses} missed</p>
 ${
   r.events.length
     ? table(
         ["Event", "Source", "AI input", "Prediction", "Confirmed", "Delivery", "Delay"],
         r.events.map((e) => [
           labels[e.category] || "Other",
           time(e.first_source_s),
           time(e.first_input_s),
           time(e.prediction_s),
           time(e.confirmed_s),
           time(e.delivery_s),
           e.delivery_s == null ? "Miss" : time(e.delay_s),
         ]),
       )
     : "<p>No clear reference incident.</p>"
 }
 ${r.intervals ? `<details><summary>Locked visibility boundaries</summary><p>Original frame · ${esc(r.intervals.source.notes)}</p><p>Center crop · ${esc(r.intervals.center.notes)}</p><code>${esc(r.review_sha256)}</code></details>` : ""}
 <p>Reviewed negative footage ${time(r.normal_seconds)} · ${r.normal_false} false alerts · ${num(r.normal_false_per_minute, 2)} per normal minute</p>
 ${
   r.alerts.length
     ? table(
         ["Alert", "Time", "Review"],
         r.alerts.map((a) => [labels[a.label], time(a.delivered_s), esc(a.status)]),
       )
     : ""
 }`;
}
function comparison(split) {
  const modes = {
    center: "Original crop",
    multi: "Two scales",
    tiles: "Overlapping tiles",
    full: "Full frame",
    region: "Inset regions",
    smooth: "Three-sample mean",
    lower: "55% threshold",
    faster: "2 Hz",
    single: "One sample",
  };
  const paired = split.paired;
  return (
    table(
      [
        "Method",
        "Hits",
        "≤30 s",
        "Precision",
        "Recall",
        "F1",
        "Accuracy¹",
        "FPR¹",
        "False / min",
        "Duplicates",
        "Median CPU",
      ],
      Object.entries(split)
        .filter(([, x]) => x.summary)
        .map(([k, { summary: s }]) => [
          modes[k],
          s.hits + "/" + s.events,
          s.within_30s,
          pct(s.precision),
          pct(s.recall),
          num(s.f1, 2),
          pct(s.sample_accuracy),
          pct(s.sample_false_positive_rate),
          num(s.false_per_normal_minute, 2),
          s.duplicates,
          num(s.median_ms) + " ms",
        ]),
    ) +
    (paired
      ? `<p>Two scales vs. original crop, event recall difference ${num(100 * paired.event_delta)} percentage points. Site bootstrap 95% interval ${paired.cluster_ci95.map((x) => num(100 * x)).join(" to ")} points. Two-sided paired sign-flip p = ${num(paired.exact_two_sided_p, 3)} across ${paired.sites} event sites.</p>`
      : "")
  );
}
function byCategory(split) {
  const rows = [];
  for (const k of ["center", "multi"]) {
    const f = split[k].flights;
    for (const category of [...Object.keys(labels).filter((v) => v !== "normal"), "other"]) {
      const all = f
        .flatMap((x) => x.events)
        .filter((x) => x.category === category || (category === "other" && !x.supported));
      const delivered = f.flatMap((x) => x.alerts).filter((x) => x.label === category);
      const hit = all.filter((x) => x.delivery_s != null).length;
      const bad = delivered.filter((x) => ["false", "duplicate"].includes(x.status)).length;
      rows.push([
        k === "center" ? "Original crop" : "Two scales",
        labels[category] || "Other",
        all.length,
        hit,
        all.length - hit,
        bad,
        hit + bad ? pct(hit / (hit + bad)) : "—",
        all.length ? pct(hit / all.length) : "—",
      ]);
    }
  }
  return table(
    ["Method", "Category", "Events", "Hits", "Misses", "False or repeat", "Precision", "Recall"],
    rows,
  );
}
function routeReview(p) {
  if (!p) return "";
  return `<h3>Blinded review of Houston observations</h3><p>${p.observations} sampled views, each reviewed in the camera and the exact center crop. A single site is revisited. This secondary review measures visibility across the whole frame, even away from the four landmarks.</p>
 ${table(
   ["Policy", "Runs", "Visible", "In crop", "Delivered", "Missed", "≤30 s"],
   Object.entries(p.strategies).map(([k, s]) => [
     names[k],
     s.runs,
     s.camera_opportunities,
     s.input_opportunities,
     s.correct,
     s.missed,
     s.within_30s,
   ]),
 )}
 <details><summary>Timing for each route</summary>${table(
   ["Policy", "Seed", "Source", "Crop", "Prediction", "Confirmed", "Delivered", "Delay"],
   p.runs.map((r) => [
     names[r.strategy],
     r.seed,
     ...[
       r.first_camera_s,
       r.first_input_s,
       r.prediction_s,
       r.confirmed_s,
       r.delivery_s,
       r.delay_s,
     ].map(time),
   ]),
 )}<p>${esc(p.annotation_source)}</p></details>`;
}
function research(root, d) {
  const vid = d["live-pilot"],
    geo = d["route-pilot"],
    fresh = d["new-pilot"];
  root.innerHTML = `<div class="head"><div><h1>Research Results</h1><p>Completed trials · Separate from live predictions</p></div><button class="btn" id="download">${svg("download")}Export evidence</button></div>
 <section class="card inset"><h2>Recorded flights</h2>
 ${
   vid
     ? `<p>The target is at least 85% recognition and delivery within 30 seconds of first source visibility. The evaluation set includes one event outside the five classes and two excerpts at the same Minnesota site. These recordings had been used in historical research.</p>
 <h3>Evaluation · six recordings</h3>${comparison(vid.splits.evaluation)}
 <p class="hint">¹ Accuracy and false-positive rate use reviewed sample times. Precision, recall and F1 use events and deliveries. False alerts per minute use only reviewed normal time. Dashes indicate undefined rates or missing measurements. Uncertain intervals are excluded from the negative denominator.</p>
 <details><summary>Development · five recordings</summary>${comparison(vid.splits.development)}</details>
 <details><summary>Results by emergency category</summary>${byCategory(vid.splits.evaluation)}</details>
 <details><summary>All evaluation events and misses</summary>${vid.splits.evaluation.center.flights.map((f) => `<h3>${esc(f.id)} · original crop</h3>${evidenceTable(f)}`).join("")}</details>`
     : "<p>The recorded pilot caught 2 of 6 evaluation event appearances with each method. Both successes came from the same Minnesota flood. Two scales improved development results from 1 of 4 to 3 of 4 but added two false alerts in evaluation. Neither method reached 85%. The previously unseen Ill River flood also went unconfirmed. Neither method alerted on the Austin control. Download the written reports for methods, limitations and timing. Detailed trial exports stay on the research installation.</p>"
 }
 ${
   fresh
     ? `<h3>Supplemental blinded flights</h3><p>Blinded AI visual review of two additional recordings. Flooding was the only reviewed category. These are separate from the six historical recordings.</p>${comparison(fresh.methods)}
 ${Object.entries(fresh.methods)
   .map(
     ([k, v]) =>
       `<details><summary>${k === "center" ? "Original crop" : "Two scales"} · times and misses</summary>${v.flights.map((f) => `<h3>${esc(f.id)}</h3>${evidenceTable(f)}`).join("")}</details>`,
   )
   .join("")}`
     : ""
 }</section>
 <section class="card inset"><h2>Autonomous routes</h2>${
   geo
     ? `<p>${geo.runs.length} flights across ${geo.scenes.length} scenes. Camera and input opportunities count runs over reviewed landmarks. Unmatched alerts remain unverified because landmark coverage is sparse.</p>
 ${table(
   [
     "Policy",
     "Seen",
     "AI input",
     "Distance",
     "Elapsed",
     "Camera",
     "In crop",
     "Matched",
     "Missed",
     "Unmatched",
   ],
   Object.entries(geo.strategies).map(([k, s]) => [
     names[k],
     pct(s.mean_coverage),
     pct(s.mean_ai_coverage),
     num(s.mean_distance_m) + " m",
     time(s.mean_elapsed_s),
     s.camera_opportunities,
     s.input_opportunities,
     s.matched_alerts,
     s.missed,
     s.unmatched_alerts,
   ]),
 )}
 ${routeReview(geo.pixel_review)}<details><summary>Paired route statistics</summary><pre>${esc(JSON.stringify(geo.paired, null, 2))}</pre></details>`
     : "<p>In 90 matched flights, grid, Bayesian and MCTS covered 12.55%, 13.71% and 15.08% of the ground on average. In the secondary Houston review, 7 of 9 routes showed clear flooding, 4 of those delivered a correct alert and 3 succeeded within 30 seconds. These routes revisit one site.</p>"
 }</section>
 <section class="card inset"><h2>Preserved evidence</h2><div class="links"><a href="/archive#dashboard">Historical dashboard ↗</a><a href="/archive#results">Original study ↗</a><a href="/archive#tools">Archived exports ↗</a><a href="/archive#review">Blind review tools ↗</a><a href="/archive#flight">Controlled simulation ↗</a></div></section>`;
  if (!vid && !geo && !fresh) q("#download").textContent = "Export written reports";
  q("#download").onclick = () => download("study-results.json", d);
}
function methods(root, list, cat) {
  root.innerHTML = `<div class="head"><div><h1>Methodology</h1><p>How AIDER observes, predicts and evaluates</p></div></div>
 <div class="three">
 <section class="card inset"><h2>Live AI Patrol</h2><p>The original pilot controls the route. AIDER decodes the first frame at or after each sampling time. It runs the CPU classifier during this session. Video time determines detection delay even when processing slows playback.</p></section>
 <section class="card inset"><h2>Autonomous Search</h2><p>Each A* path selects a different sequence of views from historical USGS or NOAA images. Coverage and observed evidence update a search priority map. Seattle priors stay in their original study because these sites are elsewhere.</p></section>
 <section class="card inset"><h2>Controlled simulation</h2><p>Generated environments support placement, weather and regression experiments. The archive also contains precomputed video predictions and labelled composites.</p><a href="/archive#flight">Open simulator ↗</a></section></div>
 ${
   cat.models?.some((m) => m.id === "g3")
     ? `<section class="card inset"><h2>Generation 3 · selected system</h2>
<p>The spatial model and high-resolution network process the whole image with aspect-preserving padding. Separate probabilities can identify several tasks at once. A positive sample can trigger a review flag without meeting the stricter alert rule. Open Model details for each task’s thresholds and confirmation window.</p>
<p>Spatial overlays visualize the model’s predicted regions at reduced resolution. The specialist systems also track vehicles. A track cannot establish a crash by itself. All notifications stay inside the simulator.</p>
<p>Compare Models runs each system on identical source samples, then replays the saved results. Compare Algorithms uses fresh camera observations along each route. The simulator scores only reviewed events and observations after evaluation is revealed.</p></section>`
     : ""
 }
 <section class="card inset"><h2>Original AIDER classifier and confirmation</h2><p>The original 224 × 224 RGB center crop can lose edge evidence. Five probabilities describe the scene. By default two consecutive overlapping samples must agree at 75% or above. A simulated notification follows 0.25 seconds later in video mode. Two negative samples rearm each class. Consecutive detections of the same class can merge. Boxes are candidate person detections. The optional E00 model also boxed a basketball backboard during a spot check. Neither a box nor an action label establishes distress.</p>
 <p>For a blind study, independent reviewers receive anonymous source images and model crops with timestamps. Reviewers lock the reference intervals before scores are revealed. Study displays use “blinded AI visual review” for those judgments. Ordinary playback is a demonstration and has geographic metadata.</p>
 <details><summary>Original model identity and versions</summary><pre>${esc(JSON.stringify(cat.model, null, 2))}</pre></details>
 <a href="/archive#methods">Earlier protocols and credits ↗</a></section>
 <section class="card inset"><h2>Footage inventory</h2><p>Contains incident descriptions. Library patrols follow the recorded path. Imports can include documented shot changes.</p><input id="filter" type="search" placeholder="Search by place, event, date or license" aria-label="Filter flights"><div id="inventory"></div></section>`;
  const refresh = () => {
    const t = q("#filter").value.trim().toLowerCase();
    const entries = list.filter((f) => JSON.stringify(f).toLowerCase().includes(t));
    q("#inventory").innerHTML =
      entries
        .map(
          (
            f,
          ) => `<details><summary>${esc(f.code || f.id)} · ${esc(f.title || "Local recording")} · ${time(f.duration_s)}${f.available ? "" : " · unavailable"}</summary>
  <p>${esc(f.location)} · ${esc(f.date)} · ${f.width} × ${f.height} · ${esc(f.average_rate)} fps</p>
  <p>${esc(f.description)} ${esc(f.limitations)}</p><p>Source window ${time(f.source_start_s)} to ${time(f.source_end_s_exclusive)}. ${sourceNote(f, true)}</p><code>${esc(f.sha256)}</code></details>`,
        )
        .join("") || "<p>No matching flights.</p>";
  };
  q("#filter").oninput = refresh;
  refresh();
}
export async function page(view, root, cat, valid) {
  if (view === "physical") return prototype(root);
  root.innerHTML = '<p class="loading">Loading research…</p>';
  if (view === "research") {
    const d = await api("evidence");
    if (valid()) research(root, d);
  } else {
    const list = await api("inventory");
    if (valid()) methods(root, list, cat);
  }
}
