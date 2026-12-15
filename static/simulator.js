import { pctScore } from './common.js';
import {
  $,
  $$,
  main,
  esc,
  api,
  pretty,
  header,
  icon,
  downloadBtn,
  download,
  inspect,
  bars,
  stamp,
  controls,
  showClock,
  playState,
  history,
} from './ui.js';
import { telemetry } from './common.js';
import { drawMap, mapShell } from './map.js';
const names = { grid: 'Fixed grid', greedy: 'Bayesian greedy', mcts: 'MCTS' };
const directions = ['North', 'East', 'South', 'West'];
const option = (val, label) => `<option value="${val}">${label}</option>`;
const pct = (v) => v.toFixed(1) + '%';
export async function simulator(scope) {
  main.innerHTML =
    header(
      'Route simulator &nbsp; / &nbsp; 3 × 3 grid',
      'Maple Crossing',
      '<p>Choose a starting view and compare three search policies. All use A* and the same 90 s budget.</p>',
      downloadBtn,
    ) +
    `<section class="paper settings">
 <label>Environment<select id="variant">${option('v1', 'Street flood') + option('v2', 'Wet road · control')}</select></label>
 <label>Start cell<select id="start">${Array.from({ length: 9 }, (_, i) => option(i, `(${i % 3}, ${Math.floor(i / 3)})`)).join('')}</select></label>
 <label>Heading<select id="heading">${directions.map((s, i) => option(i * 90, s)).join('')}</select></label>
 <button id="compare" class="primary">${icon('play')}Run all three</button>
 <button id="saved" class="outline">Saved baseline</button></section>
 <div id="notice" role="status"></div><main-area></main-area>`;
  $('#heading').value = '180';
  let stop = () => {};
  scope.onExit(() => stop());
  const pending = () => {
    $('#notice').textContent = 'Settings changed. Run all three to update the comparison.';
    $('#saved').disabled = +$('#start').value !== 0 || +$('#heading').value % 180 !== 0;
  };
  $$('select').forEach((s) => (s.onchange = pending));
  async function run(saved) {
    stop();
    const variant = $('#variant').value,
      heading = +$('#heading').value,
      k = +$('#start').value;
    $$('.settings button,.settings select,#export').forEach((e) => (e.disabled = true));
    $('#notice').textContent = saved
      ? 'Opening the archived flight logs…'
      : 'Running three routes with CPU inference…';
    try {
      const trace = await (saved
        ? api(`/api/baseline?heading=${heading}&variant=${variant}`)
        : api('/api/compare', { variant, heading, x: k % 3, y: Math.floor(k / 3) }));
      if (!scope.active()) return;
      $('#notice').textContent = '';
      stop = show(trace);
    } catch (e) {
      if (scope.active()) $('#notice').textContent = 'Comparison unavailable. ' + e.message;
    } finally {
      if (scope.active()) {
        $$('.settings button,.settings select,#export').forEach((e) => (e.disabled = false));
        $('#saved').disabled = k !== 0 || heading % 180 !== 0;
      }
    }
  }
  $('#compare').onclick = () => run(false);
  $('#saved').onclick = () => run(true);
  await run(true);
}

