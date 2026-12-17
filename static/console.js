import { page, calibration, settings, evidenceTable, sourceNote } from "./study-pages.js";
import {
  svg,
  names,
  pct,
  sec,
  escapeText as esc,
  q,
  api,
  download,
  modal,
  displayMap,
  labels,
  pretty,
  num,
} from "./widgets.js";
import {
  active,
  top,
  label,
  taskName,
  modelCard,
  modelOption,
  report,
  drawSpatial,
  trend,
  historical,
} from "./instruments.js";
import { comparisons } from "./comparison.js";
let modelID,
  blind = true;
const system = () => catalog.models.find((m) => m.id === modelID);
const screens = {
  models: "Compare Models",
  live: "Live AI Patrol",
  search: "Autonomous Search",
  strategies: "Compare Algorithms",
  research: "Research Results",
  physical: "Physical Prototype",
  methodology: "Methodology",
};
const root = q("#app");
let catalog,
  version = 0,
  sessions = new Set(),
  selected = "F01",
  site = "houston-harvey",
  strategy = "grid",
  view = "live",
  controls = { method: "center", hz: 1, threshold: 0.75, confirmations: 2, detector: null };
let running = false,
  records = [],
  last,
  descriptor,
  current,
  video,
  timer,
  activeSource,
  elapsed = 0;
const src = () => catalog.flights.find((f) => f.code === selected);
const scene = () => catalog.scenes.find((s) => s.id === site);
function surveyName(s) {
  return (
    { "fort-myers-ian": "Fort Myers Beach · 1", "fort-myers-shore": "Fort Myers Beach · 2" }[
      s.id
    ] || s.title.split(",")[0]
  );
}
const onVideo = () => view === "live";
const isGeo = () => view === "search";
const option = (id, label, active) =>
  `<option value="${esc(id)}" ${id === active ? "selected" : ""}>${esc(label)}</option>`;
const opt = (pairs, id) =>
  Object.entries(pairs)
    .map(([k, n]) => option(k, n, String(id)))
    .join("");
