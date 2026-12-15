import { pctScore } from './common.js';
import { $, $$, dialog, main, header, api, esc, pretty, credits, download } from './ui.js';

const interval = (i) =>
  `#${i.first_frame}–${i.last_frame} · ${i.first_s.toFixed(3)}–${i.last_s.toFixed(3)} s`;
const stamp = (t) => (t == null ? '—' : t.toFixed(3) + ' s');
const verdict = (a) =>
  !a
    ? '—'
    : a.correct
      ? 'Correct'
      : [
          a.early && 'Early',
          a.wrong_class && 'Wrong class',
          a.source_uncertain && 'Uncertain source',
        ]
          .filter(Boolean)
          .join(' · ') || 'False alert';
const csv = (rows) =>
  [Object.keys(rows[0]), ...rows.map((r) => Object.values(r))]
    .map((row) =>
      row
        .map((v) => {
          const s = String(v ?? '');
          return /[",\n\r]/.test(s) ? '"' + s.replaceAll('"', '""') + '"' : s;
        })
        .join(','),
    )
    .join('\r\n') + '\r\n';

function observations(data) {
  return data.traces.flatMap((t) =>
    t.samples.map((s) => ({
      annotation_source: data.annotation_source,
      review_sha256: data.review_sha256,
      flight: t.clip.id,
      known_label: t.clip.label,
      frame: s.frame,
      pts: s.pts,
      time_base: s.time_base,
      capture_s: s.capture_s,
      available_s: s.available_s,
      delivered_s: s.alert?.delivered_s,
      original_visibility: s.original_visibility,
      crop_visibility: s.crop_visibility,
      winner: s.winner,
      streak: s.streak,
      alert: s.alert?.label,
      correct: s.alert?.correct,
      early: s.alert?.early,
      wrong_class: s.alert?.wrong_class,
      ...s.scores,
      processing_ms: s.processing_ms,
      forward_ms: s.forward_ms,
      crop_rgb_sha256: s.crop_rgb_sha256,
    })),
  );
}

function inspectFrame(f, clip, index) {
  const state = (mode) => {
    const inside = (x) => x.first_frame <= index && index <= x.last_frame;
    if (f[mode + '_intervals'].some(inside)) return 'Visible';
    if (f.uncertain_intervals[mode]?.some(inside)) return 'Uncertain';
    return 'Absent';
  };
  const path = '/frames/' + clip.id + '/' + index + '/';
  const content = `<div class="frameEvidence">
  <small>Locked visibility marks</small><h2>Frame #${index} · ${stamp(index / clip.fps)}</h2>
  <div class="inspect"><figure><img id="evidenceFull" src="${path}full.png" alt="Decoded original"><figcaption>Original · ${state('original')}</figcaption></figure>
  <figure><img id="evidenceCrop" src="${path}crop.png" alt="Exact 224 by 224 crop"><figcaption>Crop · ${state('crop')}</figcaption></figure></div>
  <div class="actions"><button id="prevFrame" class="outline" ${index === 0 ? 'disabled' : ''}>Previous frame</button>
  <button id="nextFrame" class="outline" ${index === clip.frames - 1 ? 'disabled' : ''}>Next frame</button>
  <a href="${path}full.png" target="_blank" rel="noopener">Native PNG ↗</a></div></div>`;
  if ($('dialog').open) $('dialog article').innerHTML = content;
  else dialog(content);
  $('#prevFrame').onclick = () => inspectFrame(f, clip, index - 1);
  $('#nextFrame').onclick = () => inspectFrame(f, clip, index + 1);
}

function visibility(data, f, mode) {
  const evidence = data.review.seal.evidence[f.id][mode];
  const seen = f[mode + '_intervals'];
  const unsure = f.uncertain_intervals[mode] || [];
  return `<article>
  <h3>${mode === 'crop' ? '224 × 224 crop' : 'Original frame'}</h3>
  <p><b>${seen.length ? seen.map(interval).join('<br>') : esc(f[mode + '_status'])}</b></p>
  <p>${esc(evidence.rationale)}</p>
  ${[...seen, ...unsure].map((x) => `<div class="actions studyActions">${[...new Set([x.first_frame, x.last_frame])].map((n) => `<button type="button" class="outline" data-clip-id="${f.id}" data-inspect="${n}">Inspect #${n}</button>`).join('')}</div>`).join('')}
  ${unsure.length ? `<p><b>Uncertain</b> · ${unsure.map(interval).join(', ')}<br>${esc(evidence.uncertainty_reason)}</p>` : ''}
  <details><summary>Frame checks</summary><p>${evidence.frames_reviewed} frames reviewed. ${esc(evidence.native_checks)}</p></details>
  </article>`;
}

function flight(data, f, i) {
  const tr = data.traces[i];
  const rows = tr.samples
    .map(
      (s) => `<tr>
    <td><button class="link" data-clip-id="${f.id}" data-inspect="${s.frame}">#${s.frame}</button></td><td>${stamp(s.capture_s)}</td><td>${stamp(s.available_s)}</td>
    <td>${esc(s.original_visibility)}</td><td>${esc(s.crop_visibility)}</td>
    <td>${esc(pretty(s.winner))}</td><td>${pctScore(s.scores.flooded_areas)}</td>
    <td>${s.streak}</td><td>${stamp(s.alert?.delivered_s)}</td>
    <td>${verdict(s.alert)}</td></tr>`,
    )
    .join('');
  return `<section class="paper results">
    <div class="row"><h2>Flight ${i + 1} · ${esc(tr.clip.title)}</h2><span class="sub">${tr.clip.duration_s} s · ${tr.samples.length} samples</span></div>
    <p>Known scene · ${esc(pretty(f.label))} &nbsp; / &nbsp; ${f.miss ? 'Missed flood' : f.C != null ? 'Correct alert at ' + stamp(f.C) : 'Control'} · ${f.alert_count} confirmed alert${f.alert_count === 1 ? '' : 's'}</p>
    <div class="examples">${visibility(data, f, 'original')}${visibility(data, f, 'crop')}</div>
    ${tr.alerts.map((a) => `<p><b>${esc(pretty(a.label))} · ${verdict(a)}</b> · captured at ${stamp(a.capture_s)} · delivered at ${stamp(a.delivered_s)}</p>`).join('')}
    <details class="observations"><summary>Inspect all ${tr.samples.length} samples</summary>
    <div class="scroll"><table><thead><tr><th>Frame</th><th>Capture</th><th>Scores ready</th><th>Original</th><th>Crop</th><th>Winner</th><th>Flood score</th><th>Streak</th><th>Alert</th><th>Outcome</th></tr></thead><tbody>${rows}</tbody></table></div>
    <p>Decoding and processing took ${tr.wall_processing_ms.toFixed(1)} ms. The samples CSV includes every class score.</p></details>
    <details><summary>Source and independence</summary>${credits(tr.clip)}<p>${esc(tr.clip.independence)}</p></details>
  </section>`;
}

export async function results(scope) {
  const start = performance.now();
  const data = await api('/api/study/results');
  if (!scope.active()) return;
  const fetched = performance.now();
  const s = data.results;
  main.innerHTML =
    header(
      'Held-out experiment',
      'Flood recognition',
      `<p>Annotation source · <b id="reviewType">${esc(data.annotation_source)}</b></p>`,
    ) +
    `<section class="paper results">
    <div class="row"><h2>Two recorded flights</h2><span class="tag">Locked review</span></div>
    <div class="facts">
    <div><small>Flood flights alerted</small><strong>${s.correctly_alerted_flights} / ${s.flood_flights}</strong>${s.misses} missed</div>
    <div><small>Confirmed alerts</small><strong>${s.confirmed_alerts}</strong>${s.correct_alerts} correct</div>
    <div><small>Control false alerts</small><strong>${s.normal_false_alerts}</strong>${s.normal_minutes.toFixed(2)} min of normal footage</div>
    <div><small>False alerts / minute</small><strong>${s.normal_false_alerts_per_minute.toFixed(2)}</strong>Control flight only</div></div>
    <div class="scroll"><table id="timings"><thead><tr><th>Flight</th><th>A · Source</th><th>B · Crop</th><th>C · Alert delivered</th><th>B−A</th><th>C−B</th><th>C−A</th></tr></thead>
    <tbody>${s.flights.map((f, i) => `<tr><td>${i + 1} · ${esc(pretty(f.label))}</td>${[f.A, f.B, f.C, f.crop_delay_s, f.confirmation_delay_s, f.total_delay_s].map((v) => `<td>${stamp(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
    <p>A and B are first clear visibility in each excerpt. C requires a confirmed flood alert whose confirming capture was visibly flooded in the original. A dash means the event or delay is undefined. Zero means visible at the start.</p>
    <p>Missed flights by crop visibility · ${s.visible_crop_misses} visible · ${s.never_in_crop_misses} never visible · ${s.uncertain_crop_misses} uncertain.</p>
    <p>Each view was judged independently before scoring. These two excerpts cannot establish population accuracy. The marks have no independent human validation.</p>
    <div class="actions studyActions">
    <button id="studyExport" class="primary" disabled>Export results</button>
    <button id="saveReview" class="outline">Locked marks</button>
    <button id="studyCsv" class="outline">Samples CSV</button></div>
    </section>
    ${s.flights.map((f, i) => flight(data, f, i)).join('')}
    <section class="paper results">
    <h2>Timing and provenance</h2>
    <p>Frame times are excerpt PTS at 24 fps. Frame ranges include both endpoints. The last frame occurs at 59.958 s. Each 60 s flight contributes its full duration. Scores arrive 0.25 s after capture, with one capture per second and two consecutive matching predictions at 75% or above required for confirmation.</p>
    <p>Marks locked at ${esc(data.locked_utc)}<br>Scoring began at ${esc(data.scoring_started_utc)}</p>
    <p class="mono">Review SHA-256 · ${esc(data.review_sha256)}</p>
    <p id="perf"></p></section>`;
  $$('[data-inspect]').forEach((btn) => {
    const i = s.flights.findIndex((f) => f.id === btn.dataset.clipId);
    btn.onclick = () =>
      inspectFrame(s.flights[i], data.traces[i].clip, Number(btn.dataset.inspect));
  });
  $('#studyCsv').onclick = () => download('study-samples.csv', csv(observations(data)));
  $('#saveReview').onclick = async () => {
    const response = await fetch('/api/study/marks');
    if (!scope.active()) return;
    if (!response.ok) throw new Error('Locked marks unavailable');
    download('blind-review.json', await response.text());
  };
  requestAnimationFrame(() =>
    requestAnimationFrame(() => {
      if (!scope.active()) return;
      data.wall_clock = {
        fetch_and_parse_ms: fetched - start,
        ready_for_display_ms: performance.now() - fetched,
      };
      $('#perf').textContent =
        `Scoring took ${data.scoring_wall_ms.toFixed(1)} ms. This page loaded the saved result in ${data.wall_clock.fetch_and_parse_ms.toFixed(1)} ms and took ${data.wall_clock.ready_for_display_ms.toFixed(1)} ms to reach the next display cycle. These times have no effect on the video clock.`;
      $('#studyExport').disabled = false;
      $('#studyExport').onclick = () => download('study-results.json', data);
    }),
  );
}
