import { $, $$, main, esc, api, header, icon, download, credits, stamp } from './ui.js';
import { player, playerView } from './player.js';

const modes = ['original', 'crop'];
const label = { original: 'Original frame', crop: 'Model crop' };
export async function review(scope, requested) {
  const spec = await api('/api/study');
  if (!scope.active()) return;
  const storage = 'aider-blind-' + spec.protocol_sha256;
  let session = JSON.parse(localStorage.getItem(storage) || 'null') || {
    marks: Object.fromEntries(spec.clips.map((c) => [c.id, {}])),
    wall: [],
    locked: false,
  };
  const save = () => localStorage.setItem(storage, JSON.stringify(session));
  const clip = spec.clips.find((c) => c.id === requested) || spec.clips[0];
  const marks = session.marks[clip.id];
  let frame = 0,
    ready = false,
    serial = 0,
    timer,
    trial;
  const time = (i) => `${(i / clip.fps).toFixed(3)} s`;
  const done = (r) => Array.isArray(r) && r.every((a) => a[1] != null);
  const complete = () => Object.values(session.marks).every((m) => modes.every((k) => done(m[k])));
  const submission = () => ({
    protocol_sha256: spec.protocol_sha256,
    annotations: session.marks,
    reviewed_blind: session.locked,
    annotation_source: 'blinded human visual review',
  });
  main.innerHTML =
    header(
      'Held-out flood experiment',
      'Blind review',
      '<p>Independent review · Results stay hidden. Progress stays in this browser.</p>',
    ) +
    `<div class="paper directions"><b>Look for water over usually dry land, roads or buildings.</b>
 Ordinary rivers, reflections and damp surfaces alone do not count. Play each clip to the end. Pause and step to the first clear frame in each view, then mark the last visible frame. Repeat if it disappears and returns. Choose “Never visible” only after checking the full clip. The study used <b>blinded AI visual review</b>. Opening its results reveals predictions and ends blinding for a new reviewer. <a id="viewResults" href="#results">Reveal AI study results ↗</a></div>
 <div class="row reviewhead"><div class="tabs">${spec.clips.map((c, i) => `<a href="#review/${c.id}" aria-pressed="${c.id === clip.id}" id="tab-${c.id}">Flight ${i + 1} <span></span></a>`).join('')}</div>
 <span class="sub">Scores and alerts hidden</span></div>
 <div class="reviewgrid"><div>
 ${playerView(clip, true)}
 <div class="under"><button class="outline" id="back">${icon('back')}1 frame</button>
 <strong class="mono" id="frame"></strong>
 <button class="outline" id="forward">1 frame${icon('next')}</button></div>
 <section class="paper markers" id="marker-original"></section>
 </div><aside>
 <div class="paper preview"><div class="row"><h2>224 × 224 crop</h2><span class="sub" id="mode"></span></div>
 <div class="square"><canvas width="224" height="224"></canvas><img id="blind" hidden alt="Verified exact center crop for the paused frame"></div>
 <p id="status" role="status"></p></div>
 <section class="paper markers" id="marker-crop"></section></aside></div>
 <section class="paper submit"><h2>Finish the review</h2>
 <label>Annotation source <select id="reviewSource">
 <option value="human">blinded human visual review · new marks</option>
 <option value="ai">blinded AI visual review · locked study</option></select></label>
 <div id="aiReview" hidden><p>The AI review is already locked. Opening the original report reveals the predictions and ends blinding for this study. Your own intervals stay separate.</p>
 <a class="outline" href="/api/study/marks" download="blinded-ai-review.json">Save locked AI marks</a>
 <a class="primary" href="#results">Reveal AI study results</a></div>
 <div id="humanReview"><p id="progress"></p><label><input id="confirm" type="checkbox"> I reviewed both complete flights without using predictions. Save as blinded human visual review.</label>
 <div class="actions"><button id="lock" class="primary">Lock marks &amp; score</button>
 <button class="outline" id="export">Save marks</button></div><p id="reason" role="status"></p></div></section>
 <div id="report"></div>
 <details><summary>Frozen protocol &amp; attribution</summary>
 <p class="mono">${spec.protocol_sha256}</p>
 <p>The excerpts are credited in Methods. Visit that section after review to avoid revealing event names. The appearance of U.S. Department of Defense visual information does not imply or constitute DoD endorsement.</p></details>`;
  const canvas = $('canvas'),
    ctx = canvas.getContext('2d'),
    image = $('#blind'),
    original = $('#pausedSource');
  $('.bigPlay').hidden = true;
  const status = (message) => ($('#status').textContent = message);
  function refresh() {
    for (const [i, c] of spec.clips.entries()) {
      const n = modes.filter((k) => done(session.marks[c.id][k])).length;
      $('#tab-' + c.id + ' span').textContent = n + '/2';
    }
    for (const k of modes) {
      const r = marks[k],
        open = r?.at(-1)?.[1] === null;
      $('#marker-' + k).innerHTML =
        `<div class="row"><h3>${label[k]}</h3><span class="sub">${done(r) ? 'Marked' : open ? 'Set end' : 'Unmarked'}</span></div>
   <p>${r == null ? 'No visibility marks yet.' : !r.length ? 'Never visible' : r.map(([a, b]) => time(a) + ' – ' + (b == null ? '…' : time(b))).join(' · ')}</p>
   <div class="actions">
   <button class="outline" data-key="${k}" data-mark="now">${open ? 'Mark last frame' : r?.length ? 'Mark next start' : 'Mark first frame'}</button>
   ${open ? `<button class="outline" data-key="${k}" data-mark="end">Through end</button>` : ''}
   ${r == null ? `<button class="outline" data-key="${k}" data-mark="never">Never visible</button>` : `<button class="link" data-key="${k}" data-mark="undo">Undo</button>`}</div>`;
    }
    $$('[data-mark]').forEach((b) => {
      b.disabled = session.locked;
      b.onclick = () => mark(b.dataset.key, b.dataset.mark);
    });
    $('#lock').disabled = !complete() || !$('#confirm').checked;
    $('#export').disabled = !session.locked;
    $('#progress').textContent = session.locked
      ? 'Marks locked for this protocol.'
      : complete()
        ? 'All four views marked. Review your intervals before locking.'
        : 'Complete original and crop marks for both flights.';
    if (session.locked) {
      $('#confirm').checked = true;
      $('#confirm').disabled = true;
      $('#lock').disabled = false;
      $('#lock').textContent = 'Retrieve results';
    }
  }
  function mark(k, action) {
    if (session.locked) return;
    if (!ready || !trial.v.paused) {
      trial.v.pause();
      status('Wait for the exact paused crop, then confirm your mark.');
      return;
    }
    const r = marks[k],
      end = r?.at(-1);
    if (action === 'never') marks[k] = [];
    else if (action === 'undo') {
      if (!r.length) delete marks[k];
      else if (end[1] != null) end[1] = null;
      else {
        r.pop();
        if (!r.length) delete marks[k];
      }
    } else if (end?.[1] === null) {
      const b = action === 'end' ? clip.frames - 1 : frame;
      if (b < end[0]) return status('Choose an end frame at or after the start.');
      end[1] = b;
    } else {
      if (end && frame <= end[1])
        return status('Choose a frame after the previous interval or undo.');
      (marks[k] ??= []).push([frame, null]);
    }
    status('Saved on this device.');
    save();
    refresh();
  }
  function tick(t, v) {
    frame = Math.min(clip.frames - 1, Math.floor(t * clip.fps + 1e-5));
    $('#frame').textContent = `#${frame} · ${time(frame)}`;
    const seq = ++serial;
    clearTimeout(timer);
    ready = false;
    original.hidden = true;
    image.hidden = true;
    canvas.hidden = false;
    if (!v.paused || v.seeking) {
      $('#mode').textContent = 'Preview';
      canvas.hidden = false;
      image.hidden = true;
      const [x, y, w, h] = clip.crop_fraction;
      if (v.readyState >= 2)
        ctx.drawImage(
          v,
          x * clip.width,
          y * clip.height,
          w * clip.width,
          h * clip.height,
          0,
          0,
          224,
          224,
        );
      status('Pause to verify the exact crop and mark.');
      return;
    }
    status('Loading the exact model input…');
    $('#mode').textContent = 'Checking';
    timer = setTimeout(async () => {
      const start = performance.now(),
        i = frame;
      image.src = `/frames/${clip.id}/${i}/crop.png`;
      try {
        original.src = `/frames/${clip.id}/${i}/full.png`;
        await Promise.all([image.decode(), original.decode()]);
      } catch {
        if (seq === serial && scope.active()) status('Crop unavailable. Step to reload.');
        return;
      }
      if (seq !== serial || !scope.active()) return;
      image.hidden = false;
      original.hidden = false;
      canvas.hidden = true;
      ready = true;
      $('#mode').textContent = 'Exact · #' + i;
      status('Frame ready for marking.');
      requestAnimationFrame(() => {
        if (scope.active() && seq === serial && !session.locked) {
          session.wall.push({
            flight: clip.id,
            frame: i,
            crop_ready_for_paint_ms: performance.now() - start,
          });
          save();
        }
      });
    }, 60);
  }
  trial = player(clip, tick, scope);
  scope.onExit(() => clearTimeout(timer));
  function step(delta) {
    trial.v.pause();
    const dest = Math.min(clip.frames - 1, Math.max(0, frame + delta));
    trial.seek((dest + 0.05) / clip.fps);
  }
  $('#back').onclick = () => step(-1);
  $('#forward').onclick = () => step(1);
  // Only the sealed study has the authenticated AI review. Never relabel manual edits.
  $('#reviewSource').onchange = () => {
    const ai = $('#reviewSource').value === 'ai';
    $('#aiReview').hidden = !ai;
    $('#humanReview').hidden = ai;
    $('#report').hidden = ai;
  };
  $('#confirm').onchange = refresh;
  $('#export').onclick = () => download('blind-review.json', submission());
  $('#lock').onclick = async () => {
    if (!complete() || !$('#confirm').checked) return;
    trial.v.pause();
    session.locked = true;
    save();
    refresh();
    $('#lock').disabled = true;
    $('#reason').textContent = 'Marks locked. Scoring both flights on CPU…';
    const started = performance.now();
    try {
      const data = await api('/api/study/score', submission());
      if (!scope.active()) return;
      data.wall_clock = { review_display: session.wall, request_ms: performance.now() - started };
      const s = data.results;
      $('#report').innerHTML =
        `<section class="paper results"><div class="row"><h2>Reviewed flights · ${esc(data.annotation_source)}</h2><button class="outline" id="studyExport">Export results</button></div>
      <p>${s.evaluated_flights} flights · ${s.confirmed_alerts} confirmed alerts · ${s.correctly_alerted_flights}/${s.flood_flights} flood flights with a correct alert · ${s.misses} missed. Of the misses, ${s.never_in_crop_misses} never appeared in the crop and ${s.visible_crop_misses} did.</p>
      <p>${s.normal_false_alerts} false alerts in ${s.normal_minutes.toFixed(3)} normal minutes · ${s.normal_false_alerts_per_minute.toFixed(3)} per minute.</p>
      <div class="scroll"><table><thead><tr><th>Flight</th><th>A · Source</th><th>B · Crop</th><th>C · Correct</th><th>B−A</th><th>C−B</th><th>C−A</th></tr></thead><tbody>
      ${s.flights.map((f, i) => `<tr><td>${i + 1} · ${esc(f.label)}</td>${[f.A, f.B, f.C, f.crop_delay_s, f.confirmation_delay_s, f.total_delay_s].map((x) => `<td>${stamp(x)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
      ${data.traces.map((tr) => credits(tr.clip) + tr.alerts.map((a) => `<p>${stamp(a.delivered_s)} · ${esc(a.label)} · ${a.correct ? 'Correct' : a.early ? 'Early' : a.wrong_class ? 'Wrong class' : 'False alert'}</p>`).join('')).join('')}</section>`;
      $('#studyExport').onclick = () => download('study-results.json', data);
      $('#reason').textContent =
        'Review complete. The JSON includes every sample and wall-clock measurement.';
      $('#report').scrollIntoView();
    } catch (e) {
      if (scope.active()) {
        $('#reason').textContent = String(e);
        $('#lock').disabled = false;
      }
    }
  };
  refresh();
}
