import { q, labels, pct, num, escapeText as h } from "./widgets.js";

const shortTime = (t) => (t == null ? "—" : num(t, 2) + " s");
const classes = {
  ...labels,
  fire: "Fire or smoke",
  collapsed_building: "Structural damage",
  other: "Other",
};
export const taskName = (k) => classes[k] || k;
export const active = (m) =>
  m.positive?.length
    ? m.positive.map(taskName).join(" + ")
    : m.model_id === "aider"
      ? "Normal"
      : "No positive class";
export const top = (m) => (m.winner in m.scores ? pct(m.scores[m.winner]) : "—");
export const label = (m) =>
  m.positive?.length > 1
    ? active(m) + " · highest " + top(m)
    : active(m) + (m.winner in m.scores ? " · " + top(m) : "");
export const modelOption = (m, current) =>
  `<option value="${m.id}" ${m.id === current ? "selected" : ""} ${!m.available ? "disabled" : ""}>${h(m.name)}${m.available ? "" : " · unavailable"}</option>`;
export function matchedSummary(pairs, names) {
  if (!pairs.every(([, m]) => m.summary)) return "";
  return `<section class="card inset"><div class="row"><h2>Matched results</h2><span class="tag">This experiment</span></div>
  ${table(
    [
      "System",
      "First correct delivery",
      "Recognized",
      "≤30 s",
      "Missed",
      "False",
      "Duplicates",
      "Unknown",
      "Outside scope",
      "Precision",
      "Frame F1",
      "Pipeline FPS",
    ],
    pairs.map(([id, m]) => {
      const s = m.summary,
        t = s.totals;
      return [
        h(names[id]),
        shortTime(t.first_correct_delivery_s),
        s.reviewed ? t.hits + "/" + t.events : "—",
        t.within_30s,
        t.misses,
        t.false_alerts,
        t.duplicates,
        t.unknown_alerts,
        t.out_of_scope,
        pct(t.precision),
        pct(t.supported_frame_f1),
        num(s.performance.fps),
      ];
    }),
  )}
  <p class="hint">Times follow the original camera clock. Frame F1 averages tasks with reviewed positives in this run. A dash means the outcome is unavailable. Pipeline FPS measures per-model work and excludes playback, decoding and other models.</p></section>`;
}
function table(head, rows) {
  return `<div class="overflow"><table><thead><tr>${head.map((v) => `<th>${v}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((v) => `<td>${v ?? "—"}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function resultSummary(m) {
  const b = m.benchmark;
  return `<strong>${b.hits}/${b.events} recognized</strong> · ${b.within_30s} within 30 s · ${pct(b.precision)} alert precision${b.macro_f1 != null ? " · " + pct(b.macro_f1) + " frame macro F1 · " + num(b.false_per_normal_hour, 2) + " false alerts / normal hour" : ""}`;
}
export function modelCard(m) {
  const study = !!m.recipe;
  return `<h3>${h(m.name)}</h3>
 <p>${h(m.generation)} · ${h(m.input_size)} RGB · ${num(m.size_bytes / 1e6)} MB · CPU</p>
 <p>${study ? "Each task has an independent probability. A frame can have zero or several positive classes. Image decisions and alert decisions have separate cutoffs." : h(m.policy_text)}</p>
 ${table(
   ["Task", "Image", "Alert", "Confirmation"],
   m.supported.map((k) => {
     const rule = m.policy?.[k],
       gate = rule?.rule || rule;
     return [
       taskName(k),
       pct(m.image_cutoffs?.[k]),
       pct(m.thresholds?.[k]),
       rule
         ? `${gate.kind === "ewma" ? "EWMA · α " + gate.alpha + " · " + gate.n + " samples" : h(gate.kind) + " · " + (gate.hits || gate.n) + "/" + (gate.window || gate.n)}`
         : "See settings",
     ];
   }),
 )}
 ${m.spatial ? "<p>Colored regions show spatial evidence for inundation, water, smoke, flame or damage. Water can occur naturally. The flame layer is inferred from RGB. These regions can include false positives.</p>" : ""}
 ${m.vehicles ? "<p>Vehicle boxes at 50% show tracked road objects. Motion evidence can contribute to the traffic score. A vehicle alone cannot confirm a crash.</p>" : ""}
 ${m.policy ? "<details><summary>Frozen policy, cooldowns and rearming</summary><pre>" + h(JSON.stringify(m.policy, null, 2)) + "</pre></details>" : ""}
 <div class="studyNote"><small>HISTORICAL BENCHMARK</small><p>${resultSummary(m)}</p><p>${h(m.source)}</p></div>
 <h3>SHA-256 · ${study ? "decision lock" : "model"}</h3><code>${h(m.sha256)}</code>
 ${Object.entries(m.components || {})
   .map(([k, v]) => `<p>${h(k)}</p><code>${h(v)}</code>`)
   .join("")}`;
}
export function historical(models) {
  return `<section class="card inset"><h2>Generation 3 study</h2><p>Historical results on the same locked drone panel of 19 incidents. The study recorded 23,843 observations across 107 recordings. Current flight measurements appear in each flight report.</p>
 ${table(
   ["System", "Recognized", "≤30 s", "Alert precision", "Frame macro F1", "False / normal h"],
   models
     .filter((m) => m.recipe)
     .map((m) => {
       const b = m.benchmark;
       return [
         h(m.name),
         b.hits + "/" + b.events,
         b.within_30s,
         pct(b.precision),
         pct(b.macro_f1),
         num(b.false_per_normal_hour, 2),
       ];
     }),
 )}
 <p>The selected shared model found 14 incidents. Of 96 notifications, 15 matched encounters, nine repeated a detection, 49 were false and 23 were unjudged. Precision uses 15 of 73 judged notifications. The separate CPU study ran at 13.6 FPS across 2,133 observations. All alerts here are simulated.</p></section>`;
}
export function report(s) {
  if (!s) return "";
  const p = s.performance,
    t = s.totals;
  return `<div class="facts3"><div><small>Observations</small><strong>${p.answered} / ${p.samples}</strong></div><div><small>Search time</small><strong>${shortTime(p.search_time_s)}</strong></div><div><small>Pipeline FPS</small><strong>${num(p.fps)}</strong></div><div><small>Median model</small><strong>${num(p.median_inference_ms)} ms</strong></div></div>
 <p class="hint">${p.unanswered} unanswered · ${num(p.p95_inference_ms)} ms p95 inference${p.wall_fps == null ? "" : " · " + num(p.wall_fps) + " FPS including worker overhead"}. Rates exclude the playback clock.</p>
 ${p.coverage != null ? `<p>${num(p.distance_m)} m · ${pct(p.coverage)} ground observed · ${pct(p.ai_coverage)} model input · ${p.revisits} revisits</p>` : ""}
 ${
   !s.reviewed
     ? "<p>Unscored recording or route. There is no matching reference for these observations. No accuracy or false-alert rate is inferred.</p>"
     : `
 <p>${h(s.annotation_source)} · ${h(s.split || "reviewed")} · ${s.scope.map((k) => h(taskName(k))).join(", ")}${s.reviewed_samples != null ? " · " + s.reviewed_samples + " reviewed samples" : ""}</p>
 <div class="facts3"><div><small>Recognized</small><strong>${t.hits}/${t.events}</strong></div><div><small>Within 30 s</small><strong>${t.within_30s}</strong></div><div><small>Misses</small><strong>${t.misses}</strong></div><div><small>Duplicates</small><strong>${t.duplicates}</strong></div></div>
 <p>${pct(t.recognition)} recognized · ${pct(t.timely_fraction)} within 30 s · ${pct(t.precision)} precision · ${pct(t.recall)} recall · ${pct(t.supported_frame_f1)} mean frame F1 (${t.positive_categories} tasks with positives) · ${pct(t.false_positive_rate)} false-positive rate</p>
 <p>${t.false_alerts} false alerts · ${t.unknown_alerts} unknown · ${t.out_of_scope} outside review scope · ${num(t.false_per_normal_hour, 2)} false per normal hour · ${shortTime(t.normal_s)} reviewed normal</p>
 ${
   s.events.length
     ? table(
         ["Event", "Visible", "In view", "Predicted", "Confirmed", "Delivered", "Delay", "Outcome"],
         s.events.map((e) => [
           h(taskName(e.category)),
           ...[
             e.first_source_s,
             e.first_input_s,
             e.prediction_s,
             e.confirmed_s,
             e.delivery_s,
             e.delay_s,
           ].map(shortTime),
           h(e.status),
         ]),
       )
     : "<p>No clear incident was marked in the reviewed observations. This cannot rule out an incident outside those views.</p>"
 }
 <p class="hint">In view means the labeled area entered the input field. Resizing can still remove fine detail. Dashes indicate unavailable evidence or an undefined rate.</p>
 <details><summary>Per-category results</summary>${table(
   [
     "Category",
     "Found",
     "Missed",
     "Frame precision",
     "Frame recall",
     "Frame F1",
     "False / negative h",
   ],
   Object.entries(s.per_category).map(([k, v]) => [
     h(taskName(k)),
     v.hits,
     v.misses,
     pct(v.frame_precision),
     pct(v.frame_recall),
     pct(v.frame_f1),
     num(v.false_per_negative_hour, 2),
   ]),
 )}</details>
 ${
   s.alerts.length
     ? table(
         ["Notification", "Confirmation", "Delivery", "Assessment"],
         s.alerts.map((a) => [
           h(taskName(a.label)),
           shortTime(a.confirmed_s),
           shortTime(a.delivered_s),
           h(a.status),
         ]),
       )
     : ""
 }`
 }`;
}
export function drawSpatial(r) {
  const layer = q("#overlay")?.value,
    mask = r?.overlays?.[layer],
    canvas = q("#spatial");
  canvas.hidden = true;
  q("#boxes").style.display = layer === "vehicles" || layer === "person" ? "block" : "none";
  if (!mask) return;
  const im = new Image(),
    shades = {
      flooded_areas: [19, 199, 255],
      fire: [255, 128, 26],
      flame: [255, 51, 16],
      water: [47, 117, 255],
      collapsed_building: [255, 47, 112],
    };
  canvas.dataset.frame = String(r.measurement.index);
  im.onload = () => {
    if (q("#overlay")?.value !== layer || canvas.dataset.frame !== String(r.measurement.index))
      return;
    canvas.width = im.width;
    canvas.height = im.height;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(im, 0, 0);
    const rgb = ctx.getImageData(0, 0, im.width, im.height);
    for (let i = 0; i < rgb.data.length; i += 4) {
      rgb.data[i + 3] = Math.round(rgb.data[i] * 0.78);
      rgb.data.set(shades[layer], i);
    }
    ctx.putImageData(rgb, 0, 0);
    canvas.hidden = false;
  };
  im.src = mask;
}
export function trend(rows) {
  const data = rows.slice(-60),
    keys = Object.keys(data[0]).filter((k) => k !== "normal");
  const colors = {
    flooded_areas: "#198bc0",
    traffic_incident: "#7857bd",
    fire: "#e07620",
    collapsed_building: "#0b837b",
  };
  const points = (k) =>
    data
      .map((s, i) => [(i * 480) / Math.max(1, data.length - 1), 56 - 52 * s[k]].join(","))
      .join(" ");
  return `<svg viewBox="0 0 480 60" aria-label="Last 60 probability readings"><path d="M0 30h480" stroke="#dce5e8" stroke-dasharray="3 5"/>${keys.map((k) => `<polyline fill="none" stroke="${colors[k]}" stroke-width="2" points="${points(k)}"/>`).join("")}</svg><div class="legend3">${keys.map((k) => `<span style="color:${colors[k]}">● ${taskName(k)}</span>`).join("")}</div>`;
}
