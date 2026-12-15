import {
  $,
  $$,
  main,
  api,
  esc,
  pretty,
  header,
  stamp,
  icon,
  num,
  download,
  dialog,
  controls,
  showClock,
  playState,
  bars,
} from './ui.js';
export const names = {
  grid: 'Fixed grid',
  greedy: 'Bayesian greedy',
  mcts: 'MCTS',
  greedy_history: 'Greedy · Seattle',
  mcts_history: 'MCTS · Seattle',
};
export const colors = {
  grid: '#62ddfa',
  greedy: '#ff975e',
  mcts: '#e2d27b',
  greedy_history: '#ff975e',
  mcts_history: '#e2d27b',
};
const explain = {
  grid: 'Sweeps rows in order, starting in the southwest.',
  greedy: 'Chooses the next view by expected benefit per second.',
  mcts: 'Simulates continuations before choosing a move.',
};
const strategies = ['grid', 'greedy', 'mcts'];
const label = (k) => `<span class="route-name" style="--route:${colors[k]}">${names[k]}</span>`;
const stat = (k, v) => `<div><small>${k}</small><strong>${v}</strong></div>`;
const options = (values, v) =>
  values
    .map(
      (key) =>
        `<option value="${key}" ${v === key ? 'selected' : ''}>${esc(names[key] || pretty(key))}</option>`,
    )
    .join('');
