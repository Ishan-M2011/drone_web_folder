import {
  $,
  $$,
  main,
  api,
  header,
  esc,
  pretty,
  num,
  stamp,
  credits,
  download,
  bars,
} from './ui.js';
import { names } from './expedition.js';
const ink = ['#147488', '#c04c21', '#7660a2', '#dc9234', '#38934f'];
const pct = (x, n = 1) => (x == null ? '—' : num(x * 100, n) + '%');
const table = (cols, rows) =>
  `<div class="tablebox"><table><thead><tr>${cols.map((c) => `<th>${c}</th>`).join('')}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((x) => `<td>${x ?? '—'}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
const numbers = (items) =>
  `<div class="numbers">${items.map(([key, v]) => `<div><small>${key}</small><strong>${v}</strong></div>`).join('')}</div>`;
const panel = (title, body) => `<section class="paper"><h2>${title}</h2>${body}</section>`;
const data = (k) => api('/api/v2/data/' + k + '.json');
function plot(lines, xmax, ymax, xlabel, ylabel, display = (v) => pct(v, 0)) {
  const x = (v) => 56 + (v * 430) / xmax,
    y = (v) => 212 - (v * 177) / ymax;
  let svg = '';
  for (let i = 0; i <= 4; i++) {
    const at = y((ymax * i) / 4),
      a = x((xmax * i) / 4);
    svg += `<path stroke="#d9e4e2" d="M56 ${at} H486"/><text x="48" y="${at + 4}" text-anchor="end">${display((ymax * i) / 4)}</text><text x="${a}" y="232" text-anchor="middle">${Number(((xmax * i) / 4).toFixed(2))}</text>`;
  }
  const shown = lines
    .map(([label, pts], i) => {
      const points = pts.filter(([a, b]) => Number.isFinite(a) && Number.isFinite(b));
      return `<polyline fill="none" stroke="${ink[i]}" stroke-width="2.6" stroke-linejoin="round" points="${points.map(([a, b]) => x(a) + ',' + y(b)).join(' ')}"/>`;
    })
    .join('');
  return `<svg class="chart" viewBox="0 0 512 260" role="img" aria-label="${ylabel} by ${xlabel}"><text x="56" y="17">${ylabel}</text>${svg}${shown}<text x="275" y="254" text-anchor="middle">${xlabel}</text></svg><div class="keys">${lines.map(([k], i) => `<span class="route-name" style="--route:${ink[i]}">${k}</span>`).join('')}</div>`;
}
function comparison(d, g) {
  const rows = Object.entries(d[g]),
    ai = g === 'hazard',
    line = (i) => rows.map(([k, r]) => [names[k], r.timeline.map((p) => [p[0], p[i]])]);
  const delta = d[g].greedy.contrasts.grid;
  const ci = (v, f = num) => v.map((x) => f(x)).join(' to ');
  const comp = (r) => `${num(r.difference, 2)} [${ci(r.interval, (x) => num(x, 2))}]`;
  return `<section class="paper block"><small>${ai ? 'Incident-level recognition' : 'Victim-level visibility'} · 300 flights per row</small>
 <h2>${ai ? 'Did a correct alert arrive?' : 'Did the simulated victim become sufficiently visible?'}</h2>
 <p>${g === 'transfer' ? 'Placements follow November Seattle dispatch frequencies on a fictional map. This tests a deliberately matched risk pattern.' : ai ? 'Real AIDER predictions on the synthetic camera feed. Every miss stays in the denominator.' : 'One victim placed uniformly per deployment. Each of 100 deployment draws is repeated in three conditions.'}</p>
 ${table(
   [
     'Policy + A*',
     'Success',
     '95% interval',
     'In frame',
     'In crop',
     'Timeout',
     'Restricted mean',
     'Mean if found',
     'Median if found',
   ],
   rows.map(([a, v]) => [
     names[a],
     v.found + '/' + v.n + ' · ' + pct(v.rate),
     ci(v.interval, (x) => pct(x)),
     v.physical,
     v.crop,
     pct(v.timeout),
     stamp(v.rmst),
     stamp(v.conditional_mean),
     stamp(v.conditional_median),
   ]),
 )}
 <p class="block">The restricted mean counts time searched through the 90 s deadline. A miss has no detection time. Intervals are draw-level bootstrap estimates conditional on these layouts. A zero-width interval with no successes cannot establish a population probability of zero.</p>
 <p>Greedy minus fixed grid was <b>${num(delta.rmst.difference, 2)} s</b> (95% interval ${ci(delta.rmst.interval, (x) => num(x, 2))} s, paired sign test p = ${num(delta.rmst.sign_p, 3)}). Negative differences favor greedy.</p></section>
 <div class="twins block">${panel('Cumulative success', plot(line(2), 90, Math.max(0.1, Math.ceil(Math.max(...rows.map(([, r]) => r.rate)) * 10) / 10), 'Simulated seconds', 'Fraction of all flights'))}
 ${panel('Ground observed over time', plot(line(1), 90, 0.15, 'Simulated seconds', 'Fraction of map'))}</div>
 <section class="paper block"><h2>Success by strategy</h2>${rows.map(([k, r], i) => `<div class="successline"><b>${names[k]}</b><div><i style="background:${ink[i]};width:${r.rate * 100}%"></i></div><span>${pct(r.rate)}</span></div>`).join('')}<p>Each track runs from 0% to 100%. A missed search contributes zero to success.</p></section>
 <section class="paper block"><h2>Coverage and motion</h2>
 ${table(
   [
     'Policy',
     'Ground',
     'Crop',
     'Repeat exposure',
     'Waypoints',
     'Distance',
     'Finds/km',
     'First visible¹',
     'First crop¹',
   ],
   rows.map(([k, r]) => [
     names[k],
     pct(r.coverage),
     pct(r.crop_coverage),
     pct(r.repeat),
     num(r.waypoints),
     num(r.meters) + ' m',
     num(r.finds_per_km, 2),
     stamp(r.mean_physical),
     stamp(r.mean_crop),
   ]),
 )}
 <p>¹ Conditional on an observed view. Ground coverage counts unique surface samples in view after occlusion. Repeat exposure counts previously seen samples.</p></section>
 <div class="twins block">${panel(
   'Success by condition',
   table(
     ['Policy', 'Clear', 'Haze', 'Dusk'],
     rows.map(([k, r]) => [
       names[k],
       ...['clear', 'haze', 'dusk'].map((w) => pct(r.conditions[w].rate)),
     ]),
   ),
 )}
 ${panel(
   'Success by crowd level',
   table(
     ['Policy', '0', '1', '2'],
     rows.map(([k, r]) => [names[k], ...[0, 1, 2].map((w) => pct(r.crowd[w].rate))]),
   ),
 )}</div>
 <details><summary>Time distribution, paired effects and inference</summary>
 <p>Ten-second bins start at zero. Misses appear in their own column.</p>
 ${table(
   ['Policy', ...Array.from({ length: 9 }, (_, i) => i * 10 + '–' + (i + 1) * 10), 'Missed'],
   rows.map(([k, r]) => [names[k], ...r.bins, r.n - r.found]),
 )}
 ${table(
   ['Contrast', 'Δ restricted s [95%]', 'Sign p', 'Δ success [95%]', 'Coverage t(99)', 'Paired p'],
   rows.flatMap(([k, r]) =>
     Object.entries(r.contrasts).map(([other, d]) => [
       names[k] + ' − ' + names[other],
       comp(d.rmst),
       num(d.rmst.sign_p, 5),
       comp(d.rate),
       num(d.coverage.paired_t, 2),
       num(d.coverage.t_p, 5),
     ]),
   ),
 )}
 <p>Time is censored. Paired sign randomization uses 20,000 flips of deployment differences after averaging weather. A paired t-test is shown only for complete coverage differences passing the prespecified normality check. Intervals use 2,000 bootstrap draws within fixed layouts. Secondary comparisons are exploratory.</p></details>`;
}
export async function dashboard(scope) {
  const [d, probe, prior, alert] = await Promise.all([
    data('stats'),
    data('probes'),
    data('seattle'),
    api('/api/v2/notification'),
  ]);
  if (!scope.active()) return;
  const a = d.ai,
    f = d.frame,
    cur = f.curve,
    p = prior.validation['20'];
  const binary = (r) => [
    r.tp,
    r.tn,
    r.fp,
    r.fn,
    pct(r.accuracy, 2),
    pct(r.precision, 2),
    pct(r.recall, 2),
    pct(r.f1, 2),
    pct(r.fpr, 3),
  ];
  const cols = ['Unit', 'TP', 'TN', 'FP', 'FN', 'Accuracy', 'Precision', 'Recall', 'F1', 'FPR'];
  main.innerHTML =
    header(
      'Frozen evaluation · 20 × 20',
      'Research results',
      'Can uncertainty-guided search locate a simulated victim faster?',
      '<a class="outline" href="#tools">Download records ↗</a>',
    ) +
    `<div class="researchData">
 <section class="paper"><small>Primary finding</small><h2>No clear speed advantage for greedy search</h2>
 <p>Greedy reached sufficient visibility more often than fixed grid in this sample. The paired timing interval includes zero. Fixed grid spent 81% of captures approaching its southwest starting corner, a limitation of this implementation. MCTS matched greedy’s success count and had the lowest restricted mean among the three primary strategies.</p>
 ${numbers([
   ['Trials', num(d.total, 0)],
   ['Fixed grid', pct(d.uniform.grid.rate)],
   ['Bayesian greedy', pct(d.uniform.greedy.rate)],
   ['MCTS', pct(d.uniform.mcts.rate)],
   ['Correct AI alerts', a.flights.tp + ' / ' + (a.flights.tp + a.flights.fn)],
 ])}
 <p>The 85% emergency detection target was missed. All ${a.visible} physically visible hazard flights missed the 30-second alert target. There is no observed mean alert delay for this synthetic block.</p></section>
 <div class="tabs block" id="groups"><button data-group="uniform">Uniform placement</button><button data-group="transfer">Seattle transfer</button><button data-group="hazard">End-to-end AI</button></div><div id="compareStats"></div>
 <section class="paper block"><small>Separate recognition experiment</small><h2>Classification and alert errors</h2>
 <p>Flight success requires a correct alert at a visible incident. A control fails if any alert arrives. Wrong-category alerts on emergency flights are listed separately. Simulated delivery takes 0.43 s from the confirming capture and 0.10 s from confirmation. Frame-level binary accuracy tests any non-normal prediction against a visible crop. Ordinary frames dominate. Frame counts include 569 captures whose scores arrived after the deadline. Those scores cannot trigger an alert.</p>
 ${table(cols, [['Flight', ...binary(a.flights)], ['Frame', ...binary(f.binary)], ...Object.entries(f.classes).map(([k, r]) => [pretty(k) + ' vs rest', ...binary(r)])])}
 ${numbers([
   ['Normal minutes', num(a.normal_minutes, 0)],
   ['False alerts / min', num(a.normal_false_per_min, 5)],
   ['Wrong on hazard flights', a.emergency_false],
   ['Within 30 s · visible', a.within30 + ' / ' + a.visible],
   ['Median CPU', num(f.median_ms, 2) + ' ms'],
 ])}
 ${table(
   ['Scene', 'Trials', 'Physical', 'Crop', 'Correct alerts', 'Misses'],
   Object.entries(a.categories).map(([k, r]) => [
     pretty(k),
     r.n,
     r.physical,
     r.crop,
     r.found,
     r.n - r.found,
   ]),
 )}</section>
 <section class="paper block"><h2>What triggered the false alert?</h2>
 <p>The same highway background triggered an alert on one dusk control and its matched emergency flight. In the emergency flight the actual scene category was different. <a href="#compare/alarm">Replay the matched control at 70 s ↗</a></p>
 <div class="numbers timewalk" id="alertTimeline">${[
   ['First qualifying score', alert.first],
   ['Second capture', alert.capture],
   ['Confirmation', alert.confirmed],
   ['Simulated delivery', alert.delivery],
 ]
   .map(([k, t]) => `<div><small>${k}</small><strong>${num(t, 3)} s</strong></div>`)
   .join(
     '',
   )}</div><p>One traffic sample in a different flight was correct at 51.8%. It missed the 75% threshold. No synthetic incident has a measured correct delivery time.</p></section>
 <section class="paper block"><h2>Frame confusion matrix</h2><p>Rows show the modeled crop label. Columns show the highest AIDER score. Five-class accuracy was ${pct(f.multiclass_accuracy, 2)} across ${num(f.n, 0)} captures.</p>
 ${table(
   ['Reference ↓', ...f.labels.map(pretty)],
   f.matrix.map((r, i) => [pretty(f.labels[i]), ...r]),
 )}</section>
 <div class="twins block">${panel('ROC · AUC ' + num(cur.auc, 3), plot([['1 − normal', cur.points.map((v) => [v[1], v[2]])]], 1, 1, 'False-positive rate', 'True-positive rate'))}
 ${panel('Precision–recall · AP ' + num(cur.ap, 4), plot([['Any visible crop hazard', cur.points.map((v) => [v[2], v[3]])]], 1, 1, 'Recall', 'Precision'))}</div>
 <p class="block">These exploratory curves use all simulated captures. They do not retune the two-frame alert rule. Curves are sampled for display and areas use every distinct score.</p>
 <div class="twins block">${panel(
   'Accuracy versus altitude',
   table(
     ['Altitude', 'Condition', 'Scene top 1', 'Person boxes¹'],
     [9, 18, 36].flatMap((alt) =>
       ['clear', 'haze', 'dusk'].map((w) => {
         let r = probe.rows.filter((x) => x.config.altitude === alt && x.config.condition === w);
         return [
           alt + ' m',
           w,
           r.filter((x) => x.correct).length + ' / ' + r.filter((x) => x.correct != null).length,
           r.filter((x) => x.body_hit).length + ' / ' + r.filter((x) => x.body_hit != null).length,
         ];
       }),
     ),
   ) +
     '<p>¹ Independent nadir probes. A box must cover the visible mannequin center. <a href="#lab">Inspect probes ↗</a></p>',
 )}
 ${panel(
   'Seattle historical prior',
   `<p>August–October dispatch counts predict November call locations. The highest-risk tenth of the 20 × 20 grid contains ${pct(p.history.top10, 2)} of accepted November calls.</p>
 <canvas id="risk" width="400" height="400" aria-label="Historical dispatch density by Seattle grid cell, north up"></canvas>
 <p>North up · darker cells have larger prior mass · log scale. Location log loss ${num(p.history.nll, 3)} versus ${num(p.uniform.nll, 3)} for uniform. Calls do not identify victims. <a href="/api/v2/document/seattle">Source and cutoffs ↗</a></p>`,
 )}</div>
 <details><summary>Development sensitivity · separate from evaluation</summary>${table(
   ['Policy', 'Hit', 'False', 'UCT count', 'Depth', 'Targets', 'Coverage', 'Planning'],
   d.sensitivity.map((r) => [
     names[r.setting[4]],
     ...r.setting.slice(0, 4),
     r.found + ' / ' + r.total,
     pct(r.coverage),
     num(r.planning_ms, 2) + ' ms',
   ]),
 )}<p>Ten development placements of three targets per setting. UCT applies only to MCTS. The sensor assumptions are scenarios for sensitivity analysis.</p></details>
 <section class="paper block"><h2>Recorded flights use a different clock</h2><p><a href="#results">Open the locked two-flight study ↗</a> or <a href="#patrol">replay the continuous recordings ↗</a>. The pilot determined the camera path.</p></section></div>`;
  const risk = $('#risk'),
    ctx = risk.getContext('2d'),
    v = prior.grids[20],
    max = Math.max(...v);
  v.forEach((p, i) => {
    ctx.fillStyle = `rgba(4,91,87,${Math.log1p(20000 * p) / Math.log1p(20000 * max)})`;
    ctx.fillRect(20 * (i % 20), 20 * Math.floor(i / 20), 19, 19);
  });
  const set = (key) => {
    $$('#groups button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.group === key));
    $('#compareStats').innerHTML = comparison(d, key);
  };
  $$('#groups button').forEach((b) => (b.onclick = () => set(b.dataset.group)));
  set('uniform');
}
export async function laboratory(scope) {
  const [p, t, catalog, det] = await Promise.all([
    data('probes'),
    data('transforms'),
    api('/api/library'),
    data('detector-current'),
  ]);
  if (!scope.active()) return;
  const names = catalog.model.labels;
  main.innerHTML =
    header(
      'Verified inference · CPU',
      'AI detection laboratory',
      'The AIDER scene classifier produces five probabilities. Only a separate person detector can supply boxes.',
      '<a href="#library" class="outline">Open flight library ↗</a>',
    ) +
    `<div class="researchData"><section class="paper"><div class="row"><h2>View a controlled range probe</h2><span class="tag">Precomputed · synthetic</span></div>
 <div class="formrow block">${['label', 'altitude', 'condition', 'terrain'].map((k, i) => `<label>${['Scene', 'Altitude · m', 'Conditions', 'Layout'][i]}<select id="${k}">${optionsLab(p.rows, k)}</select></label>`).join('')}</div>
 <div class="twins block"><div><img id="probe" alt="Synthetic full view"><p id="viewInfo"></p></div><div><div id="probeBars"></div><p id="detector"></p></div></div></section>
 <section class="paper block"><h2>Preprocessing tradeoffs</h2><p>On the same 25 external development photographs, each alternative received the same source pixels. These cases are too few to choose a replacement by their score alone.</p>
 ${table(
   ['Input', 'Correct', 'Hazards correct', 'Ordinary correct', 'Macro recall'],
   Object.entries(t.photos.summary).map(([k, m]) => [
     pretty(k),
     m.correct + '/25',
     m.correct - m.hits.normal[0] + '/9',
     m.hits.normal[0] + '/16',
     pct(m.macro_recall),
   ]),
 )}
 <h2 class="block">Why an alert failed</h2><p>All five stored flight excerpts replayed at one sample per second. Confidence must reach 75% on two consecutive top-class predictions.</p>
 ${table(
   [
     'Recording',
     'Peak label score',
     'Longest qualifying streak',
     'Center alerts',
     'Strongest tile alerts',
   ],
   Object.entries(t.demos).map(([k, r]) => [
     esc(r.title),
     pct(r.summary.center.peak_nominal, 2),
     r.summary.center.longest_nominal_streak,
     ...['center', 'tile_max_event'].map(
       (m) =>
         r.summary[m].alerts.map((a) => pretty(a.label) + ' ' + stamp(a.simulated_s)).join(', ') ||
         'None',
     ),
   ]),
 )}
 <p>Fire and the damaged truck became detectable in some tiles. Tiling also produced a fire alert on the collapse recording and misclassified two normal photos. All three missed demo categories stayed below threshold in the original pipeline.</p></section>
 <div class="twins block">${panel('AIDER · YOLO11n', `<p>Whole scene · RGB · short edge 224 · center crop 224 × 224 · divide by 255 · NCHW float32. Output order is ${names.map(pretty).join(', ')}.</p><p class="mono">${catalog.model.sha256}</p><p>Training 5,147 · validation 1,286 · correct 1,212. Native and export agreed on all ten reference winners, with all scores within 0.0001.</p>`)}
 ${panel('Person comparator · E00', `<p>${det.stats.tp} of ${det.stats.people} people matched on ${det.stats.views} development views. Recall was ${pct(det.stats.recall, 2)}. Detections do not establish distress. The separate NOMAD, water, traffic and action evaluations have different labels and denominators.</p><p><a href="/api/v2/document/models">Model selection and evidence ↗</a></p>`)}</div></div>`;
  function update() {
    const i = p.rows.findIndex(
      (r) =>
        r.label === $('#label').value &&
        r.config.altitude === +$('#altitude').value &&
        r.config.condition === $('#condition').value &&
        r.config.terrain === $('#terrain').value,
    );
    const r = p.rows[i];
    $('#probe').src = '/api/v2/probe/' + i + '.png';
    $('#viewInfo').textContent =
      `${r.label === 'normal' ? 'Control' : r.evidence[0].crop ? 'Present in crop' : 'No clear crop probe'} · ${num(r.forward_ms, 2)} ms AIDER forward pass`;
    $('#probeBars').innerHTML = bars(r.scores);
    $('#detector').textContent =
      r.detections == null
        ? 'Person detector evaluated on person and control frames only.'
        : `E00 · ${r.detections.length} person boxes · ${num(r.detector_ms, 1)} ms · ${r.detections.map((d) => d.box.map((x) => num(x)).join(', ')).join(' / ')}`;
  }
  $$('.formrow select').forEach((e) => (e.onchange = update));
  update();
}
function optionsLab(rows, k) {
  return [...new Set(rows.map((r) => r[k] ?? r.config[k]))]
    .map((v) => `<option value="${v}">${pretty(v)}</option>`)
    .join('');
}
export function exportsPage() {
  const groups = [
    [
      'Research records',
      [
        ['flights.csv', '6,300 flight outcomes'],
        ['trials.jsonl.gz', 'All trials and captures · gzip'],
        ['stats.json', 'Dashboard statistics'],
        ['evaluation.json', 'Evaluation protocol hashes'],
        ['pilot.jsonl', '236 development trials'],
        ['loop.json', 'Maple cycle diagnostics'],
        ['seattle.json', 'Seattle risk and validation grids'],
      ],
    ],
    [
      'Recorded observations',
      [
        ['patrol.csv', 'Incident timing table'],
        ['patrol.json', 'Patrol scores, events and misses'],
        ['blind-lock.json', 'Blinded AI visual review'],
        ['agreement.json', 'Independent agreement'],
        ['manifest.json', 'Attribution and licenses'],
        ...['P01', 'P02', 'P03', 'P04'].map((k) => [
          k + '.pts.csv',
          k + ' frame-to-source timestamps',
        ]),
      ],
    ],
    [
      'Model evidence',
      [
        ['compare-cpu.json', 'CPU tolerance study'],
        ['transforms.json', 'Transform comparisons'],
        ['probes.json', 'Range and detector probes'],
        ['classifier-current.json', 'AIDER split and parity'],
        ['detector-current.json', 'E00 comparator'],
        ['archives.json', 'Archived model evaluations'],
      ],
    ],
  ];
  main.innerHTML =
    header(
      'Research tools',
      'Data & exports',
      'Raw records keep full precision. AI annotations are estimates, including uncertain intervals.',
    ) +
    `<div class="columns">${groups.map(([k, values]) => panel(k, `<div class="resources">${values.map(([file, desc]) => `<a download="${file}" href="/api/v2/data/${file}">${desc} ↓</a>`).join('')}</div>`)).join('')}</div>
 <section class="paper resources block"><h2>Methods and reproduction</h2>${['REPORT', 'REPRODUCE', 'evaluation', 'design', 'patrol-protocol', 'footage', 'models', 'seattle', 'probes', 'LOG', 'PLAN'].map((k) => `<a href="/api/v2/document/${k}">${k} ↗</a>`).join('')}<a href="#results">Locked two-flight study and CSV ↗</a><a href="/api/checks">All 72 baseline vectors and replay checks ↗</a></section>`;
}
