import { $, $$, main, header, credits, api, failure, download } from './ui.js';
import { library } from './library.js';
import { simulator } from './simulator.js';
import { review } from './review.js';
import { results } from './results.js';
import { overview, sim, prototype } from './expedition.js';
import { dashboard, laboratory, exportsPage } from './analysis.js';
import { patrol } from './patrol.js';

async function methods(scope, catalog) {
  const check = await api('/api/checks');
  if (!scope.active()) return;
  main.innerHTML =
    header(
      'Research notes',
      'How to read a flight',
      '<p>Measure routing, scene recognition and notification time separately.</p>',
    ) +
    `<section class="paper labnote"><small>Evaluation protocol · version 2</small><h2>How the search experiment works</h2><p>The independent variable is search policy. Each matched set holds placement, weather, camera, speed and budget constant. An evaluator checks 25 points on the simulated target. At least ten unobstructed points in the crop and 60 contrast-weighted pixels count as sufficient visibility. The planner receives only a predicted footprint and delivered evidence. A camera view comes from the actual simulated location and heading.</p><p>Each simulated flight runs for its full budget. The 90-second restricted mean includes misses at the end of observation. The separate average among successes excludes undefined times. Weather repeats share a seed. Intervals resample deployments within each of five fixed layouts.</p><p><a href="/api/v2/document/evaluation">Frozen methods</a> · <a href="/api/v2/document/seattle">Seattle dispatch data</a> · <a href="/api/v2/document/footage">Flight sources &amp; attribution</a> · <a href="/api/v2/document/models">Model audit</a> · <a href="/api/v2/document/design">Simulator design</a> · <a href="#tools">Reproduce and export</a></p></section><h2 class="sect">Original Maple Crossing &amp; recorded study</h2>
<div class="layout research">
 <section class="paper"><h2>Recorded flights</h2>
 <p>The original pilot chose the route. The website decodes the distributed video using PyAV, samples at 0, 1, 2 seconds and so on, and stores a lossless crop and five precomputed probabilities per sample. The timeline uses video presentation time. The ground-truth scenario label never enters inference.</p>
 <p>Each score arrives 0.25 seconds after capture. This is a fixed simulated delay. CPU processing and page timings appear separately in the export. Two consecutive top predictions of the same emergency at or above 75% confirm one alert. A normal, invalid or below-threshold observation resets the count. A class change starts a new count.</p>
 <p>The clips have known scene labels. A demo alert is a prediction. The separate held-out experiment uses blinded AI visual review to measure visibility in the source and crop.</p>
 <a href="#results">View the locked AI study results ↗</a><p>Open results only after finishing any independent review.</p></section>
 <section class="paper"><h2>Route choice</h2>
 <p>Fixed grid sweeps rows. Bayesian greedy updates a belief over cells using 1 − P(normal) and weighs likely coverage against travel time. MCTS uses the same belief and explores possible sequences with 48 iterations at depth three. All move with A* and see only the frames reached on their path.</p>
 <p>Each comparison fixes the 90 s budget, F450 profile, camera, seed 42, start, heading, environment and model. The minimum sample interval is 1 s at stationary waypoints. An alert is correct only when its confirming source view is visible and its top class matches the incident.</p>
 <a href="#simulator">Compare routes ↗</a></section></div>
 <section class="paper insights"><h2>Why visibility and recognition need separate clocks</h2>
 <p>The original Maple Crossing study used one development neighborhood and two headings. North used <code>14155c9</code>. South used <code>c668701</code> and was chosen after seeing the north start. Both demonstrations share one layout.</p>
 <div class="facts"><div><small>Rendered frames</small><strong>72 / 72</strong>predicted normal</div>
 <div><small>Archived vectors</small><strong>${check.exact_vectors} / 191</strong>matched exactly here</div>
 <div><small>Flood flights</small><strong>6 / 6</strong>timed out at 90 s</div>
 <div><small>Wet-road alerts</small><strong>0</strong>in 9 simulated minutes</div></div>
 <p data-tolerance>All five scores matched within ${check.tolerance} for ${check.within_tolerance} / ${check.observations} observations. Top class and alert decisions agreed for ${check.matching_top_classes} and ${check.matching_alert_decisions} observations respectively. Maximum absolute change was ${check.max_abs_delta.toExponential(3)}. Exact equality depends on CPU execution settings.</p><div class="examples">
 ${[
   [
     'b2e632f26c7f8c721da6',
     'Fixed grid &amp; MCTS · 5.90 s',
     '12.7% → 1.7%',
     'The crop removed most of the flood. The flood score was 0.00240%.',
   ],
   [
     'dd0e41d6817d3f54d72e',
     'Bayesian greedy · 12.80 s',
     '28.9% → 43.3%',
     'Substantial water remained. Flood scored 0.01124% and normal scored 99.5285%. Delivery at 13.05 s reset the streak.',
   ],
 ]
   .map(
     ([id, title, pct, note]) =>
       `<article><h3>${title}</h3><div class="pair"><img src="/api/frame/maple-crossing/${id}" alt="Original rendered scene"><img src="/maple/${id}.png" alt="Exact RGB input"></div><b>Flood area · ${pct}</b><p>${note}</p></article>`,
   )
   .join('')}</div>
 <p>Only 9 of 20 visible renders had a higher flood score than the same wet-road viewpoint. Geometric coverage is estimated from first-hit camera rays. Rendered appearance may affect transfer, but this experiment cannot establish the cause. A single historical AIDER validation photograph scored 98.7088% flood. It is excluded from video testing.</p>
 <button id="checks" class="outline">Export baseline checks</button></section>
 <section class="paper insights">
 <h2>Model identity &amp; evidence</h2>
 <p>YOLO11n scene classification · ONNX Runtime CPU. RGB → bilinear resize of the short edge to 224 px → 224 × 224 center crop → divide by 255 → NCHW float32. The five outputs describe the crop as a whole. They have no incident coordinates.</p>
 <p>Output order &nbsp; <code>${catalog.model.labels.join(', ')}</code></p>
 <p>On AIDER, the best checkpoint scored 94.25% top-1 on 1,286 validation images after three epochs on 5,147 training images. The 80/20 split shuffled images within each class with seed 42. It did not separate events.</p>
 <p>Ten export checks used nine training images and one validation image. The crops were byte-identical, top classes agreed 10/10 and all five probabilities agreed within a maximum absolute difference of 7.75 × 10⁻⁷. These checks measure conversion consistency.</p>
 <p class="mono">emergency_verified.onnx &nbsp; ${catalog.model.sha256}<br>emergency_best.pt &nbsp; ${catalog.model.source_sha256}</p></section>
 <section class="paper insights"><h2>Footage credits</h2>
 ${catalog.clips.map((c) => `<article>${credits(c)}</article>`).join('')}
 <details><summary>Study sources · open only after blind review</summary><div id="sources"></div></details></section>`;
  $('#checks').onclick = () => download('maple-checks.json', check);
  $('details').ontoggle = async (e) => {
    if (!e.target.open) return;
    const p = await api('/api/protocol');
    if (scope.active())
      $('#sources').innerHTML =
        p.clips.map(credits).join('') +
        '<button id="protocol" class="outline">Frozen manifest</button>';
    if (scope.active()) $('#protocol').onclick = () => download('study.json', p);
  };
}

