import { q, labels, pct, num, escapeText as h, download, svg } from "./widgets.js";
import { calibration } from "./study-pages.js";
import { taskName, label, report, matchedSummary } from "./instruments.js";

async function jobs(path = "", data) {
  const response = await fetch(
    "/api/experiments" + path,
    data
      ? {
          method: "POST",
          body: JSON.stringify(data),
          headers: { "Content-Type": "application/json" },
        }
      : {},
  );
  const decoded = await response.json().catch(() => null);
  if (!response.ok)
    throw Error(
      typeof decoded?.detail === "string"
        ? decoded.detail
        : "Could not open the experiment. Verify the selected inputs.",
    );
  return decoded;
}
export async function comparisons(root, cat, selected, site, valid) {
  if (!cat.uploads) {
    root.innerHTML =
      "<h1>Compare Models</h1><p>Private experiments require the local research installation.</p>";
    return;
  }
  const names = Object.fromEntries(cat.models.map((m) => [m.id, m.name]));
  let timer,
    playing = false,
    revision = 0,
    job,
    view = 0;
  const opts = (items, key, id, title) =>
    items
      .map(
        (x) =>
          `<option value="${h(x[id])}" ${x[id] === key ? "selected" : ""}>${h(title(x))}</option>`,
      )
      .join("");
  root.innerHTML = `<div class="head"><div><h1>Compare Models</h1>
 <p>One camera path, independent model states. A fresh CPU run creates a synchronized replay.</p></div></div>
 <div class="match3">
 <section class="card inset"><h2>Controlled experiment</h2>
 <div class="line3"><select id="kind" aria-label="Comparison path"><option value="video">Recorded pilot path</option><option value="map">Fixed grid + A*</option></select>
 <select id="selection" aria-label="Recording or scene"></select></div>
 <p id="pathNote" class="hint"></p><div class="choice3">${cat.models
   .filter((m) => m.available)
   .map(
     (m) =>
       `<label><input type="checkbox" value="${m.id}" ${["g3", "g2", "aider"].includes(m.id) ? "checked" : ""}>${h(m.name)}</label>`,
   )
   .join("")}</div>
 <div class="actions"><button class="primary" id="runModels">${svg("play")} Run comparison</button><a class="g3link" href="#strategies">Compare routes ↗</a></div>
 </section>
 <section class="card inset job3">
 <h2>Local experiments</h2>
 <p id="state3" aria-live="polite">Ready to run</p>
 <progress value="0" max="1" id="progress3" aria-label="Comparison progress"></progress>
 <div class="line3"><button class="btn" id="pauseJob" hidden>Pause</button><button class="btn" id="resumeJob" hidden>Resume</button></div>
 <select id="recent3" aria-label="Saved experiments"><option>Previous runs</option></select>
 <p class="hint">The browser can leave this page during processing. A resumed run rebuilds temporal state from the beginning and preserves its earlier attempt.</p>
 <p id="issue3" role="alert" class="error"></p><div id="contest"></div></section></div>
 <div id="models3"></div>`;
  function fail(e) {
    if (valid()) {
      q("#issue3").textContent = e.message;
      q("#runModels").disabled = false;
    }
  }
  function choose() {
    const map = q("#kind").value === "map";
    q("#selection").innerHTML = map
      ? opts(
          cat.scenes.filter((x) => x.available),
          site,
          "id",
          (x) => x.title.split(",")[0] + " · " + x.date,
        )
      : opts(cat.flights, selected, "code", (x) => x.code + " · " + x.location);
    q("#pathNote").textContent = map
      ? "Every system follows the same grid path and camera settings with a " +
        calibration().budget_s +
        " s budget."
      : "Every system sees the same frames at 1 Hz on the original video clock.";
  }
  choose();
  q("#kind").onchange = choose;
  function stop() {
    playing = false;
    clearTimeout(timer);
    view++;
  }
  async function recent() {
    const list = await jobs();
    if (!valid()) return [];
    q("#recent3").innerHTML =
      '<option value="">Select saved experiment</option>' +
      list
        .map(
          (j) =>
            `<option value="${j.id}" ${j.id === job?.id ? "selected" : ""}>${h(j.source)} · ${h(j.models.join(" / "))} · ${h(j.state)} · ${h(j.started_utc?.slice(0, 16))}</option>`,
        )
        .join("");
    return list;
  }
  function links(j, data) {
    q("#exports3").innerHTML =
      `<button class="plain" id="modelJSON">JSON ↓</button><a class="g3link" id="modelCSV" download href="/api/experiments/${j.id}/result?fmt=csv&reveal=${+data.revealed}&attempt=${j.attempt}">CSV ↓</a>`;
    q("#modelJSON").onclick = () => download("matched-models.json", data);
  }
  async function results(j, expose = false) {
    stop();
    const v = ++revision;
    const data = await jobs(
      "/" + j.id + "/result?reveal=" + Number(expose) + "&attempt=" + j.attempt,
    );
    if (!valid() || v !== revision) return;
    const pairs = Object.entries(data.models);
    const rows = pairs[0][1].rows;
    q("#contest").innerHTML =
      `<div class="line3" id="exports3"></div>${j.state === "complete" && !expose ? '<button id="revealModels" class="primary">Reveal evaluation</button>' : ""}${j.attempt > 1 ? `<p>Prior attempt <a href="/api/experiments/${j.id}/result?fmt=csv&attempt=${j.attempt - 1}" download>Download CSV</a></p>` : ""}`;
    links(j, data);
    if (q("#revealModels")) q("#revealModels").onclick = () => results(j, true).catch(fail);
    if (!rows.length) return;
    q("#models3").innerHTML =
      `<section class="card inset"><div class="row"><h2>Synchronized replay</h2><span class="tag">Saved predictions</span></div>
 <p>Each row uses the same camera pixels. Model-specific preprocessing can change the input. No fresh inference runs during replay.</p>
 <div class="match3"><div><img id="jointFrame" class="preview3" alt="Matched source image"></div><div>
 <h3 id="clock3"></h3><div class="line3"><button id="sync" class="btn">Play</button><input id="scrub" type="range" min="0" max="${rows.length - 1}" value="0" aria-label="Sample"><select id="rate3" aria-label="Playback rate"><option value="1">1×</option><option value="4">4×</option><option value="12">12×</option></select></div><p id="position3"></p>
 <small>SHARED RGB SHA-256</small><code id="same3"></code><p class="hint">The slider steps through recorded samples at their original presentation times.</p>
 </div></div></section>
 <div class="replay3">${pairs.map(([key, m]) => `<article class="card inset"><h3>${h(names[key])}</h3><div id="sample-${key}"></div><p class="hint">First positive sample · ${stamp(m.rows.find((a) => a.positive?.length)?.time_s)}<br>First confirmed · ${stamp(m.rows.find((a) => a.alerts?.length)?.time_s)}</p></article>`).join("")}</div>
 ${expose ? matchedSummary(pairs, names) : ""}
 ${expose ? pairs.map(([key, m]) => `<section class="card inset"><h2>${h(names[key])} · evaluation</h2>${report(m.summary)}</section>`).join("") : ""}`;
    const slider = q("#scrub");
    function stamp(t) {
      return t == null ? "—" : num(t, 3) + " s";
    }
    function render() {
      const i = Number(slider.value),
        r = rows[i],
        token = ++view;
      if (!valid() || v !== revision) return;
      const img = new Image();
      img.onload = () => {
        if (!valid() || v !== revision || token !== view) return;
        q("#jointFrame").src = img.src;
        q("#clock3").textContent = stamp(r.time_s) + " · sample " + (i + 1) + " / " + rows.length;
        q("#same3").textContent = r.source_sha256;
        q("#position3").textContent = r.geo
          ? num(r.geo.distance_m) + " m along the fixed grid"
          : "Source frame " + r.frame + " · original pilot path";
        for (const [key, m] of pairs) {
          const a = m.rows[i];
          if (!a || a.source_sha256 !== r.source_sha256 || a.time_s !== r.time_s) {
            fail(Error("Misaligned observations. Replay stopped."));
            stop();
            return;
          }
          if (a.error || !a.scores) {
            q("#sample-" + key).textContent = "Unanswered · " + (a.error || "No measurement");
            continue;
          }
          q("#sample-" + key).innerHTML = `<strong>${h(label(a))}</strong>${Object.keys(labels)
            .filter((k) => k !== "normal")
            .map(
              (k) =>
                `<div class="row"><span>${taskName(k)}</span><b>${pct(a.scores[k])}</b></div><div class="track"><i style="width:${100 * a.scores[k]}%"></i></div>`,
            )
            .join("")}
   <p>${num(a.inference_ms)} ms inference · ${num(1000 / a.processing_ms)} FPS</p><small>${a.alerts.length ? "Confirmed · " + a.alerts.map((e) => h(taskName(e.label))).join(", ") : a.review_flags.length ? "Review only" : "No confirmation"}</small>`;
        }
        if (playing && i + 1 < rows.length)
          timer = setTimeout(
            () => {
              if (valid() && v === revision && token === view) {
                slider.value = i + 1;
                render();
              }
            },
            ((rows[i + 1].time_s - r.time_s) * 1000) / +q("#rate3").value,
          );
        else if (i + 1 === rows.length) {
          playing = false;
          q("#sync").textContent = "Replay";
        }
      };
      img.onerror = () => {
        if (valid() && token === view) fail(Error("Could not verify that source frame."));
      };
      img.src = `/api/experiments/${j.id}/frame/${i}?attempt=${j.attempt}&lossless=1`;
    }
    q("#sync").onclick = () => {
      if (playing) {
        stop();
        q("#sync").textContent = "Play";
        return;
      }
      playing = true;
      if (+slider.value === rows.length - 1) slider.value = 0;
      q("#sync").textContent = "Pause";
      render();
    };
    slider.oninput = () => {
      stop();
      q("#sync").textContent = "Play";
      render();
    };
    render();
  }
  async function watch(j) {
    stop();
    job = j;
    const v = ++revision;
    q("#models3").innerHTML = q("#contest").innerHTML = "";
    const live = ["running", "queued"].includes(j.state);
    q("#runModels").disabled = live;
    q("#pauseJob").hidden = !live;
    q("#resumeJob").hidden = live || j.state === "complete";
    const fraction = Math.min(1, j.progress);
    q("#progress3").value = fraction;
    q("#state3").textContent =
      j.source + " · " + j.state + " · " + j.samples + " matched samples · " + pct(fraction);
    q("#issue3").textContent = j.error || "";
    if (live) {
      timer = setTimeout(async () => {
        if (valid() && revision === v)
          try {
            const status = await jobs("/" + j.id);
            if (valid() && revision === v) await watch(status);
          } catch (e) {
            fail(e);
          }
      }, 600);
    } else {
      await recent();
      if (valid() && revision === v) await results(j);
    }
  }
  async function send(path, body = {}) {
    try {
      stop();
      revision++;
      q("#models3").innerHTML = q("#contest").innerHTML = "";
      q("#issue3").textContent = "";
      q("#runModels").disabled = true;
      const res = await jobs(path, body);
      if (valid()) await watch(res);
    } catch (e) {
      fail(e);
    }
  }
  q("#runModels").onclick = () => {
    const models = [...root.querySelectorAll(".choice3 input:checked")].map((x) => x.value);
    if (models.length < 2) {
      fail(Error("Choose at least two recognition systems."));
      return;
    }
    send("", {
      mode: q("#kind").value,
      source: q("#selection").value,
      models,
      calibration: calibration(),
    });
  };
  q("#pauseJob").onclick = () => send("/" + job.id + "/pause");
  q("#resumeJob").onclick = () => send("/" + job.id + "/resume");
  q("#recent3").onchange = async (e) => {
    if (e.target.value)
      try {
        const j = await jobs("/" + e.target.value);
        if (valid()) await watch(j);
      } catch (err) {
        fail(err);
      }
  };
  try {
    const list = await recent();
    if (list.length && valid()) await watch(list[0]);
  } catch (e) {
    fail(e);
  }
}