function show(trace) {
  const cfg = trace.config,
    flights = trace.flights;
  const archived = trace.source === 'archive';
  const source = archived
    ? 'Saved baseline · ' + trace.source_commit.slice(0, 7)
    : 'New simulation · ' + trace.engine_base.slice(0, 7) + ' engine';
  const ctrl = cfg.variant === 'v2';
  const title = `${ctrl ? 'Wet road' : 'Street flood'} · ${directions[cfg.heading / 90]} · (${cfg.start.join(', ')})`;
  const metric = (v) => (v == null ? '—' : stamp(v));
  const rows = flights
    .map(
      ({ metrics: m, strategy }, i) => `<tr data-row="${i}">
 <th><button class="link" data-pick="${i}">${names[strategy]}</button></th>
 <td>${metric(m.first_visible_s)}</td><td>${metric(m.first_crop_s)}</td>
 <td>${metric(m.first_correct_s)}</td><td>${m.false_alerts}</td>
 <td>${m.timeout ? '90 s timeout' : m.status === 'normal_complete' ? 'Control complete' : esc(m.status)}</td>
 </tr>`,
    )
    .join('');
  $('main-area').innerHTML = `<section class="paper results">
 <div class="row"><h2>${title}</h2><span class="sub">${source}</span></div>
 <div class="scroll"><table><thead><tr><th>Strategy + A*</th><th>First visible</th><th>In crop</th><th>Correct alert</th><th>False alerts</th><th>Outcome</th></tr></thead><tbody>${rows}</tbody></table></div>
 <p>First visible uses 31 of 6,144 original rays. In crop uses the first capture with any flood surface in the central 224 × 224 input. Alert time is delivery. A dash means no such event.</p>
 </section>
 <div class="row simhead"><h2>Route playback</h2><div class="tabs">${flights.map((f, i) => `<button data-pick="${i}">${names[f.strategy]}</button>`).join('')}</div></div>
 <div class="simgrid">
 <section class="simplayer">
 <div class="mapviews"><div class="camera"><img id="source" alt="Latest waypoint camera capture"><div class="framebox"></div></div>${mapShell('map')}</div>
 ${controls(90, 0.01)}
 <div class="under"><span id="pose"></span><span>6× playback · 18 m · tilt 55°</span></div>
 <div class="paper decision"><small>Route decision</small><p id="decision"></p>
 <div id="shortcuts" class="actions"></div></div></section>
 <aside class="paper model">
 <div class="row"><h2>Observation</h2><span class="tag" id="winner"></span></div>
 <div class="prediction"><button id="inspect" title="Inspect camera capture" aria-label="Inspect camera capture"><img id="input" alt="Exact model crop">${icon('expand', 16)}</button>
 <div><b id="timing"></b><p id="evidence"></p><span id="streak"></span></div></div>
 <div id="scores"></div><p class="mono frameid" id="frameid"></p></aside></div>
 <section class="paper logbook"><div class="row"><h2>Flight log</h2><button class="outline" id="csv">${icon('export')}CSV</button></div>
 <div id="alerts"></div><p>Select a capture time to inspect the input or its delivery time to reveal the scores.</p>
 <div class="scroll"><table><thead><tr><th>Capture</th><th>Delivered</th><th>Cell</th><th>Heading</th><th>Water in frame</th><th>In crop</th><th>Top class</th><th>Flood score</th></tr></thead><tbody id="observations"></tbody></table></div></section>
 <details><summary>Run ${trace.id} · frozen settings and provenance</summary><pre></pre></details>`;
  $('pre').textContent = JSON.stringify({ ...trace, flights: undefined }, null, 2);
  $('#export').onclick = () => download('maple-' + trace.id + '.json', trace);
  $('#csv').onclick = () => download('maple-' + trace.id + '.csv', csv(trace));
  let index = 0,
    t = 0,
    request,
    previous = '',
    active;
  const stop = () => {
    cancelAnimationFrame(request);
    request = 0;
    if ($('#play')) playState(false);
  };
  const jump = (s) => {
    stop();
    t = +s;
    paint();
  };
  function select(i) {
    index = i;
    const f = flights[i],
      obs = f.events.filter((e) => e.kind === 'observation');
    $$('[data-pick]').forEach((b) => b.setAttribute('aria-pressed', +b.dataset.pick === i));
    $$('[data-row]').forEach((tr) => tr.classList.toggle('selected', +tr.dataset.row === i));
    $('#observations').innerHTML = obs
      .map(
        (
          e,
        ) => `<tr data-at="${e.capture_t}"><td><button class="link" data-jump="${e.capture_t}">${stamp(e.capture_t)}</button></td>
   <td><button class="link" data-jump="${e.t}">${stamp(e.t)}</button></td><td>${e.x}, ${e.y}</td><td>${e.heading}°</td><td>${pct(e.original_pct)}</td><td>${pct(e.crop_pct)}</td><td data-result="${e.t}"></td><td data-prob="${e.t}"></td></tr>`,
      )
      .join('');
    const first = obs.find((e) => e.visible) ?? obs[0];
    $('#shortcuts').innerHTML =
      `<button data-jump="${first.capture_t}" class="outline">${first.visible ? 'First visible' : 'First capture'} · ${stamp(first.capture_t)}</button><button data-jump="${first.t}" class="outline">Score delivery · ${stamp(first.t)}</button><button data-jump="90" class="outline">End</button>`;
    $$('[data-jump]').forEach((b) => (b.onclick = () => jump(b.dataset.jump)));
    previous = '';
    paint();
  }
  function paint() {
    const f = flights[index],
      tele = telemetry(f, t, cfg),
      e = tele.capture;
    if (!e) return;
    const o =
      tele.observed?.frame_id === e.frame_id && Math.abs(tele.observed.capture_t - e.t) < 1e-6
        ? tele.observed
        : null;
    showClock(t);
    drawMap($('#map'), { map: cfg.map, camera: cfg.camera, map_image: '/map.jpg' }, cfg, tele);
    $('#pose').textContent =
      `${names[f.strategy]} · ${tele.distance.toFixed(1)} m · ${Math.round(tele.heading) % 360}°`;
    const key = [index, e.t, o?.t, tele.decision?.t].join('-');
    if (previous === key) return;
    previous = key;
    active = { e, o };
    $('#source').src = e.frame;
    $('#input').src = `/maple/${e.frame_id}.png`;
    $('#frameid').textContent = e.frame_id + '.jpg';
    $('#winner').textContent = o ? pretty(o.winner) : 'Pending';
    $('#timing').textContent = stamp(e.t) + ' → ' + (o ? stamp(o.t) : 'pending');
    $('#evidence').textContent =
      `Flood area · ${pct(e.original_pct)} frame / ${pct(e.crop_pct)} crop`;
    $('#streak').textContent = o
      ? `${o.streak} / 2 confirmations${o.winner === 'normal' ? ' · reset' : ''}`
      : 'Awaiting delivery';
    $('#scores').innerHTML = bars(o?.scores);
    $('#decision').textContent =
      tele.decision?.reason || 'Holding at the starting waypoint for the first observation.';
    $('#alerts').innerHTML = history(
      tele.alerts.map((a) => a.alert),
      false,
    );
    const obs = f.events.filter((a) => a.kind === 'observation');
    $$('#observations tr').forEach((row, i) => {
      row.classList.toggle('selected', +row.dataset.at === e.t);
      const s = obs[i],
        seen = s.t <= t + 1e-7;
      $('[data-result]', row).textContent = seen ? pretty(s.winner) : '—';
      $('[data-prob]', row).textContent = seen ? pctScore(s.scores.flooded_areas) : '—';
    });
  }
  $('#inspect').onclick = () => {
    stop();
    const { e, o } = active;
    inspect(e.frame, $('#input').src, e.t, o?.t, o?.scores, e.frame_id + '.jpg');
  };
  const onResize = () => {
    if ($('#map')) paint();
  };
  const ro = new ResizeObserver(onResize);
  ro.observe($('#map'));
  function play() {
    if (t >= 90) t = 0;
    let before = performance.now();
    const advance = (now) => {
      t = Math.min(90, t + (now - before) * 0.006);
      before = now;
      paint();
      if (t < 90) request = requestAnimationFrame(advance);
      else stop();
    };
    playState(true);
    request = requestAnimationFrame(advance);
  }
  $('#play').onclick = () => (request ? stop() : play());
  $('#replay').onclick = () => {
    jump(0);
    play();
  };
  $('#position').oninput = (e) => jump(e.target.value);
  $$('[data-pick]').forEach((b) => (b.onclick = () => select(+b.dataset.pick)));
  select(0);
  return () => {
    stop();
    ro.disconnect();
  };
}

function csv(trace) {
  const labels = trace.config.model_info.labels;
  const heading = [
    'run',
    'variant',
    'strategy',
    'first_visible_s',
    'first_crop_s',
    'first_correct_s',
    'miss',
    'timeout',
    'false_alerts',
    'frame',
    'captured_s',
    'available_s',
    'alert_s',
    'alert_label',
    'streak',
    'frame_pct',
    'crop_pct',
    ...labels,
  ];
  const rows = trace.flights.flatMap((f) =>
    f.events
      .filter((e) => e.kind === 'capture')
      .map((e) => {
        const m = f.metrics,
          o = f.events.find((a) => a.kind === 'observation' && a.capture_t === e.t);
        return [
          trace.id,
          trace.config.variant,
          f.strategy,
          m.first_visible_s,
          m.first_crop_s,
          m.first_correct_s,
          m.miss,
          m.timeout,
          m.false_alerts,
          e.frame_id,
          e.t,
          o?.t,
          o?.alert?.t,
          o?.alert?.label,
          o?.streak,
          e.original_pct,
          e.crop_pct,
          ...labels.map((k) => o?.scores[k]),
        ];
      }),
  );
  return [heading, ...rows].map((r) => r.join(',')).join('\n');
}
