import { $, $$, esc, pretty, num, clock, scoreHTML, labels } from './common.js';
export { $, $$, esc, pretty, num, clock };
const symbols = {
  play: '<path fill="currentColor" stroke="none" d="M6 3L21 12 6 21Z"/>',
  pause: '<path stroke-width="4" d="M8 5V19M16 5V19"/>',
  replay: '<path d="M4 10a8 8 0 1 1 1 7M4 4v6h6"/>',
  export: '<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>',
  expand: '<path d="M4 9V4H9M15 4h5v5M4 15v5h5M15 20h5v-5"/>',
  crop: '<path d="M7 2v15h15M2 7h15v15"/>',
  pin: '<path d="M19 10q0 5-7 12Q5 15 5 10a7 7 0 1 1 14 0Z"/><circle cx="12" cy="10" r="2"/>',
  arrow: '<path d="M4 12h16m-6-6 6 6-6 6"/>',
  bell: '<path d="M5 16c3-1 0-12 7-12s4 11 7 12v1H5ZM10 20h4"/>',
  check: '<path d="M4 12l5 5L20 6"/>',
  next: '<path d="M5 4l11 8-11 8ZM20 5v14"/>',
  back: '<path d="M19 4 8 12l11 8ZM4 5v14"/>',
};
export const icon = (name, w = 18) =>
  `<svg width="${w}" height="${w}" aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" fill="none">${symbols[name]}</svg>`;
export const stamp = (t) => (t == null ? '—' : Number(t).toFixed(2) + ' s');
export const main = $('#main');
export const header = (kicker, title, info = '', actions = '') =>
  `<div class="title"><div><small>${kicker}</small><h1>${title}</h1>${info}</div><div class="actions">${actions}</div></div>`;
export const downloadBtn = `<button class="outline" id="export">${icon('export')}Export JSON</button>`;
export async function api(url, body) {
  let r;
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      r = await fetch(
        url,
        body
          ? {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(body),
            }
          : {},
      );
    } catch (e) {
      if (body || attempt === 2) throw e;
    }
    if (r && (body || ![408, 429, 502, 503, 504].includes(r.status))) break;
    if (attempt === 2) break;
    const wait = Number(r?.headers.get('Retry-After')) || 0.65 * 2 ** attempt;
    if (wait > 8) break;
    await new Promise((resolve) => setTimeout(resolve, wait * 1000));
  }
  if (!r?.ok) {
    const detail = await r?.json().catch(() => ({}));
    throw new Error(
      r?.status === 429
        ? 'Service is busy. Try again in a moment.'
        : detail?.detail?.[0]?.msg || detail?.detail || 'Could not load ' + url,
    );
  }
  return r.json();
}
export function download(name, obj) {
  const link = document.createElement('a');
  link.download = name;
  link.href = URL.createObjectURL(
    new Blob([typeof obj === 'string' ? obj : JSON.stringify(obj, null, 2)], {
      type: name.endsWith('.csv') ? 'text/csv' : 'application/json',
    }),
  );
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
export const credits = (
  c,
) => `<p><a href="${esc(c.source)}" target="_blank" rel="noopener">${esc(c.source_title || c.title)} ↗</a> · ${esc(c.author)} · <a target="_blank" rel="noopener" href="${esc(c.license_url)}">${esc(c.license)}</a></p>
<p>${esc(c.location)} · ${esc(c.date)}. ${esc(c.description)} ${esc(c.changes || 'Silent excerpt resized and converted to 24 fps.')}</p>`;
export function dialog(content) {
  $('dialog article').innerHTML = content;
  $('dialog').showModal();
}
export function controls(max, step = '0.001') {
  return `<div class="transport">
 <button class="icon" id="play" aria-label="Play">${icon('play', 23)}</button>
 <output id="time">${clock(0)}</output>
 <input aria-label="Playback position" type="range" min="0" max="${max}" step="${step}" value="0" id="position">
 <span>${clock(max)}</span>
 <button class="icon" id="replay" aria-label="Replay from start" title="Replay">${icon('replay', 20)}</button></div>`;
}
export function showClock(t) {
  const pos = $('#position');
  pos.value = t;
  pos.style.setProperty('--played', (100 * t) / pos.max + '%');
  $('#time').textContent = clock(t);
}
export function playState(playing) {
  const name = playing ? 'Pause' : 'Play';
  $('#play').innerHTML = icon(name.toLowerCase(), 23);
  $('#play').setAttribute('aria-label', name);
}
export function bounds([x, y, w, h]) {
  return `left:${x * 100}%;top:${y * 100}%;width:${w * 100}%;height:${h * 100}%`;
}
export function inspect(full, crop, captured, available, scores, id = '') {
  dialog(`<small>Observation · ${stamp(captured)}</small><h2>What the classifier saw</h2>
 <div class="inspect"><figure><img src="${full}" alt="Original camera capture"><figcaption>Source frame</figcaption></figure>
 <figure><img src="${crop}" alt="Exact center crop"><figcaption>224 × 224 RGB</figcaption></figure></div>
 <p class="mono">${esc(id)} · Available at ${stamp(available)}</p>
 ${scores ? scoreHTML(scores) : '<p>Waiting for score delivery.</p>'}`);
}
export const bars = scoreHTML;
export function history(s, buttons = true) {
  return s.length
    ? s
        .map(
          (alert, i) => `<button class="log" data-alert="${i}" ${buttons ? '' : 'disabled'}>
 ${icon('bell')}<b>${pretty(alert.label)}</b><span>Captured ${stamp(alert.capture_s ?? alert.capture_t)}</span><strong>${stamp(alert.delivered_s ?? alert.t)}</strong> ${icon('arrow')}</button>`,
        )
        .join('')
    : `<p class="empty">No confirmed alerts at this time.</p>`;
}
export function failure(err) {
  main.innerHTML = `<section class="paper"><h2>Couldn’t open this view</h2><p>${esc(err.message)}</p><button id="retry">Try again</button></section>`;
  $('#retry').onclick = () => location.reload();
}