const percent = (x) => num(x * 100, 1) + '%';
function canvasMap(canvas, map, run, rows, t, heat = true, reveal = false) {
  const ctx = canvas.getContext('2d'),
    w = canvas.width,
    n = run.config.n,
    size = w / n,
    x = (u) => (u + 0.5) * size,
    y = (v) => w - x(v);
  ctx.fillStyle = '#153234';
  ctx.fillRect(0, 0, w, w);
  if (map.naturalWidth) ctx.drawImage(map, 0, 0, w, w);
  ctx.fillStyle = 'rgba(9,32,34,.54)';
  ctx.fillRect(0, 0, w, w);
  for (const row of rows) {
    const steps = row.samples.filter((e) => e.t <= t + 0.000001),
      s = steps.at(-1),
      color = colors[row.algorithm];
    if (rows.length === 1) {
      const p = s.ready != null && t >= s.ready ? s.updated : s.heat;
      if (heat && p) {
        const max = Math.max(...p);
        p.forEach((v, j) => {
          if (v <= 0 || max <= 0) return;
          ctx.fillStyle = `rgba(255,156,50,${0.54 * Math.sqrt(v / max)})`;
          ctx.fillRect((j % n) * size, w - (Math.floor(j / n) + 1) * size, size, size);
        });
      }
      ctx.fillStyle = '#36ead976';
      for (const e of steps)
        for (const j of e.new || [])
          ctx.fillRect(
            ((j % (4 * n)) * size) / 4,
            w - ((Math.floor(j / (4 * n)) + 1) * size) / 4,
            size / 4 + 0.5,
            size / 4 + 0.5,
          );
    }
    ctx.strokeStyle = '#e6f8f331';
    ctx.lineWidth = 1;
    if (row === rows[0])
      for (let a = 0; a <= n; a++) {
        ctx.beginPath();
        ctx.moveTo(0, a * size);
        ctx.lineTo(w, a * size);
        ctx.moveTo(a * size, 0);
        ctx.lineTo(a * size, w);
        ctx.stroke();
      }
    function line(points, stroke, width, fill) {
      ctx.beginPath();
      points.forEach(([a, b], i) => ctx[i ? 'lineTo' : 'moveTo'](x(a), y(b)));
      ctx.lineJoin = 'round';
      ctx.lineCap = 'round';
      if (fill) {
        ctx.closePath();
        ctx.fillStyle = fill;
        ctx.fill();
      }
      ctx.strokeStyle = stroke;
      ctx.lineWidth = width;
      ctx.stroke();
    }
    const path = steps.map((e) => e.position);
    line(path, '#051e22b8', 10);
    line(path, color, 5);
    line(s.footprint, color, 2.5, color + '35');
    if (s.input) {
      ctx.setLineDash([6, 5]);
      line(s.input, 'white', 2.4, '#ffffff22');
      ctx.setLineDash([]);
    }
    const [a, b] = s.position;
    ctx.save();
    ctx.translate(x(a), y(b));
    ctx.rotate((s.yaw * Math.PI) / 180);
    ctx.beginPath();
    ctx.moveTo(0, -16);
    ctx.lineTo(12, 12);
    ctx.lineTo(0, 7);
    ctx.lineTo(-12, 12);
    ctx.closePath();
    ctx.strokeStyle = '#071e22';
    ctx.lineWidth = 5;
    ctx.stroke();
    ctx.fillStyle = color;
    ctx.fill();
    ctx.restore();
    if (reveal)
      for (const e of row.events) {
        const px = x(e.x / 9),
          py = y(e.y / 9);
        ctx.fillStyle = '#b5213d';
        ctx.strokeStyle = '#fff';
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.arc(px, py, 13, 0, 2 * Math.PI);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = '#fff';
        ctx.font = 'bold 16px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText(String(e.id + 1), px, py + 6);
      }
  }
}
export async function overview(scope) {
  main.innerHTML = `<section class="lead"><div class="question"><small>01 &nbsp;/&nbsp; Research overview</small><h1>Can a smarter route find a victim faster?</h1>
 <p>Three simulated drones start together. Each has <b>90 seconds</b> to search the same area. Watch where they look, then see whether the camera and AI can recognize an emergency.</p>
 <div class="actions"><a class="primary accent" href="#compare/demo">${icon('play', 16)} Start comparison</a><a class="outline" href="#dashboard">See results ${icon('arrow', 16)}</a></div>
 <div class="leadnote">Search strategy is the variable. Camera, speed and conditions are matched.</div></div>
 <figure class="heroMap"><canvas id="overviewMap" width="660" height="660" aria-label="Three actual development routes on a synthetic map"></canvas>
 <small class="mapcaption">Synthetic · 10 × 10</small><div class="compass">↑ N</div><div class="mapkey">${strategies.map(label).join('')}</div></figure></section>
 <div class="sectionrow"><div><small>The experiment</small><h2>Three ways to choose the next view</h2></div><a class="link" href="#methods">How the tests work ↗</a></div>
 <div class="columns">${strategies.map((a, i) => `<article class="paper routeintro" style="--route:${colors[a]}"><small>0${i + 1} &nbsp; / &nbsp; A* navigation</small><h2>${names[a]}</h2><p>${explain[a]}</p></article>`).join('')}</div>
 <div class="twins block"><section class="paper"><small>Flight path</small><h2>Was the target in view?</h2><p>Choose a map, change the camera and reveal the targets after the run. Search-only trials use a fixed visibility rule.</p><a class="link" href="#flight">Open simulator ↗</a></section>
 <section class="paper"><small>Real footage</small><h2>What did the model recognize?</h2><p>Follow a pilot’s recorded flight. Review the exact model input and compare delivered alerts with blinded AI visual review.</p><a class="link" href="#patrol">Play a patrol ↗</a></section></div>`;
  const run = await api('/api/v2/data/overview.json');
  if (!scope.active()) return;
  const map = new Image();
  map.src = run.map;
  await map.decode();
  if (scope.active()) canvasMap($('#overviewMap'), map, run, run.routes, 90, false);
}
const profileKey = 'aider-v2-stationary';
function stored() {
  try {
    return JSON.parse(localStorage.getItem(profileKey)) || { readings: {} };
  } catch {
    return { readings: {} };
  }
}
const numeric = (k, l, min, max, value, step = 1) =>
  `<label>${l}<input type="number" name="${k}" value="${value}" min="${min}" max="${max}" step="${step}" required></label>`;