const stop = (id) => {
  if (!id) return;
  sessions.delete(id);
  fetch("/api/live/close/" + id, { method: "POST", keepalive: true }).catch(() => {});
};
function cancel() {
  version++;
  running = false;
  clearTimeout(timer);
  video?.pause();
  video = null;
  sessions.forEach(stop);
  current = null;
  descriptor = null;
  last = null;
  records = [];
  elapsed = 0;
}
window.addEventListener("pagehide", cancel);
window.addEventListener("hashchange", route);
q("#menu").onclick = () => {
  q("#nav").classList.toggle("open");
  q("#menu").setAttribute("aria-expanded", q("#nav").classList.contains("open"));
};
q("#panel button").onclick = () => q("#panel").close();
q("#panel").addEventListener("click", (e) => {
  if (e.target === q("#panel")) q("#panel").close();
});
function failure(err) {
  running = false;
  video?.pause();
  clearTimeout(timer);
  const p = q("#error") || root;
  p.hidden = false;
  p.innerHTML = `<div class="warning" role="alert">${esc(err.message)} ${current ? `<a class="g3link" download="incomplete-flight.json" href="/api/live/result/${current}">Export available observations</a>` : ""} <button class="plain" id="try">Reload</button></div>`;
  q("#try").onclick = () => location.reload();
}
function picker() {
  return onVideo()
    ? `<label class="picker">${svg("pin")}<select id="source" aria-label="Recorded flight">${catalog.flights.map((f) => option(f.code, f.location.replace(", USA", ""), selected)).join("")}</select>${svg("down")}</label>`
    : `<label class="picker">${svg("map")}<select id="site" aria-label="Aerial scene">${catalog.scenes
        .filter((m) => m.available)
        .map((s) => option(s.id, surveyName(s), site))
        .join("")}</select>${svg("down")}</label>`;
}
function common() {
  return `<div class="head"><div><h1>${screens[view]}</h1>
 <p>${onVideo() ? "Recorded drone footage with AI running on each sampled frame." : isGeo() ? "Position determines the camera view. Every route uses fresh AI observations." : "Three independent searches on the same historical aerial image."}</p></div>
 <div class="actions">${picker()}${onVideo() && catalog.uploads ? `<button class="btn" id="upload">Import video</button><input type="file" id="file" accept=".mp4,.mov,.webm,.m4v,.mkv" hidden>` : ""}<button id="settings" class="btn" title="Flight settings" aria-label="Flight settings">${svg("settings")}<span>Settings</span></button></div></div>
 <div id="error" hidden></div>
 <div class="rail3"><label class="engine3">${svg("cpu")}<select id="engine" aria-label="Recognition system">${catalog.models.map((m) => modelOption(m, modelID)).join("")}</select></label>
 <span>${esc(system().input_size)} · ${num(system().size_bytes / 1e6)} MB</span><button id="modelInfo" class="plain">Model details ${svg("arrow")}</button><label class="toggle"><input id="blind" type="checkbox" ${blind ? "checked" : ""}> Hide reference</label></div>`;
}
function mission() {
  if (onVideo() && !src()) selected = catalog.flights[0]?.code;
  if (!onVideo() && !catalog.scenes.some((s) => s.available)) {
    root.innerHTML =
      '<h1>Real aerial search</h1><p>The verified maps have not been installed on this host. See the map installation guide in the repository.</p><a href="#live">Open recorded patrol</a>';
    return;
  }
  if (!onVideo() && !scene()?.available) site = catalog.scenes.find((s) => s.available).id;
  if (view === "strategies") {
    compareView();
    return;
  }
  const flight = src(),
    map = scene(),
    isVideo = onVideo();
  root.innerHTML =
    common() +
    `<div class="layout">
 <div class="stack"><section class="card player">
 <div class="screen" id="screen" style="aspect-ratio:${isVideo ? flight.width + "/" + flight.height : "16/9"}">
 ${isVideo ? (flight.browser_playable === false ? `<img id="mapCamera" src="/api/live/poster/${selected}" alt="First camera frame">` : `<video muted playsinline preload="metadata" poster="/api/live/poster/${selected}" src="/api/live/stream/${selected}"></video>`) : '<img id="mapCamera" alt="Camera view from simulated position">'}
 <img id="sampleCamera" hidden alt="Current analyzed frame">
 <canvas id="spatial" hidden aria-label="Spatial model evidence"></canvas><svg id="boxes" preserveAspectRatio="none" aria-label="Actual detector boxes"></svg>
 <div class="hud"><span><i></i>${isVideo ? "RECORDED FLIGHT" : "ORTHOPHOTO"}</span><b>${isVideo ? flight.code + " &nbsp; / &nbsp; " + flight.width + " × " + flight.height : "NORTH UP &nbsp; / &nbsp; " + map.date}</b><button id="expand" title="Full screen" aria-label="Full screen">${svg("expand")}</button></div>
 <div id="target" hidden></div><div id="phone" hidden role="status"></div>
 <div class="caption"><span class="cross">+</span><span id="place">${esc(isVideo ? flight.location : surveyName(map))}</span><small id="stamp">${isVideo ? flight.date : map.crs}</small></div>
 </div>
 <div class="transport">
 <button class="primary" id="start">${svg("play")}${isVideo ? "Start patrol" : "Start search"}</button>
 <button class="icon" id="restart" title="Reset" aria-label="Reset">${svg("reset")}</button>
 <span id="clock">0:00</span><progress id="bar" max="${isVideo ? flight.duration_s : calibration().budget_s}" value="0" aria-label="Elapsed flight time"></progress>
 <span id="duration">${sec(isVideo ? flight.duration_s : calibration().budget_s)}</span>
 <select id="speed" aria-label="Playback speed">${isVideo ? '<option value="0.5">0.5×</option><option selected value="1">1×</option><option value="2">2×</option><option value="4">4×</option>' : '<option value="1">1×</option><option selected value="8">8×</option><option value="24">24×</option>'}</select></div>
 <div class="details"><span>${svg("path")}${isVideo ? "Original pilot path" : `<select id="strategy" aria-label="Search strategy">${opt(names, strategy)}</select>`}</span><span>${svg("sample")}${controls.hz} Hz</span><span>${svg("scan")}${modelID === "aider" ? esc(catalog.methods[controls.method]) : "Frozen policy"}</span>
 <label class="toggle"><input type="checkbox" id="cropToggle"> Input area</label></div>
 <div class="over3"><label>Overlay <select id="overlay"><option value="off">Off</option>${system().spatial ? '<option value="flooded_areas">Flood evidence</option><option value="water">Water extent</option><option value="fire">Smoke evidence</option><option value="flame">Flame evidence</option><option value="collapsed_building">Damage evidence</option>' : ""}${system().vehicles ? '<option value="vehicles" selected>Tracked vehicles</option>' : ""}${controls.detector ? '<option value="person" selected>Tracked people</option>' : ""}</select></label>
 <span id="layerHint">${system().vehicles ? "Vehicle boxes on sampled frames" : system().spatial ? "Select a layer to inspect the analyzed frame." : "Only trained spatial outputs can be shown."}</span></div></section>
 ${
   isVideo
     ? ""
     : `<section class="card inset"><div class="row"><h2>Search map</h2><select id="layer" aria-label="Map layer"><option value="heatmap">Risk</option><option value="coverage_grid">Observed</option><option value="ai_grid">AI input</option><option value="none">Image only</option></select></div>
 <div class="map-layout"><div class="map" id="searchMap"></div><div class="geo" id="geo"></div></div>
 <p class="hint">North up · flat reconstruction · no synthetic incidents. Orange is higher relative risk. White outlines the camera and teal shows AI input. Select the map to enlarge.</p></section>`
 }
 <div id="ending"></div></div>
 <aside class="card inference">
 <div class="row"><h2>${svg("cpu")}AI analysis</h2><span id="phase" class="status">Ready</span></div>
 <div class="model"><span>${esc(system().name)}</span><span>CPU</span></div>
 <div id="scores">${Object.entries(labels)
   .filter(([k]) => k !== "normal" || modelID === "aider")
   .map(
     ([k, n]) =>
       `<div data-label="${k}"><div class="row"><span>${modelID === "aider" ? n : taskName(k)}</span><output>—</output></div><div class="track"><i></i></div><small class="gate3">${k === "normal" ? "" : "Alert ≥ " + pct(modelID === "aider" ? controls.threshold : system().thresholds[k])}</small></div>`,
   )
   .join("")}</div>
 <div class="proof"><div id="chip">${svg("scan")}</div><div><h3 id="winner">Awaiting first frame</h3><p id="decision">Start to run the classifier.</p><button class="plain" id="verify">Inspect inference ${svg("arrow")}</button></div></div>
 <div class="row rate3"><small>Model pipeline</small><b id="fps">— FPS</b></div>
 <div class="metrics"><div><small>Samples</small><b id="count">0</b></div><div><small>Inference</small><b id="latency">—</b></div><div><small>Alerts</small><b id="total">0</b></div></div>
 </aside></div>
 <div class="lower"><section class="card inset"><div class="row"><h2>${svg("pulse")}Prediction history</h2><div class="actions"><button class="plain" id="export" disabled>${svg("download")} JSON</button><a class="plain" hidden id="csv" download="observations.csv">CSV</a></div></div>
 <div id="trend"></div><div class="scroll" id="history"><p class="empty">Prediction scores will appear here during the flight.</p></div></section>
 <section class="card inset"><div class="row"><h2>${svg("bell")}Alert history</h2><span class="tag">Simulated</span></div><div id="alerts" class="scroll"><p class="empty">No alerts delivered.</p></div></section></div>
 <div id="credit">${isVideo ? sourceNote(flight) : esc(map.credit.split(",")[0]) + " · " + esc(map.rights)}</div>`;
  bind();
  video = q("video");
  if (video) {
    video.muted = true;
    video.onended = () => {
      if (running) schedule(version, 0);
    };
  }
  if (!isVideo) {
    const update = () => paintMap(last?.geo || descriptor?.initial);
    q("#layer").onchange = update;
    q("#strategy").onchange = (e) => {
      strategy = e.target.value;
      route();
    };
    q("#mapCamera").src = "/api/live/preview/" + site + "?" + new URLSearchParams(calibration());
    q("#mapCamera").onerror = () =>
      failure(
        new Error(
          "The selected camera footprint does not fit this site. Reduce the altitude or tilt in Settings.",
        ),
      );
    paintMap();
  }
  q("#restart").onclick = () => route();
  q("#expand").onclick = () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else q("#screen").requestFullscreen?.();
  };
  q("#verify").onclick = verify;
  q("#export").onclick = () =>
    download("aider-flight.json", {
      model: system(),
      summary: descriptor?.summary || null,
      settings: descriptor?.settings,
      calibration: settings(),
      samples: records,
      review: descriptor?.review || null,
      source: descriptor?.source || null,
    });
  q("#overlay").onchange = () => {
    if (last) screenSample(last);
  };
  q("#start").onclick = toggle;
  q("#speed").onchange = () => {
    if (video) video.playbackRate = Number(q("#speed").value);
  };
  q("#cropToggle").onchange = drawBox;
  q("#cropToggle").checked = false;
}
function bind() {
  q("#engine").onchange = (e) => {
    modelID = e.target.value;
    controls = { method: "center", hz: 1, threshold: 0.75, confirmations: 2, detector: null };
    route();
  };
  q("#modelInfo").onclick = () => modal("Recognition system", modelCard(system()));
  q("#blind").onchange = (e) => {
    blind = e.target.checked;
  };
  if (q("#upload")) {
    q("#upload").onclick = () => {
      if (running) pause();
      q("#file").click();
    };
    q("#file").onchange = async (e) => {
      const file = e.target.files[0],
        v = version;
      if (!file) return;
      const btn = q("#upload");
      btn.disabled = true;
      btn.textContent = "Verifying…";
      try {
        if (file.size > 128 * 1024 ** 2)
          throw Error("Use the manifest importer for local files over 128 MiB.");
        const r = await fetch("/api/live/upload?filename=" + encodeURIComponent(file.name), {
          method: "POST",
          body: file,
          headers: { "Content-Type": "application/octet-stream" },
        });
        const value = await r.json().catch(() => null);
        if (!r.ok) throw Error(value?.detail || "Could not import this recording.");
        if (v !== version) return;
        selected = value.code;
        catalog = null;
        controls.hz = 1;
        await route();
      } catch (error) {
        if (v === version) failure(error);
      }
    };
  }
  q("#settings").onclick = configure;
  if (q("#source"))
    q("#source").onchange = (e) => {
      selected = e.target.value;
      if (src()?.imported) controls.hz = 1;
      route();
    };
  if (q("#site"))
    q("#site").onchange = (e) => {
      site = e.target.value;
      route();
    };
}
function configure() {
  if (running) pause();
  if (modelID !== "aider") {
    modal(
      "Flight settings",
      `<p>Study thresholds are locked. Change the recognition system above the camera to start a separate trial. ${onVideo() ? "The original camera path is sampled at 1 Hz." : "This route uses the saved prototype settings."}</p>${onVideo() ? "" : '<a href="#physical">Edit camera and sensors ↗</a>'}${modelCard(system())}`,
    );
    return;
  }
  const d = modal(
    "Flight settings",
    `<form id="options" class="fields">
 <label>Scene input<select name="method">${opt(catalog.methods, controls.method)}</select></label>
 <label>Sampling rate<select name="hz">${opt(onVideo() && src()?.imported ? { 1: "1 Hz · study cadence" } : { ".5": "0.5 Hz", 1: "1 Hz", 2: "2 Hz", 4: "4 Hz" }, controls.hz === 0.5 ? ".5" : controls.hz)}</select></label>
 <label>Minimum confidence<input name="threshold" required min="50" max="100" type="number" value="${Math.round(controls.threshold * 100)}"></label>
 <label>Consecutive samples<input name="confirmations" required min="1" max="5" type="number" value="${controls.confirmations}"></label>
 <label class="wide">Optional person detector<select name="detector"><option value="">Scene classifier only</option>${catalog.detectors.map((d) => option(d.id, d.name, controls.detector)).join("")}</select></label>
 <p class="wide">Confidence is a percentage. The original rule uses 75% twice. Additional views and person detection can slow playback. Person boxes appear on the analyzed stills at the selected rate. They never trigger distress alerts.</p>
 ${onVideo() ? "" : '<a class="wide" href="#physical">Edit camera, sensors and flight budget →</a>'}
 <button class="primary wide">Apply and reset flight</button></form>`,
  );
  d.querySelector("form").onsubmit = (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.target));
    controls = {
      ...data,
      hz: +data.hz,
      threshold: +data.threshold / 100,
      confirmations: +data.confirmations,
      detector: data.detector || null,
    };
    q("#panel").close();
    route();
  };
}
function config(s = strategy) {
  return {
    ...controls,
    model_id: modelID,
    reveal: !blind,
    mode: onVideo() ? "video" : "map",
    source: onVideo() ? selected : site,
    strategy: s,
    seed: 42,
    calibration: calibration(),
  };
}
async function start(s, v) {
  const d = await api("start", config(s));
  if (version !== v) {
    stop(d.session);
    return;
  }
  sessions.add(d.session);
  return d;
}
function pause() {
  running = false;
  clearTimeout(timer);
  video?.pause();
  q("#start").innerHTML = svg("play") + "Resume";
  q("#phase").textContent = "Paused";
}
function schedule(v, ms = 30) {
  clearTimeout(timer);
  if (running && version === v) timer = setTimeout(() => tick(v), ms);
}
function showTime(t) {
  elapsed = t;
  q("#clock").textContent = sec(t);
  q("#bar").value = t;
}
let inFlight = false,
  codecOK = true,
  nextTime = 0,
  pending = [],
  delivered = [],
  history = [],
  wall = 0;
