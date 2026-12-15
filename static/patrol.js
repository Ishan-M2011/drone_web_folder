import {
  $,
  $$,
  main,
  api,
  esc,
  pretty,
  header,
  stamp,
  num,
  download,
  credits,
  bars,
  icon,
  clock,
} from './ui.js';
import { player, playerView } from './player.js';
const showWindows = (spans) =>
  spans.map(([a, b]) => stamp(a / 24) + ' – ' + stamp(b / 24)).join(', ') || 'None';
const pct = (p) => num(p * 100, 1) + '%';
export async function patrol(scope, id) {
  const idx = await api('/api/v2/data/patrol-index.json');
  if (!scope.active()) return;
  const sets = [...idx.order.slice(0, 4).map((k) => [k]), idx.composite];
  const selection =
    Number(id) >= 1 && Number(id) <= 5 && Number.isInteger(+id) ? Number(id) - 1 : 0;
  const seq = sets[selection],
    mixed = seq.length > 1;
  const exits = [];
  let generation = 0,
    speed = 1,
    finished = false,
    results = null;
  const clear = () => {
    generation++;
    exits.splice(0).forEach((fn) => fn());
  };
  scope.onExit(clear);
  main.innerHTML =
    header(
      'Recorded footage · fixed pilot path',
      'Continuous drone patrol',
      'Watch each original view beside the latest delivered model crop. All predictions are precomputed. Reference marks appear at the end.',
      '<a class="outline" href="#library">Original library ↗</a>',
    ) +
    `<div class="patrol-tabs tabs">${sets.map((ids, i) => `<a href="#patrol/${i + 1}" aria-pressed="${i === selection}">${i === 4 ? 'Composite' : 'Flight ' + (i + 1)} · ${clock(ids.reduce((t, k) => t + idx.flights[k].duration_s, 0)).slice(0, 5)}</a>`).join('')}</div>
 <section class="paper row block"><div><small>${mixed ? 'Composite · seven separate recordings' : 'Single recording · one uninterrupted shot'}</small><p id="edit"></p></div>
 <div class="actions"><select id="speed" aria-label="Playback rate">${[1, 2, 4, 8].map((v) => `<option value="${v}">${v}× speed</option>`).join('')}</select>
 <button class="outline" id="finish">Skip to summary</button></div></section>
 <div id="patrolStage" class="block"></div><div id="disclosure"></div>
 <details><summary>Sources and optional independent validation</summary><p>Source titles can reveal the scene. <a href="/api/v2/document/footage">Credits for new recordings ↗</a> · <a href="#methods">Library credits ↗</a></p>
 <p>For an independent check, export a blank human review template and inspect source and crop separately. Use zero-based frame numbers at 24 fps for inclusive intervals. This sidecar remains separate from the locked AI study. The <a href="#review">two-flight review form</a> also supports manual validation.</p>
 <button class="outline" id="template">Download blank validation template</button></details>`;
  $('#template').onclick = () =>
    download('independent-review.json', {
      annotation_source: 'human visual review · blank template',
      prior_annotation_source: idx.annotation_source,
      reviewed: false,
      fps: 24,
      channels: seq.flatMap((k) =>
        ['original', 'crop'].map((channel) => ({
          sha256: idx.flights[k].sha256,
          channel,
          events: [],
          fields: ['id', 'category', 'clear', 'uncertain', 'evidence'],
        })),
      ),
    });
  const display = async () => {
    if (!scope.active() || finished) return;
    finished = true;
    $('#finish').disabled = true;
    try {
      results = await api('/api/v2/data/patrol.json');
      if (!scope.active()) return;
      const flights = seq.map((k) => results.flights[k]),
        events = flights.flatMap((f) => f.events),
        alerts = flights.flatMap((f) => f.alerts),
        hits = events.filter((e) => e.alert != null);
      const normal = flights.reduce((t, f) => t + f.normal_seconds, 0) / 60,
        falseNormal = flights.reduce((t, f) => t + f.normal_false, 0);
      $('#disclosure').innerHTML =
        `<section class="paper block researchData"><div class="row"><div><small>${esc(results.annotation_source)}</small><h2>Patrol summary</h2></div><button class="outline" id="exportPatrol">Export this patrol</button></div>
   <div class="numbers"><div><small>Detected</small><strong>${hits.length} / ${events.length}</strong></div><div><small>Missed</small><strong>${events.length - hits.length}</strong></div><div><small>Within 30 s</small><strong>${hits.filter((v) => v.delay <= 30).length} / ${events.length}</strong></div><div><small>False alerts</small><strong>${alerts.filter((a) => a.status === 'false').length}</strong></div></div>
   <p>Normal exposure ${num(normal, 3)} min · ${normal ? num(falseNormal / normal, 3) + ' false alerts per minute' : 'No normal-rate estimate'}. Uncertain intervals do not establish normal footage. Each incident counts once, even if it leaves view and returns.</p>
   <p>These are AI judgments. Gradual scene changes make some frame boundaries approximate. A blank delay means no correct delivery. Time resets at each source edit.</p>
   <div class="tablebox"><table><thead><tr><th>Incident</th><th>First view</th><th>First crop</th><th>Prediction</th><th>Confirmed</th><th>Delivered</th><th>From view</th></tr></thead><tbody>${events.map((e) => `<tr><td>${esc(e.id)} · ${pretty(e.category)}</td>${[e.first, e.crop, e.prediction, e.confirmed, e.alert, e.delay].map((x) => `<td>${stamp(x)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
   ${flights
     .map(
       (
         f,
         i,
       ) => `<article class="block"><small>Source ${i + 1} · ${esc(f.spec.title)}</small><h2>${f.events.length ? f.events.map((e) => pretty(e.category) + ' · ' + (e.alert == null ? 'missed' : 'detected')).join(' / ') : f.uncertain ? 'Uncertain' : 'Normal control'}</h2>
   ${f.events.map((e) => `<p>Source ${showWindows(e.clear)} · Crop ${showWindows(e.crop_clear)} · Uncertain ${showWindows(e.uncertain)}</p><p>${esc(e.evidence)}</p>`).join('')}
   <p>${f.alerts.map((a) => pretty(a.label) + ' · ' + a.status + ' ' + stamp(a.delivered_s)).join(' / ') || 'No confirmed alerts.'}</p>
   ${results.agreement[seq[i]] ? `<p>Independent original-view agreement · ${pct(results.agreement[seq[i]].jaccard)} overlap of clear frame and category pairs.</p>` : ''}
   ${credits(f.spec)}<p>${esc(f.spec.disclaimer || '')}</p></article>`,
     )
     .join('')}
   <p class="block"><a href="/api/v2/data/blind-lock.json">All interval judgments, uncertainty and native frame checks ↗</a></p></section>`;
      $('#exportPatrol').onclick = () =>
        download('patrol-replay.json', {
          annotation_source: results.annotation_source,
          receipt: results.receipt,
          model: results.model,
          timing: results.timing,
          composite: mixed,
          segment_order: seq,
          flights,
        });
      $('#disclosure').scrollIntoView({ block: 'start' });
    } catch (e) {
      if (scope.active()) {
        finished = false;
        $('#finish').disabled = false;
        $('#status').textContent = e.message;
      }
    }
  };
  function mount(part, autoplay) {
    clear();
    const gen = generation;
    const sub = {
      active: () => scope.active() && gen === generation,
      onExit: (f) => exits.push(f),
    };
    const k = seq[part],
      c = { ...idx.flights[k], extra: k.startsWith('P') };
    $('#edit').textContent = mixed
      ? `Edit ${part + 1} / ${seq.length} · Recording boundaries reset the clock and streak. This is an assembled sequence.`
      : selection === 0
        ? 'Apparent full flight. Public recording, processed at 24 fps.'
        : 'One selected shot. This is an excerpt, processed at 24 fps.';
    $('#patrolStage').innerHTML =
      `<div class="layout"><div class="movie">${playerView(c)}<div class="under"><span>Precomputed · 1 Hz</span><span>Playback PTS · 24 fps</span></div></div>
   <aside class="paper model"><div class="row"><h2>AIDER · scene scores</h2><span class="tag">224 × 224</span></div>
   <div class="prediction"><div class="patrol-square"><img id="input" alt="Exact model input"></div><div><small>Last delivered</small><strong id="winner">Pending</strong><p id="arrival"></p></div></div>
   <div id="scores"></div><div class="row verdict"><span id="episode"></span><span id="total"></span></div></aside></div>
   <section class="paper block"><div class="row"><h2>Observation timeline</h2><span class="sub" id="episodeTime"></span></div>
   <div class="trackline"></div><div class="legend"><span>Normal prediction</span><span>Potential emergency</span><span>Confirmed</span></div>
   <p id="status" role="status"></p><div id="log"></div></section>`;
    let previous, latest;
    function tick(t) {
      if (!sub.active()) return;
      const rows = c.samples.filter((v) => v.delivered && v.available_s <= t + 0.000001),
        s = rows.at(-1);
      const key = s?.frame ?? -1;
      if (key === previous) return;
      previous = key;
      const im = $('#input');
      im.style.visibility = 'hidden';
      im.src = c.extra
        ? '/api/v2/sample/' + k + '/' + (s?.frame ?? 0) + '.png'
        : '/frames/' + k + '/' + (s?.frame ?? 0) + '/crop.png';
      im.decode()
        .then(() => {
          if (sub.active() && previous === key) im.style.visibility = '';
        })
        .catch(() => {
          if (sub.active() && previous === key)
            $('#status').textContent = 'Crop unavailable. Seek to retry.';
        });
      $('#winner').textContent = s ? pretty(s.winner) : 'Pending';
      $('#arrival').textContent = s
        ? `Captured ${stamp(s.capture_s)} · ${num(s.processing_ms)} ms CPU`
        : 'Waiting for a score.';
      $('#scores').innerHTML = bars(s?.scores);
      $('#episode').textContent = `Confirmation ${Math.min(2, s?.streak || 0)} / 2`;
      const alerts = rows.filter((v) => v.alert);
      $('#total').textContent = alerts.length + (alerts.length === 1 ? ' alert' : ' alerts');
      $('#episodeTime').textContent = `${rows.length} / ${c.samples.length} observations`;
      $('.trackline').innerHTML = c.samples
        .map(
          (v, j) =>
            `<i title="${j} s" class="${j >= rows.length ? '' : v.alert ? 'confirmed' : v.winner === 'normal' ? 'ordinary' : 'possible'}"></i>`,
        )
        .join('');
      $('#log').innerHTML =
        alerts
          .map(
            (v) =>
              `<p>${stamp(v.available_s)} · ${pretty(v.winner)} · ${pct(v.scores[v.winner])} · Simulated delivery · Scene only</p>`,
          )
          .join('') || '<p>No confirmed alerts in this recording yet.</p>';
    }
    const control = player(c, tick, sub);
    control.v.playbackRate = speed;
    $('#speed').onchange = (e) => {
      speed = +e.target.value;
      control.v.playbackRate = speed;
    };
    $('#finish').onclick = () => {
      control.v.pause();
      display();
    };
    control.v.addEventListener('ended', () => {
      if (sub.active()) {
        if (part + 1 < seq.length) mount(part + 1, true);
        else display();
      }
    });
    if (autoplay) control.play();
  }
  mount(0, false);
}
