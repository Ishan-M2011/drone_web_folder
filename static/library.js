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
  credits,
  inspect,
  bars,
  stamp,
  history,
} from './ui.js';
import { playerView, player } from './player.js';
const order = ['flooded_areas', 'fire', 'collapsed_building', 'traffic_incident', 'normal'];
export async function library(scope, catalog, chosen) {
  const id = order.includes(chosen) ? chosen : order[0];
  const c = catalog.clips.find((x) => x.id === id);
  const wallStart = performance.now();
  const trace = await api('/api/demo/' + id);
  const fetch_ms = performance.now() - wallStart;
  if (!scope.active()) return;
  const rows = trace.samples,
    measurements = [];
  main.innerHTML =
    header(
      'Recorded flight &nbsp; / &nbsp; ' +
        String(order.indexOf(id) + 1).padStart(2, '0') +
        ' of 05',
      esc(c.title),
      `<p class="location">${icon('pin', 16)} ${esc(c.location)} <span>·</span> ${esc(c.date)}</p>`,
      '<button class="outline quick" id="choose">Choose flight ↓</button>' + downloadBtn,
    ) +
    `<div class="layout">
 <div class="movie">${playerView(c)}<div class="under"><span>Known scene &nbsp; <b>${pretty(c.id)}</b></span><span>Precomputed · 1 sample/s</span></div></div>
 <aside class="paper model">
 <div class="row"><h2>Model output</h2><span class="tag">224 × 224 RGB</span></div>
 <div class="prediction"><button id="inspect" aria-label="Inspect model input" title="Compare original and exact crop"><img id="input" alt="Exact 224 by 224 model crop">${icon('expand', 16)}</button>
 <div><small id="predictionTitle">Top prediction</small>
 <strong id="winner" data-key="">Pending</strong><p id="arrival"></p></div></div>
 <div id="scores"></div>
 <div class="row verdict"><span id="episode"></span><span id="total"></span></div>
 </aside>
 </div>
 <section class="chooser"><div class="row"><h2>Choose a flight</h2><span class="sub">Five real drone recordings</span></div>
 <div class="choices">${order
   .map((key) => {
     const clip = catalog.clips.find((x) => x.id === key);
     return `<a href="#library/${key}" data-clip="${key}" class="choice" ${key === id ? 'aria-current="true"' : ''}>
 <div><img alt="" src="/poster/${key}.jpg"><span>${clip.duration_s.toFixed(0)}s</span>${key === id ? '<i>' + icon('check', 15) + '</i>' : ''}</div>
 <b>${pretty(key)}</b></a>`;
   })
   .join('')}</div></section>
 <div class="layout low"><section class="paper"><div class="row"><h2>Alert history</h2><span class="sub">Delivery time</span></div>
 <div id="alerts"></div><p>Two consecutive samples must agree on an emergency at 75% or higher. A normal prediction resets the count.</p>
 <p id="status" role="status"></p></section>
 <section class="paper notes"><h2>Flight source</h2>${credits(c)}</section></div>
 <details><summary>Reproduction &amp; timing</summary><p>CPU predictions were computed at build time with the verified ONNX file. The display holds the latest delivered sample, captured 0.25 s before score delivery. Select the crop to inspect its source. The guide shows the region sampled, never an incident location.</p>
 <p class="mono">Clip SHA-256 &nbsp; ${c.sha256}<br>ONNX SHA-256 &nbsp; ${trace.model.sha256}</p>
 <p id="performance"></p><button id="csv" class="outline">${icon('export')}Observations CSV</button></details>`;
  $('#choose').onclick = () => {
    $('.chooser').scrollIntoView({ block: 'center' });
    $('.choice[aria-current]').focus({ preventScroll: true });
  };
  let last = '',
    visible = [],
    current,
    previousAlert = -1;
  const path = (s, k) => `/frames/${id}/${s.frame}/${k}.png`;
  const tick = (t, v, meta) => {
    const delivered = rows.findLast((s) => s.delivered && s.available_s <= t + 1e-7);
    const sample = delivered ?? rows[0];
    const key = String(delivered?.frame ?? -1) + (t >= c.duration_s ? 'end' : '');
    if (last === key) return;
    last = key;
    current = sample;
    const load = performance.now();
    const image = $('#input');
    image.style.visibility = 'hidden';
    image.src = path(sample, 'crop');
    image
      .decode()
      .then(() => {
        if (!scope.active() || last !== key) return;
        image.style.visibility = '';
        if (rows[rows.indexOf(sample) + 1]) {
          const preload = new Image();
          preload.src = path(rows[rows.indexOf(sample) + 1], 'crop');
        }
        requestAnimationFrame(() => {
          if (!scope.active() || last !== key) return;
          const elapsed = performance.now() - load;
          measurements.push({
            frame: sample.frame,
            display_position_s: t,
            available_s: delivered?.available_s ?? null,
            ui_to_paint_ms: elapsed,
            media_callback_lag_ms: meta ? load - meta.expectedDisplayTime : null,
          });
          $('#performance').textContent =
            `Build processing ${trace.wall_processing_ms.toFixed(1)} ms · trace load ${fetch_ms.toFixed(1)} ms · latest crop ready for paint ${elapsed.toFixed(1)} ms. Wall times are separate from the video clock.`;
        });
      })
      .catch(() => {
        if (scope.active() && last === key)
          $('#status').textContent = 'Could not load the model crop.';
      });
    const win = $('#winner');
    win.textContent = delivered ? pretty(delivered.winner) : 'Pending';
    win.dataset.key = delivered?.winner || '';
    $('#arrival').innerHTML =
      `Capture · ${stamp(sample.capture_s)}<br>${delivered ? 'Delivered ' + stamp(delivered.available_s) : 'Scores at 0.25 s'}`;
    $('#scores').innerHTML = bars(delivered?.scores);
    $('#episode').textContent =
      delivered?.streak >= 2 ? 'Confirmed' : `${delivered?.streak || 0} / 2 confirmations`;
    visible = trace.alerts.filter((a) => a.delivered_s <= t + 1e-7);
    $('#total').textContent = visible.length + ' alert' + (visible.length === 1 ? '' : 's');
    const recent = visible.at(-1);
    $('#banner').hidden = !recent || t - recent.delivered_s >= 2;
    $('#banner').textContent = recent
      ? `Confirmed · ${pretty(recent.label)} · ${stamp(recent.delivered_s)}`
      : '';
    if (previousAlert !== visible.length) {
      previousAlert = visible.length;
      $('#alerts').innerHTML = history(visible);
      $$('[data-alert]').forEach(
        (b) =>
          (b.onclick = () => {
            v.pause();
            control.seek(visible[b.dataset.alert].delivered_s);
          }),
      );
    }
    if (t >= c.duration_s - 0.001)
      $('#status').textContent = visible.length
        ? 'Flight complete. Compare the alert labels with the known scene.'
        : 'Flight complete. No emergency alert was confirmed.';
    else $('#status').textContent = '';
  };
  const control = player(c, tick, scope);
  $('#inspect').onclick = () => {
    control.v.pause();
    const s = current,
      ready = s.available_s <= control.v.currentTime + 1e-7;
    inspect(
      path(s, 'full'),
      path(s, 'crop'),
      s.capture_s,
      ready ? s.available_s : null,
      ready ? s.scores : null,
      'Frame ' + s.frame,
    );
  };
  $('#export').onclick = () =>
    download(id + '.json', { ...trace, wall_clock: { fetch_ms, measurements } });
  $('#csv').onclick = () => {
    const labels = trace.model.labels;
    download(
      id + '.csv',
      [
        [
          'frame',
          'capture_s',
          'available_s',
          'alert_delivery_s',
          'alert',
          'winner',
          'streak',
          ...labels,
          'processing_ms',
          'forward_ms',
        ],
        ...rows.map((s) => [
          s.frame,
          s.capture_s,
          s.available_s,
          s.alert?.delivered_s,
          s.alert?.label,
          s.winner,
          s.streak,
          ...labels.map((k) => s.scores[k]),
          s.processing_ms,
          s.forward_ms,
        ]),
      ]
        .map((a) => a.join(','))
        .join('\n'),
    );
  };
}