function playbackSpeed() {
  return +q("#speed").value;
}
async function toggle() {
  if (running) {
    pause();
    return;
  }
  if (descriptor?.done) {
    await route();
    q("#start")?.click();
    return;
  }
  const v = version;
  running = true;
  q("#phase").textContent = "Starting";
  q("#start").innerHTML = svg("pause") + "Pause";
  try {
    if (!descriptor) {
      q("#start").disabled = true;
      const ready = await start(strategy, v);
      if (version !== v || !ready) return;
      descriptor = ready;
      current = descriptor.session;
      q("#start").disabled = false;
      inFlight = false;
      pending = [];
      delivered = [];
      history = [];
      nextTime = 0;
      codecOK = Boolean(video);
      q("#blind").disabled = true;
      const csv = q("#csv");
      csv.hidden = false;
      csv.href = "/api/live/result/" + current + "?fmt=csv&reveal=" + Number(!blind);
    }
    q("#phase").textContent = last ? "Running" : "Loading model";
    q("#phase").className = "status active";
    if (video && codecOK) {
      video.playbackRate = playbackSpeed();
      try {
        await video.play();
      } catch {
        codecOK = false;
      }
    }
    wall = performance.now();
    schedule(v, 0);
  } catch (e) {
    if (version === v) failure(e);
  }
}
function screenSample(r) {
  const overlay = q("#overlay").value,
    frozen = !onVideo() || !codecOK || overlay !== "off";
  const sample = q("#sampleCamera");
  sample.hidden = !frozen;
  if (frozen) sample.src = r.camera;
  if (video) video.hidden = frozen;
  else q("#mapCamera").hidden = true;
  q("#stamp").textContent = frozen
    ? "Sample · " + r.measurement.time_s.toFixed(2) + " s"
    : src().date;
  q("#layerHint").textContent =
    overlay === "vehicles"
      ? r.measurement.vehicles.length + " vehicle tracks · no crash label"
      : overlay === "person"
        ? "Person candidates only"
        : overlay !== "off"
          ? "Stronger color means more support on the analyzed frame."
          : system().spatial
            ? "Select evidence to inspect the exact sample."
            : "Original camera view";
  drawSpatial(r);
}
async function tick(v) {
  if (version !== v || !running || inFlight) return;
  const now = performance.now();
  let time =
    video && codecOK
      ? video.currentTime
      : Math.min(descriptor.limit_s, elapsed + ((now - wall) * playbackSpeed()) / 1000);
  wall = now;
  if (video?.ended) time = descriptor.limit_s;
  showTime(time);
  dispatch(time);
  if (time + 0.001 < nextTime && time < descriptor.limit_s - 0.001) {
    schedule(v);
    return;
  }
  inFlight = true;
  try {
    if (video && codecOK && !video.ended && video.currentTime > nextTime + 0.15) video.pause();
    const r = await api("next/" + current + "/" + records.length, {});
    if (version !== v) return;
    if (r.done) {
      if (video && codecOK && !video.ended && time < descriptor.limit_s - 0.06) {
        if (running && video.paused) await video.play();
        nextTime = descriptor.limit_s;
      } else {
        dispatch(descriptor.limit_s);
        finish(r);
        return;
      }
    } else {
      last = r;
      if (running) q("#phase").textContent = "Running";
      const m = r.measurement;
      history.push(m.scores);
      records.push({ ...m, geo: r.geo ? compact(r.geo) : null });
      screenSample(r);
      renderReading(r);
      pending.push(...m.alerts.filter((a) => a.delivered_s !== null));
      nextTime = r.geo
        ? (r.geo.next_observation?.elapsed_s ?? m.time_s + descriptor.delay_s)
        : (Math.floor(m.time_s * controls.hz + 0.00001) + 1) / controls.hz;
      if (!codecOK || !video) wall = performance.now();
      if (video && codecOK && running && !video.ended) {
        if (video.currentTime >= nextTime + 0.05) video.pause();
        else if (video.paused) await video.play();
      }
    }
    inFlight = false;
    if (running) schedule(v);
  } catch (e) {
    if (v === version) {
      inFlight = false;
      failure(e);
    }
  }
}
function compact(g) {
  const { heatmap, coverage_grid, ai_grid, ...rest } = g;
  return rest;
}
function finish(result) {
  running = false;
  descriptor.done = true;
  descriptor.review = result.review;
  descriptor.source = result.source;
  descriptor.summary = result.summary;
  video?.pause();
  if (onVideo()) showTime(descriptor.limit_s);
  q("#phase").textContent = "Complete";
  q("#start").innerHTML = svg("reset") + "Replay";
  const end = q("#ending");
  const show = () => {
    end.innerHTML = `<section class="card inset"><h2>Flight report</h2>${descriptor.summary ? report(descriptor.summary) : '<p>Blind flight complete. Recorded measurements are available. Reference intervals remain hidden.</p><button class="primary" id="reveal">Reveal evaluation</button>'}
 ${descriptor.source ? `<p>${sourceNote(descriptor.source, true)}</p>` : ""}</section>`;
    if (q("#reveal"))
      q("#reveal").onclick = async () => {
        try {
          const v = version;
          const d = await api("result/" + current + "?reveal=1");
          if (v !== version) return;
          descriptor.summary = d.models[modelID].summary;
          descriptor.source = d.record.group === "map" ? null : d.record;
          q("#csv").href = "/api/live/result/" + current + "?fmt=csv&reveal=1";
          show();
        } catch (e) {
          failure(e);
        }
      };
  };
  show();
}
function drawBox() {
  const im = q("#target"),
    m = last?.measurement;
  im.hidden = !q("#cropToggle").checked;
  const w = m?.size[0] || src()?.width || 960,
    h = m?.size[1] || src()?.height || 540;
  const [x, y, r, b] = m?.raw[m.selected].box || [
    Math.max(0, (1 - h / w) / 2),
    0,
    Math.min(1, (1 + h / w) / 2),
    1,
  ];
  Object.assign(im.style, {
    left: x * 100 + "%",
    top: y * 100 + "%",
    width: (r - x) * 100 + "%",
    height: (b - y) * 100 + "%",
  });
}
function paintMap(g) {
  const info = q("#geo");
  displayMap(q("#searchMap"), site, g, q("#layer").value);
  info.innerHTML = g
    ? `<strong>${esc(g.decision)}</strong><p>${esc(g.reason)}</p>
 <dl>${Object.entries({
   "Ground seen": pct(g.coverage),
   "AI input": pct(g.ai_coverage),
   Unobserved: pct(g.unobserved),
   Distance: num(g.distance_m) + " m",
   "Information gain": num(g.information_gain_bits) + " bits",
   Revisits: g.revisits,
   "Repeated edges": g.repeated_edges,
 })
   .map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`)
   .join("")}</dl>
 <p>${g.latitude.toFixed(5)}°, ${g.longitude.toFixed(5)}°<br>${g.sensor_in_range ? "Range sensor in range" : "Outside range sensor limit"}</p>`
    : `<strong>${esc(surveyName(scene()))}</strong><p>${scene().date} · ${scene().crs}<br>${num(scene().width_m)} m wide · ${num(scene().gsd_m, 2)} m/px</p><p>Reconstructed, north-facing view from a flat aerial photograph. The heat map updates after each observation.</p><a href="#physical">Calibrate camera →</a>`;
}
function renderReading(r) {
  const m = r.measurement;
  for (const [k, value] of Object.entries(m.scores)) {
    const el = q('[data-label="' + k + '"]');
    if (!el) continue;
    el.classList.toggle("leading", m.positive.includes(k) || m.winner === k);
    el.querySelector("output").textContent = pct(value);
    el.querySelector("i").style.width = value * 100 + "%";
    const state = m.status[k];
    if (state) {
      const caption =
        state.confirmed || m.alerts.some((a) => a.label === k)
          ? "Confirmed"
          : state.suppressed
            ? "Suppressed"
            : state.review
              ? "Review"
              : state.moving_average != null
                ? `EWMA ${pct(state.moving_average)}`
                : `${Math.min(state.count, state.needed || controls.confirmations)} / ${state.needed || controls.confirmations} votes`;
      el.querySelector(".gate3").textContent =
        `≥ ${pct(state.threshold ?? (modelID === "aider" ? controls.threshold : system().thresholds[k]))} · ${caption}${state.cooldown_s > 0 ? " · " + num(state.cooldown_s, 0) + "s" : ""}`;
    } else if (k !== "normal") {
      const threshold = modelID === "aider" ? controls.threshold : system().thresholds[k];
      el.querySelector(".gate3").textContent = `≥ ${pct(threshold)} · No vote`;
    }
  }
  q("#count").textContent = records.length;
  q("#latency").textContent = num(m.inference_ms) + " ms";
  q("#fps").textContent = num(1000 / m.processing_ms) + " FPS · " + num(m.processing_ms) + " ms";
  q("#chip").innerHTML = `<img src="${r.inputs[m.selected]}" alt="Actual model input">`;
  q("#winner").textContent = label(m);
  const boxes = m.detector?.boxes || m.vehicles || [];
  q("#decision").textContent =
    (m.alerts.length
      ? "Confirmed · " + m.alerts.map((a) => taskName(a.label)).join(", ")
      : m.review_flags.length
        ? "Review only · " + m.review_flags.map(taskName).join(", ")
        : "No new confirmation") + (m.detector ? ` · ${boxes.length} person boxes` : "");
  const [w, h] = m.size;
  q("#boxes").setAttribute("viewBox", `0 0 ${w} ${h}`);
  q("#boxes").innerHTML = boxes
    .map(
      ({ xyxy: [a, b, x, y], confidence, track }) =>
        `<rect x="${a}" y="${b}" width="${x - a}" height="${y - b}" fill="none" stroke="#74ffce" stroke-width="3"/><text x="${a}" y="${Math.max(19, b - 5)}" font-size="${Math.max(15, w / 65)}" fill="white" stroke="#133840" stroke-width="4" paint-order="stroke">#${track} ${pct(confidence)}</text>`,
    )
    .join("");
  drawBox();
  if (r.geo) paintMap(r.geo);
  q("#history").innerHTML =
    `<table><thead><tr><th>Time</th><th>Top scene</th><th>Confidence</th><th>Inference</th></tr></thead><tbody>${records
      .slice(-10)
      .reverse()
      .map(
        (a) =>
          `<tr><td>${sec(a.time_s)}</td><td>${active(a)}</td><td>${top(a)}</td><td>${num(a.inference_ms)} ms</td></tr>`,
      )
      .join("")}</tbody></table>`;
  q("#trend").innerHTML = trend(history);
  q("#export").disabled = false;
}
function dispatch(t) {
  for (const a of pending.filter((a) => a.delivered_s <= t + 0.00001)) {
    delivered.unshift(a);
    q("#phone").innerHTML =
      `${svg("bell")}<span>Simulated notification<br><b>${modelID === "aider" ? labels[a.label] : taskName(a.label)} · ${pct(a.confidence)}</b></span>`;
    q("#phone").hidden = false;
  }
  pending = pending.filter((a) => a.delivered_s > t + 0.00001);
  if (!delivered.length) return;
  if (t - delivered[0].delivered_s > 4) q("#phone").hidden = true;
  q("#total").textContent = delivered.length;
  if (q("#alerts").children.length !== delivered.length || q("#alerts .empty"))
    q("#alerts").innerHTML = delivered
      .map(
        (a) =>
          `<div class="alert">${svg("bell")}<strong>${modelID === "aider" ? labels[a.label] : taskName(a.label)}</strong><span>${pct(a.confidence)} · ${a.delivered_s.toFixed(2)} s</span></div>`,
      )
      .join("");
}
function verify() {
  if (running) pause();
  const m = last?.measurement;
  const d = modal(
    "Inference inspector",
    `<h3>${esc(system().name)}</h3><p>${esc(system().input_size)} · CPU · ${esc(m?.preprocessing || "RGB")}</p>
 <small>${system().recipe ? "DECISION LOCK" : "MODEL"} SHA-256</small><code>${system().sha256}</code>
  ${
    m
      ? `<p>Source PTS ${m.time_s.toFixed(3)} s · frame ${m.frame} · ${esc(m.utc)}</p>
 <div class="images"><img src="${last.camera}" alt="Sampled source frame"><img id="tensor" src="${last.inputs[m.selected]}" alt="Exact pixels provided to the model"></div>
 <div class="actions"><select id="inputView" aria-label="Inspected model input">${m.raw.map((r, i) => option(String(i), (r.name || "View " + (i + 1)) + (i === m.selected ? " · selected" : ""), String(m.selected))).join("")}</select>
 ${current ? `<a class="plain" download="frame-${m.frame}.png" href="/api/live/frame/${current}/${m.index}">Lossless source ↓</a>` : ""}</div><pre id="raw"></pre>
 <p>Scene inference ${num(m.inference_ms)} ms · complete processing ${num(m.processing_ms)} ms. Sampled RGB SHA-256</p><code>${m.source_sha256}</code>
 <h3>Temporal decision</h3><pre>${esc(JSON.stringify({ streaks: m.status, alerts: m.alerts }, null, 2))}</pre>
 ${m.detector ? `<h3>${esc(m.detector.name)}</h3><p>Person boxes do not establish distress. Track numbers use overlap between observations.</p><img class="fit" src="${last.detector_input}" alt="Detector tensor preview"><pre>${esc(JSON.stringify(m.detector, null, 2))}</pre>` : ""}`
      : "<p>Start the flight to inspect an actual input, execution time and raw probabilities.</p>"
  }`,
  );
  if (m) {
    const show = () => {
      const i = +q("#inputView").value;
      q("#tensor").src = last.inputs[i];
      q("#raw").textContent = JSON.stringify(
        {
          component: m.raw[i],
          probabilities: m.scores,
          positives: m.positive,
          support: m.support,
          vehicles: m.vehicles,
          review: m.review_flags,
        },
        null,
        2,
      );
    };
    d.querySelector("#inputView").onchange = show;
    show();
  }
}
function compareView() {
  root.innerHTML =
    common() +
    `<section class="card inset"><div class="row"><strong>${esc(surveyName(scene()))}</strong><button class="primary" id="go">${svg("play")}Run comparison</button></div>
 <p>Same start, seed 42, ${calibration().budget_s} s budget and ${esc(system().name)}. Each route runs its own camera and model calls. Searches take turns on the CPU.</p></section>
 <div class="three">${Object.entries(names)
   .map(
     ([s, label]) =>
       `<section class="card inset" id="compare-${s}"><h2>${label}</h2><div class="map"></div><img class="fit" hidden alt="Last actual camera observation"><div class="reading">Ready</div><div class="assessment"></div></section>`,
   )
   .join("")}</div>
 <p class="hint">Map outlines are projected from simulated camera poses. Coverage is the fraction of the entire scene observed. Repeated seeds on one scene are not independent emergencies.</p>
 <div class="line3"><button id="revealStrategies" class="primary" hidden>Reveal evaluation</button><button class="btn" id="export" disabled>Export matched searches</button></div>`;
  bind();
  const namesList = Object.keys(names);
  for (const s of namesList) displayMap(q("#compare-" + s + " .map"), site);
  q("#go").onclick = async () => {
    const v = version,
      results = {},
      keys = {},
      hide = blind,
      model = modelID;
    sessions.forEach(stop);
    const revealButton = q("#revealStrategies");
    revealButton.hidden = true;
    for (const s of namesList) {
      const card = q("#compare-" + s);
      card.querySelector(".reading").textContent = "Awaiting first observation";
      card.querySelector("img.fit").hidden = true;
      card.querySelector(".assessment").replaceChildren();
      displayMap(card.querySelector(".map"), site);
    }
    function assessment(s) {
      const summary = results[s].summary;
      q("#compare-" + s + " .assessment").innerHTML =
        `<a class="g3link" href="/api/live/result/${keys[s]}?fmt=csv&reveal=${+!!summary}" download>CSV ↓</a>${report(summary)}`;
    }
    q("#go").disabled = true;
    q("#go").textContent = "Computing…";
    q("#engine").disabled = q("#blind").disabled = true;
    q("#settings").disabled = true;
    q("#export").disabled = true;
    try {
      for (const s of namesList) {
        const d = await start(s, v);
        if (v !== version) return;
        results[s] = { session: d, rows: [] };
      }
      let again = true;
      while (again && v === version) {
        again = false;
        for (const s of namesList) {
          const item = results[s];
          if (item.done) continue;
          const r = await api("next/" + item.session.session + "/" + item.rows.length, {});
          if (v !== version) return;
          if (r.done) {
            item.done = true;
            item.summary = r.summary;
            keys[s] = item.session.session;
            delete item.session.session;
            assessment(s);
            continue;
          }
          again = true;
          const el = q("#compare-" + s),
            g = r.geo;
          displayMap(el.querySelector(".map"), site, g, "heatmap");
          const img = el.querySelector("img.fit");
          img.hidden = false;
          img.src = r.camera;
          item.rows.push({ ...r.measurement, geo: compact(g) });
          el.querySelector(".reading").innerHTML =
            `<b>${num(g.elapsed_s)} s · ${num(g.distance_m)} m</b><p>${pct(g.coverage)} seen · ${pct(g.ai_coverage)} classified</p><p>${label(r.measurement)}</p><p>${g.revisits} revisits · ${g.repeated_edges} repeated edges</p><small>${esc(g.reason)}</small>`;
        }
      }
      if (v !== version) return;
      revealButton.hidden = !hide;
      revealButton.onclick = async () => {
        revealButton.disabled = q("#go").disabled = q("#export").disabled = true;
        try {
          const data = await Promise.all(
            namesList.map((s) => api("result/" + keys[s] + "?reveal=1")),
          );
          if (v !== version) return;
          namesList.forEach((s, i) => {
            results[s].summary = data[i].models[model].summary;
            assessment(s);
          });
          revealButton.hidden = true;
        } catch (e) {
          if (v === version) failure(e);
        } finally {
          if (v === version)
            revealButton.disabled = q("#go").disabled = q("#export").disabled = false;
        }
      };
      q("#go").textContent = "Run again";
      q("#engine").disabled = q("#blind").disabled = false;
      q("#go").disabled = q("#settings").disabled = q("#export").disabled = false;
      q("#export").onclick = () => download("aider-routes.json", results);
    } catch (e) {
      if (v === version) failure(e);
    }
  };
}
async function route() {
  cancel();
  const v = version;
  q("#panel").close();
  q("#nav").classList.remove("open");
  q("#menu").setAttribute("aria-expanded", "false");
  const hash = location.hash.slice(1);
  view = hash || "live";
  if (!Object.hasOwn(screens, view)) {
    location.replace("/archive#" + hash);
    return;
  }
  document
    .querySelectorAll("#nav a")
    .forEach((a) => a.setAttribute("aria-current", a.hash === "#" + view ? "page" : "false"));
  document.title = screens[view] + " · AIDER Flight Lab";
  window.scrollTo(0, 0);
  try {
    catalog ??= await api("catalog");
    if (v !== version) return;
    q("#health").textContent = "CPU online";
    modelID ??= catalog.default_model;
    if (["live", "search", "strategies"].includes(view)) mission();
    else if (view === "models")
      await comparisons(root, catalog, selected, site, () => v === version);
    else {
      await page(view, root, catalog, () => v === version);
      if (v === version && view === "research" && catalog.models.some((m) => m.recipe))
        q(".head").insertAdjacentHTML("afterend", historical(catalog.models));
    }
  } catch (e) {
    if (v === version) failure(e);
  }
}
route();
