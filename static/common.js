export const $ = (s, root = document) => root.querySelector(s);
export const $$ = (s, root = document) => [...root.querySelectorAll(s)];
export const esc = (v) =>
  String(v ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
export const num = (n, decimals = 1) =>
  n === null || n === undefined || n === '' || !Number.isFinite(Number(n))
    ? '—'
    : Number(n).toLocaleString('en-US', {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals,
      });
export const clock = (t) => {
  if (t === null || t === undefined || !Number.isFinite(+t)) return '—';
  const ticks = Math.round(Math.max(0, t) * 100);
  const minutes = Math.floor(ticks / 6000);
  const seconds = Math.floor((ticks % 6000) / 100);
  return (
    [minutes, seconds].map((value) => String(value).padStart(2, '0')).join(':') +
    '.' +
    String(ticks % 100).padStart(2, '0')
  );
};
export const labels = {
  collapsed_building: 'Collapsed building',
  fire: 'Fire',
  flooded_areas: 'Flooded areas',
  normal: 'Normal',
  traffic_incident: 'Traffic incident',
};
export const pretty = (key) => labels[key] || String(key).replaceAll('_', ' ');
export const empty = (s) => '<p class="empty">' + esc(s) + '</p>';
export const safeFrame = (src) => {
  if (!src) return '';
  if (/^data:image\/(?:jpeg|png|webp);base64,[A-Za-z0-9+/=]+$/i.test(src) || /^blob:/.test(src))
    return src;
  try {
    const url = new URL(src, location.origin);
    return url.origin === location.origin && /^https?:$/.test(url.protocol) ? url.href : '';
  } catch {
    return '';
  }
};
export function scoreHTML(scores) {
  const list = Object.keys(labels).map((k) => [k, scores?.[k] ?? null]);

  const best = Math.max(...list.map(([, v]) => v));
  return (
    '<div class="scores">' +
    list
      .map(
        ([k, v]) =>
          '<div class="score' +
          (v != null && v === best ? ' best' : '') +
          '"><span title="' +
          esc(k) +
          '">' +
          esc(pretty(k)) +
          '</span><div class="track"><i style="width:' +
          Math.max(0, Math.min(100, v * 100)) +
          '%"></i></div><output>' +
          (v == null
            ? '—'
            : (v > 0 && v * 100 < 0.00001 ? (v * 100).toExponential(3) : num(v * 100, 5)) + '%') +
          '</output></div>',
      )
      .join('') +
    '</div>'
  );
}
export const last = (arr, ok = () => true) => arr?.findLast(ok);
export const maxTime = (job) =>
  Math.max(0, ...(job?.flights || []).map((f) => Number(last(f.events)?.t || 0)));
export function telemetry(flight, t, cfg) {
  const events = (flight?.events || []).filter((e) => t == null || e.t <= t + 1e-7);
  const event = last(events),
    pos = last(events, (e) => Number.isFinite(e.x) && Number.isFinite(e.y));
  const capture = last(events, (e) => ['capture', 'invalid'].includes(e.kind));
  const observed = last(events, (e) => e.scores);
  const decision = last(events, (e) => e.kind === 'decision');
  const route = events
    .filter(
      (e) =>
        Number.isFinite(e.x) &&
        Number.isFinite(e.y) &&
        ['depart', 'arrive', 'capture', 'finish', 'invalid'].includes(e.kind),
    )
    .map((e) => [e.x, e.y]);
  let x = pos?.x ?? cfg.start?.[0],
    y = pos?.y ?? cfg.start?.[1],
    heading = pos?.heading ?? cfg.heading;
  let distance = last(events, (e) => e.distance_m != null)?.distance_m ?? 0;
  // The simulator stops at each cell. Replay the logged turn and trapezoidal speed profile.
  if (t != null && event?.kind === 'depart' && Array.isArray(event.destination)) {
    const dt = Math.max(0, t - event.t),
      turn = event.turn_s || 0;
    const delta = ((event.target_heading - heading + 540) % 360) - 180;
    heading = (heading + (turn ? Math.min(1, dt / turn) : 1) * delta + 360) % 360;
    const a = event.acceleration_s || 0,
      b = event.braking_s || 0,
      c = event.cruise_s || 0;
    const travel = Math.max(0, Math.min(dt - turn, a + b + c)),
      area = (a + b) / 2 + c;
    const progress = !area
      ? 0
      : travel < a
        ? (travel * travel) / (2 * a * area)
        : travel < a + c
          ? (travel - a / 2) / area
          : b
            ? 1 - (a + b + c - travel) ** 2 / (2 * b * area)
            : 1;
    const dx = event.destination[0] - x,
      dy = event.destination[1] - y;
    x += dx * progress;
    y += dy * progress;
    distance += Math.hypot(dx, dy) * progress * (cfg.map?.step_m || 14 || 0);
    route.push([x, y]);
  }
  return {
    events,
    event,
    capture,
    observed,
    decision,
    alerts: events.filter((e) => e.alert),
    route,
    x,
    y,
    heading,
    t: event?.t ?? 0,
    distance,
  };
}