let generation = 0,
  exits = [];
async function route() {
  const gen = ++generation;
  exits.forEach((f) => f());
  exits = [];
  $('dialog').close();
  const [section = 'overview', id] = (location.hash.slice(1) || 'overview').split('/');
  const scope = { active: () => generation === gen, onExit: (f) => exits.push(f) };
  $$('nav a').forEach((a) =>
    a.setAttribute('aria-current', a.hash === '#' + section ? 'page' : 'false'),
  );
  main.innerHTML = '<p class="waiting">Loading flight data…</p>';
  window.scrollTo(0, 0);
  try {
    if (section === 'overview') return await overview(scope);
    if (['flight', 'compare'].includes(section)) return await sim(scope, section === 'compare', id);
    if (section === 'patrol') return await patrol(scope, id);
    if (section === 'lab') return await laboratory(scope);
    if (section === 'dashboard') return await dashboard(scope);
    if (section === 'prototype') return await prototype(scope);
    if (section === 'tools') return await exportsPage(scope);
    if (section === 'review') return await review(scope, id);
    if (section === 'results') return await results(scope);
    if (section === 'simulator') return await simulator(scope);
    const catalog = await api('/api/library');
    if (!scope.active()) return;
    if (section === 'methods') return await methods(scope, catalog);
    await library(scope, catalog, id);
  } catch (e) {
    if (scope.active()) failure(e);
  }
}
window.addEventListener('hashchange', route);
route();
