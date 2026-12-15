export const q = (s) => document.querySelector(s);
export const labels = {
  collapsed_building: "Collapsed building",
  fire: "Fire",
  flooded_areas: "Flooding",
  normal: "Normal",
  traffic_incident: "Traffic incident",
};
export const names = { grid: "Fixed grid + A*", bayes: "Bayesian greedy + A*", mcts: "MCTS + A*" };
export const pretty = (k) => labels[k] || names[k] || k;
export const escapeText = (x) =>
  String(x ?? "").replace(
    /[&<>"]/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c],
  );
export const num = (n, d = 1) => (n == null ? "—" : Number(n).toFixed(d));
export const pct = (f) => (f == null ? "—" : f > 0 && f < 0.001 ? "<0.1%" : num(f * 100) + "%");
export const sec = (t) =>
  t == null ? "—" : Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");
const glyphs = {
  play: '<path d="M6 4l14 8L6 20Z" fill="currentColor"/>',
  pause: '<path d="M8 5v14M16 5v14" stroke-width="4"/>',
  pin: '<path d="M19.5 10c0 5-7.5 12-7.5 12S4.5 15 4.5 10a7.5 7.5 0 1 1 15 0Z"/><circle cx="12" cy="10" r="2.5"/>',
  settings:
    '<path d="M3 7h4m4 0h10M3 17h10m4 0h4"/><circle cx="9" cy="7" r="2.2"/><circle cx="15" cy="17" r="2.2"/>',
  bell: '<path d="M4 17c3-3 2-6 2-8a6 6 0 0 1 12 0c0 2-1 5 2 8ZM10 21h4"/>',
  map: '<path d="m3 5 6-2 6 2 6-2v16l-6 2-6-2-6 2Zm6-2v16m6-14v16"/>',
  path: '<circle cx="5" cy="5" r="2"/><circle cx="19" cy="19" r="2"/><path d="M7 5h10c4 0 4 7 0 7H7c-4 0-4 7 0 7h10"/>',
  sample: '<path d="M2 12h4l3-8 5 16 3-8h5"/>',
  pulse: '<path d="M2 12h5l3-9 4 18 3-9h5"/>',
  scan: '<path d="M3 8V3h5m8 0h5v5M3 16v5h5m8 0h5v-5"/><rect x="8" y="8" width="8" height="8" rx="1"/>',
  cpu: '<rect x="5" y="5" width="14" height="14" rx="3"/><rect x="9" y="9" width="6" height="6"/><path d="M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3M2 15h3m14-6h3m-3 6h3"/>',
  arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  expand: '<path d="M3 9V3h6M15 3h6v6m0 6v6h-6M9 21H3v-6"/>',
  reset: '<path d="M3 4v6h6M3 10a9 9 0 1 1 2.4 8"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>',
};
export const svg = (key) =>
  `<svg viewBox="0 0 24 24" width="18" height="18" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none" aria-hidden="true">${glyphs[key] || ""}</svg>`;
export async function api(path, post) {
  const response = await fetch(
    "/api/live/" + path,
    post
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(post),
        }
      : {},
  );
  if (!response.ok) {
    const e = await response.json().catch(() => null);
    throw Error(
      typeof e?.detail === "string"
        ? e.detail
        : "Cannot load flight data (" + response.status + "). Check the selected settings.",
    );
  }
  return response.json();
}
export function download(name, obj) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
export function modal(title, html) {
  const d = q("#panel");
  d.querySelector("h2").textContent = title;
  const a = d.querySelector("article");
  a.innerHTML = html;
  d.showModal();
  a.scrollTop = 0;
  return a;
}
export function displayMap(el, key, g, layer = "none", zoom = true) {
  if (!el.querySelector("canvas")) {
    el.innerHTML = `<img src="/api/live/map/${encodeURIComponent(key)}" alt="Historical aerial survey"><canvas width="768" height="768"></canvas>`;
    if (zoom) {
      el.tabIndex = 0;
      el.role = "button";
      el.setAttribute("aria-label", "Enlarge map");
      el.onkeydown = (e) => {
        if (["Enter", " "].includes(e.key)) {
          e.preventDefault();
          el.click();
        }
      };
    }
  }
  if (zoom)
    el.onclick = () => {
      const a = modal(
        "Aerial observation map",
        '<div class="map"></div><p>Teal shows the AI footprint. White marks the full field of view and yellow tracks the route.</p>',
      );
      displayMap(a.querySelector(".map"), key, g, layer, false);
    };
  const c = el.querySelector("canvas"),
    ctx = c.getContext("2d"),
    n = c.width;
  ctx.clearRect(0, 0, n, n);
  if (!g) return;
  const grid = g[layer];
  if (grid) {
    const max = Math.max(0.00001, ...grid.flat()),
      s = n / grid.length;
    grid.forEach((row, y) =>
      row.forEach((x, i) => {
        ctx.fillStyle =
          layer === "heatmap"
            ? `rgba(255,105,20,${(0.62 * x) / max})`
            : `rgba(27,221,175,${0.6 * x})`;
        ctx.fillRect(i * s, y * s, s, s);
      }),
    );
  }
  function path(points, color, closed = false, dashed = false) {
    if (!points?.length) return;
    ctx.beginPath();
    points.forEach(([x, y], i) => (i ? ctx.lineTo(n * x, n * y) : ctx.moveTo(n * x, n * y)));
    if (closed) ctx.closePath();
    ctx.lineJoin = "round";
    ctx.lineWidth = 8;
    ctx.strokeStyle = "#0b203459";
    ctx.stroke();
    ctx.lineWidth = 4;
    ctx.strokeStyle = color;
    ctx.setLineDash(dashed ? [8, 6] : []);
    ctx.stroke();
    ctx.setLineDash([]);
  }
  path(g.path, "#ffcd55");
  path(g.planned_path, "#fff", false, true);
  path(g.footprint, "#fff", true);
  for (const p of g.ai_footprints) path(p, "#44ffd7", true);
  ctx.beginPath();
  ctx.arc(...g.position.map((v) => v * n), 10, 0, Math.PI * 2);
  ctx.fillStyle = "#132b44";
  ctx.fill();
  ctx.strokeStyle = "white";
  ctx.stroke();
}