function controlsPanel(set, compare, demo) {
  return `<form id="design" class="paper"><div class="formrow">
 <label>Run type<select id="mode"><option value="research">Research Mode</option><option value="explore" ${demo ? 'selected' : ''}>Exploration Mode</option></select></label>
 <label>Evaluation<select id="metric"><option value="search">Search only</option><option value="ai">End-to-end AI</option></select></label>
 ${compare ? '' : `<label>Strategy<select id="algo">${options(strategies, 'greedy')}</select></label>`}
 <label>Adaptive prior<select id="prior"><option value="uniform">Uniform</option><option value="history">Seattle history</option></select></label>
 <button class="primary accent" id="go" type="submit">${icon('play', 15)} Run ${compare ? 'comparison' : 'flight'}</button></div>
 <div id="fixed" class="formrow block">
 <label>Frozen placement<select id="cohort"><option value="main">Primary experiment</option><option value="transfer">Seattle transfer</option><option value="control">Matched control</option></select></label>
 <label>Matched draw<select id="draw">${Array.from({ length: 100 }, (_, i) => `<option value="${i}">${set.protocol.layouts[Math.floor(i / 20)]} · ${(i % 20) + 1} of 20</option>`).join('')}</select></label>
 <label>Weather<select id="weather">${options(set.protocol.conditions, 'clear')}</select></label></div>
 <p id="lockNote"></p>
 <fieldset id="explore" class="fields" hidden>
 <label>Landscape<select name="terrain">${options(set.terrains, 'residential')}</select></label>
 <label>Map size<select name="n">${[10, 20, 30].map((k) => `<option value="${k}">${k} × ${k}</option>`).join('')}</select></label>
 <label>Scenario<select name="target">${options(['person', 'mixed', 'fire', 'flooded_areas', 'collapsed_building', 'traffic_incident'], 'person')}</select></label>
 ${numeric('count', 'Incidents · 0 for control', 0, 5, 1)}
 <label>Conditions<select name="condition">${options(['clear', 'haze', 'dusk'])}</select></label>
 ${numeric('seed', 'Start & placement seed', 0, 2147483647, 17)}
 ${numeric('layout', 'Layout seed', 0, 2147483647, 132)}
 ${numeric('altitude', 'Altitude · m', 6, 40, 18, 0.5)}
 ${numeric('speed', 'Speed · m/s', 1, 12, 5, 0.5)}
 ${numeric('budget', 'Flight budget · s', 15, 120, 90)}
 ${numeric('scale', 'Target size · ×', 0.5, 2, 1, 0.1)}
 ${numeric('obstruction', 'Obstruction · 0–1', 0, 1, 0.4, 0.05)}
 ${numeric('crowd', 'Crowd density · 0–5', 0, 5, 1)}
 ${numeric('light', 'Light level · ×', 0.5, 1.3, 1, 0.05)}
 ${numeric('onset', 'First onset · s', 0, 119, 0)}
 ${numeric('spacing', 'Stagger onsets · s', 0, 45, 0)}
 ${numeric('duration', 'Event duration · s', 1, 240, 240)}
 <label>Profile<select id="profile"><option value="base">Estimated F450</option><option value="custom">Saved profile</option></select></label>
 <label>Start x,y,yaw · optional<input name="start" placeholder="0,0,90" /></label>
 <label>Target x,y pairs · optional<input name="locations" placeholder="4,5 7,8" /></label>
 <p>Enter one pair per target, separated by spaces. Origin is southwest. North is 0°, east is 90°.</p><p><a href="#prototype">Calibrate camera and sensors ↗</a></p></fieldset><p role="status" id="simStatus"></p></form>`;
}
export async function sim(scope, compare, id) {
  const set = await api('/api/v2/settings');
  if (!scope.active()) return;
  main.innerHTML =
    header(
      'Synthetic flight · CPU simulation',
      compare ? 'Compare algorithms' : 'Interactive simulator',
      compare
        ? 'One clock, three strategies and a common starting pose. Each camera updates at the next capture.'
        : 'Choose a strategy to investigate its route, camera view and decisions.',
      `<a class="outline" href="#${compare ? 'flight' : 'compare'}">${compare ? 'Single flight' : 'Compare all three'} ${icon('arrow', 15)}</a>`,
    ) +
    controlsPanel(set, compare, id === 'demo') +
    '<div id="stage"></div>';
  const form = $('#design'),
    mode = $('#mode'),
    metric = $('#metric'),
    panel = $('#explore');
  let cancel = () => {},
    generation = 0;
  const update = () => {
    let research = mode.value === 'research';
    panel.hidden = panel.disabled = research;
    $('#fixed').hidden = !research;
    const draw = +$('#draw').value;
    const ai = metric.value === 'ai';
    $('#cohort option[value="transfer"]').disabled = ai;
    if (ai && $('#cohort').value === 'transfer') $('#cohort').value = 'main';
    if (!research && metric.value === 'ai' && form.elements.target.value === 'person')
      form.elements.target.value = 'fire';
    $('#prior').disabled = research && metric.value === 'ai';
    if ($('#prior').disabled) $('#prior').value = 'uniform';
    $('#lockNote').textContent = research
      ? `Locked · 20 × 20 · 18 m · 5 m/s · 90 s · ${$('#cohort').value === 'control' ? 'No incident' : ai ? pretty(['fire', 'flooded_areas', 'traffic_incident', 'collapsed_building'][draw % 4]) : 'One simulated victim'} · seed ${set.protocol.base_seed + Math.floor(draw / 20) * 100 + (draw % 20) + (ai ? 1000 : 0)}`
      : `Exploration is separate from the frozen trials. AIDER has no person class. Camera settings come from your selected profile.`;
  };
  mode.onchange = metric.onchange = $('#draw').onchange = $('#cohort').onchange = update;
  if (id === 'alarm') {
    metric.value = 'ai';
    $('#cohort').value = 'control';
    $('#draw').value = '99';
    $('#weather').value = 'dusk';
  }
  update();
  const launch = async (play = false) => {
    const research = mode.value === 'research';
    const args = {
      research,
      mode: metric.value,
      historical: $('#prior').value === 'history',
      algorithm: compare ? 'all' : $('#algo').value,
    };
    if (research)
      Object.assign(args, {
        draw: +$('#draw').value,
        weather: $('#weather').value,
        cohort: $('#cohort').value,
      });
    if (!research) {
      const c = {};
      for (let [k, v] of new FormData(form)) {
        if (['terrain', 'condition', 'target'].includes(k)) c[k] = v;
        else if (k === 'start' || k === 'locations') {
          if (v.trim())
            c[k] =
              k === 'start'
                ? v.split(',').map(Number)
                : v
                    .trim()
                    .split(/\s+/)
                    .map((p) => p.split(',').map(Number));
        } else c[k] = Number(v);
      }
      if ($('#profile').value === 'custom') c.camera = stored();
      args.config = c;
    }
    const gen = ++generation;
    cancel();
    $('#stage').innerHTML = '';
    $('#go').disabled = true;
    $('#simStatus').textContent =
      args.mode === 'ai'
        ? 'Analyzing the simulated camera views on CPU… This can take 30 seconds or more. Your flight budget stays unchanged.'
        : 'Calculating routes and camera views… The flight clock starts at zero when the run is ready.';
    try {
      const run = await api('/api/v2/run', args);
      if (!scope.active() || gen !== generation) return;
      $('#simStatus').textContent = '';
      cancel = await theatre(run, scope, play);
      if (id === 'alarm' && gen === 1) {
        $('#position').value = 70;
        $('#position').dispatchEvent(new Event('input'));
      }
      if (play) $('#stage').scrollIntoView({ block: 'start' });
    } catch (e) {
      if (scope.active()) $('#simStatus').textContent = e.message;
    } finally {
      if (scope.active()) $('#go').disabled = false;
    }
  };
  form.oninput = () => {
    if ($('#stage').childElementCount)
      $('#simStatus').textContent = 'Settings changed. Run again to apply them.';
  };
  form.onsubmit = (e) => {
    e.preventDefault();
    launch(true);
  };
  scope.onExit(() => cancel());
  await launch(id === 'demo');
}
function board(row, i) {
  return `<section class="paper cockpit" data-r="${i}">
 <div class="row"><h2>${label(row.algorithm)}</h2><strong class="rate"></strong></div>
 <div class="pairing"><figure class="viewmap"><canvas width="640" height="640" aria-label="${names[row.algorithm]} search map"></canvas><span class="compass">↑ N</span></figure>
 <div class="obs"><button class="capture" title="Inspect original and exact model input"><img alt="Synthetic aerial camera"><span>${icon('expand', 14)}</span></button><p class="timecode mono"></p>
 <div class="telemetry"></div><div class="prediction-text"></div><p class="decision"></p></div></div></section>`;
}
async function theatre(run, scope, play) {
  const map = new Image();
  map.src = run.map;
  await map.decode();
  if (!scope.active()) return () => {};
  const end = run.config.budget;
  $('#stage').innerHTML =
    `<div class="row runhead"><h2>${pretty(run.config.terrain).replace(/^./, (c) => c.toUpperCase())} · ${run.config.n} × ${run.config.n}</h2>
 <div class="actions"><select aria-label="Playback speed" id="rate">${[1, 2, 5, 10].map((a) => `<option value="${a}" ${a === 5 ? 'selected' : ''}>${a}× speed</option>`).join('')}</select>
 <button id="reveal" class="outline" disabled>Reveal targets</button><button id="saveRun" class="outline">Export run</button></div></div>
 <div class="master">${controls(end, '.01')}</div>
 <div class="legend"><span>Solid · camera</span><span>Dashed · AIDER input</span><span class="mintkey">Seen ground</span><label><input type="checkbox" id="heat" checked> Amber · relative cell probability</label><span>${run.config.count} scheduled incident${run.config.count === 1 ? '' : 's'}</span></div>
 <div class="columns ${run.routes.length === 1 ? 'solo' : ''}">${run.routes.map(board).join('')}</div>
 <div class="twins block"><section class="paper" id="after"></section><section class="paper phone"><small>Simulated phone · No calls or messages</small><div id="phone"></div></section></div>
 <p class="block">The map marks captured positions. Distance updates at each stop, including partial travel at the deadline. Only the classifier mode runs AIDER. A scene classification provides no target coordinates.</p>`;
  let t = 0,
    playing = false,
    lastTime,
    frame,
    reveal = false,
    active = true,
    version = 0;
  const shown = [];
  let lastStatus;
  const now = () => scope.active() && active;
  const paint = () => {
    if (!now()) return;
    const ended = t >= end;
    if (!ended) reveal = false;
    $('#reveal').disabled = !ended;
    $('#reveal').textContent = reveal ? 'Hide targets' : 'Reveal targets';
    showClock(t);
    const calls = [];
    run.routes.forEach((r, i) => {
      const s = r.samples.findLast((o) => o.t <= t + 0.000001),
        el = $('[data-r="' + i + '"]');
      const ready = s.ready != null && t >= s.ready;
      const key = [s.t, ready, reveal, $('#heat').checked, ended].join(',');
      for (const a of r.alerts)
        if (a.delivery != null && a.delivery <= t) calls.push([r.algorithm, a]);
      if (shown[i] === key) return;
      shown[i] = key;
      canvasMap($('canvas', el), map, run, [r], t, $('#heat').checked, reveal);
      $('.capture img', el).src = s.frame;
      $('.capture', el).onclick = async () => {
        const v = ++version;
        dialog('<h2>Retrieving full-resolution pixels…</h2>');
        try {
          const images = await Promise.all(
            [false, true].map(async (crop) => {
              const res = await fetch('/api/v2/image', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                  config: run.config,
                  transfer: run.transfer,
                  position: s.position,
                  yaw: s.yaw,
                  t: s.t,
                  crop,
                }),
              });
              if (!res.ok) throw new Error('Frame unavailable');
              return URL.createObjectURL(await res.blob());
            }),
          );
          if (!now() || v !== version || !$('dialog').open) {
            images.forEach((x) => URL.revokeObjectURL(x));
            return;
          }
          $('dialog article').innerHTML =
            `<small>Capture · ${stamp(s.t)}</small><h2>Camera and exact crop</h2><div class="inspect"><img src="${images[0]}" alt="Full simulated camera"><img src="${images[1]}" alt="Model crop"></div>${s.scores && ready ? bars(s.scores) : '<p>No score displayed at this capture time.</p>'}`;
          $('dialog').addEventListener(
            'close',
            () => images.forEach((x) => URL.revokeObjectURL(x)),
            { once: true },
          );
        } catch (e) {
          if (now()) $('dialog article').textContent = e.message;
        }
      };
      $('.timecode', el).textContent = `${stamp(s.t)} · (${s.position}) · ${s.yaw}°`;
      $('.rate', el).textContent = percent(s.coverage) + ' seen';
      $('.telemetry', el).innerHTML =
        stat('Distance', num(ended ? r.meters : s.meters) + ' m') +
        stat('Crop area', percent(s.crop_area));
      $('.decision', el).textContent = s.reason;
      $('.prediction-text', el).textContent =
        run.mode === 'search'
          ? 'Search only · No classifier'
          : ready
            ? `${pretty(s.winner)} ${percent(s.scores[s.winner])} · ${Math.min(s.streak, 2)}/2 · ${num(s.processing_ms)} ms CPU`
            : 'Awaiting classification…';
    });
    const status = [ended, reveal, calls.map(([, a]) => a.delivery).join('/')].join('-');
    if (status === lastStatus) return;
    lastStatus = status;
    $('#phone').innerHTML =
      calls
        .sort((a, b) => a[1].delivery - b[1].delivery)
        .map(
          ([algo, a]) =>
            `<article>${label(algo)} · Delivered ${stamp(a.delivery)}<p>${pretty(a.label)} · ${percent(a.score)} · Scene only ${ended ? ' · ' + a.status : ''}</p></article>`,
        )
        .join('') ||
      `<p>${run.mode === 'search' ? 'Search-only mode measures visibility. Choose end-to-end AI for alert delivery.' : 'No notifications delivered.'}</p>`;
    $('#after').innerHTML = ended
      ? `<small>Completed · ${end} s</small><h2>${run.mode === 'search' ? 'Sufficient visibility' : 'Correct alerts'}</h2>${run.routes.map((r) => `<p>${names[r.algorithm]} · ${r.total ? r.found + ' of ' + r.total + ' · ' + (r.first == null ? 'miss' : stamp(r.first)) : run.mode === 'search' ? 'Control · no classifier' : 'Control · ' + r.false + ' false alerts'} · ${r.waypoints} waypoints</p>${reveal ? r.events.map((e) => `<p>#${e.id + 1} ${pretty(e.label)} @ (${e.cell}) · view ${stamp(e.physical)} · crop ${stamp(e.crop)} · sufficient ${stamp(e.sufficient)} · predicted ${stamp(e.predicted)} · confirmed ${stamp(e.confirmed)} · alert ${stamp(e.alert)}</p>`).join('') : ''}`).join('')}`
      : '<small>Mission monitor</small><h2>Follow the camera</h2><p>Select a view to inspect the original and 224 × 224 crop. Advance to the end to see the evaluator’s marks.</p>';
  };
  function tick(ts) {
    if (!playing || !now()) return;
    // A queued animation frame can predate the click that started playback.
    t = Math.min(end, t + (Math.max(0, ts - lastTime) * Number($('#rate').value)) / 1000);
    lastTime = ts;
    paint();
    if (t >= end) set(false);
    else frame = requestAnimationFrame(tick);
  }
  function set(flag) {
    cancelAnimationFrame(frame);
    playing = flag;
    playState(flag);
    if (flag) {
      if (t >= end) t = 0;
      lastTime = performance.now();
      frame = requestAnimationFrame(tick);
    }
  }
  $('#play').onclick = () => set(!playing);
  $('#position').oninput = (e) => {
    t = +e.target.value;
    paint();
  };
  $('#replay').onclick = () => {
    t = 0;
    set(true);
  };
  $('#heat').onchange = () => {
    shown.length = 0;
    paint();
  };
  $('#reveal').onclick = () => {
    reveal = !reveal;
    paint();
  };
  $('#saveRun').onclick = () => download('matched-run.json', run);
  paint();
  if (play) set(true);
  return () => {
    active = false;
    cancelAnimationFrame(frame);
  };
}
export async function prototype(scope) {
  const { fields } = await api('/api/v2/settings');
  if (!scope.active()) return;
  const types = ['estimated', 'measured', 'calculated', 'manufacturer-specified', 'unavailable'];
  main.innerHTML =
    header(
      'Stationary prototype · F450',
      'Prototype & calibration',
      'Pixhawk PX4 2.4.8 · Raspberry Pi 4 · OV5647 camera · HC-SR04 distance sensor',
      '<a href="#flight" class="outline">Open simulator ↗</a>',
    ) +
    `<div class="twins"><section class="paper"><small>Evidence</small><h2>Estimated starting profile</h2><p>Plan 17 identifies the hardware. A nine-photo suspension study estimates a balance point in the image. It provides no calibrated mass, field of view or 3D sensor offset. Missing values stay unavailable.</p></section>
 <section class="paper"><small>Stationary measurements only</small><h2>What changes in a flight?</h2><p>Camera geometry changes rays and pixels. Delays advance the clock. Mass affects acceleration with a supplied force estimate. Within validated range, a conservative sensor reading caps speed. No motors, physical movement or messages are required.</p></section></div>
 <section class="paper block"><div class="row"><h2>Camera and sensor profile</h2><div class="actions"><button id="restore" class="outline">Reset form</button><button id="import" class="outline">Import JSON</button><input id="file" type="file" accept=".json" hidden><button class="outline" id="export">Export JSON</button></div></div>
 <form id="cal"><div class="calgrid"></div><div class="row block"><button class="primary">Save on this device</button><output id="saved" role="status"></output></div></form>
 <div class="bench block"><h2>Compare with the estimated profile</h2><p>Geometry at 18 m and an optional stationary range reference. The sensor reading is a calculated two-standard-deviation lower estimate. No estimate appears outside its validated range.</p><label>Stationary range reference (m) <input id="reference" type="number" step="0.01" min=".01" max="10" placeholder="Optional"></label><div class="numbers" id="computed"></div></div>
 <p class="block">In Exploration Mode select Saved profile. Research Mode always uses the frozen values. Bias is the reading minus the reference distance. Use the standard deviation of repeat measurements. Leave range, bias and uncertainty blank if unmeasured.</p></section>`;
  const display = (data) => {
    $('.calgrid').innerHTML = Object.entries(fields)
      .map(([k, [title, unit, value, min, max]]) => {
        const m = data?.readings?.[k] || {
          value,
          source: value == null ? 'unavailable' : 'estimated',
        };
        return `<div><label for="val-${k}">${esc(title)} · ${unit}</label><input id="val-${k}" type="number" step="${['width', 'height'].includes(k) ? '1' : 'any'}" min="${min}" max="${max}" value="${esc(m.value ?? '')}" ${value == null ? '' : 'required'}><select aria-label="${esc(title)} source" id="type-${k}">${options(types, m.source)}</select></div>`;
      })
      .join('');
  };
  function compareProfile() {
    const v = (k) => ($('#val-' + k).value === '' ? null : +$('#val-' + k).value);
    const sensor = +$('#reference').value;
    const valid =
      sensor > 0 && sensor <= v('range_limit') && v('bias') != null && v('sigma') != null;
    const swath = (h, f, t) =>
      (2 * h * Math.tan((f * Math.PI) / 360)) / Math.sin((t * Math.PI) / 180);
    $('#computed').innerHTML =
      stat('Base swath', num(swath(18, 66, 72)) + ' m') +
      stat('Current swath', num(swath(18 + v('up'), v('hfov'), v('tilt'))) + ' m') +
      stat('Base capture to alert', '0.43 s') +
      stat('Current capture to alert', stamp(v('delay') + v('acquire') + v('radio'))) +
      stat(
        'Range lower bound',
        valid ? num(Math.max(0, sensor + v('bias') - 2 * v('sigma')), 3) + ' m' : '—',
      );
  }
  display(stored());
  compareProfile();
  $('#cal').oninput = compareProfile;
  $('#reference').oninput = compareProfile;
  function get() {
    const readings = {};
    for (const k in fields) {
      let val = $('#val-' + k),
        source = $('#type-' + k).value;
      if (!val.checkValidity() || (val.value === '') !== (source === 'unavailable'))
        throw new Error('Check value and source for ' + fields[k][0]);
      readings[k] = { source, value: val.value === '' ? null : +val.value };
    }
    return { readings };
  }
  $('#cal').onsubmit = (e) => {
    e.preventDefault();
    try {
      const data = get();
      localStorage.setItem(profileKey, JSON.stringify(data));
      $('#saved').textContent = 'Saved. Choose Exploration Mode → Saved profile.';
    } catch (err) {
      $('#saved').textContent = err.message;
    }
  };
  $('#export').onclick = () => {
    try {
      download('stationary-profile.json', get());
    } catch (err) {
      $('#saved').textContent = err.message;
    }
  };
  $('#restore').onclick = () => {
    display(null);
    compareProfile();
    $('#saved').textContent = 'Estimates restored in form. Save to apply.';
  };
  $('#import').onclick = () => $('#file').click();
  $('#file').onchange = async (e) => {
    try {
      const file = e.target.files[0];
      if (!file || file.size > 20000) throw new Error('Choose a profile JSON under 20 KB.');
      const data = JSON.parse(await file.text());
      if (!scope.active()) return;
      if (
        !data.readings ||
        Object.keys(data.readings).some(
          (k) => !Object.hasOwn(fields, k) || !types.includes(data.readings[k]?.source),
        )
      )
        throw new Error('Invalid profile keys or sources.');
      display(data);
      compareProfile();
      get();
      $('#saved').textContent = 'Profile imported. Review and save to apply.';
    } catch (err) {
      if (scope.active()) $('#saved').textContent = err.message;
    }
  };
}
