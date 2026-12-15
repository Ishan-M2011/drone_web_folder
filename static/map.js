import { esc, safeFrame } from './common.js';

const cachedMaps = new Map();
export function cameraPolygon(cell, yaw, alt, tilt, camera, step) {
  if (!cell || !camera) return [];
  const rad = Math.PI / 180,
    z = alt + (camera.offset_m?.[2] || 0);
  const a = yaw * rad,
    b = tilt * rad,
    kx = Math.tan((camera.hfov_deg * rad) / 2),
    ky = (kx * camera.height) / camera.width;
  if (Math.sin(b) - ky * Math.cos(b) <= 0) return [];
  return [
    [-kx, -ky],
    [kx, -ky],
    [kx, ky],
    [-kx, ky],
  ].map(([u, v]) => {
    const scale = z / (Math.sin(b) - v * Math.cos(b));
    const f = (camera.offset_m?.[0] || 0) + scale * (Math.cos(b) + v * Math.sin(b));
    const r = (camera.offset_m?.[1] || 0) + scale * u;
    return [
      cell[0] + (Math.sin(a) * f + Math.cos(a) * r) / step,
      cell[1] + (Math.cos(a) * f - Math.sin(a) * r) / step,
    ];
  });
}
export const mapShell = (id, small = false) =>
  '<div class="map-shell' +
  (small ? ' map-mini' : '') +
  '"><canvas id="' +
  esc(id) +
  '" aria-label="North-up map showing flight position, route and sampled camera footprint" role="img"></canvas></div>';
export const mapLegend =
  '<div class="legend"><span><i class="swatch route"></i>Route</span><span><i class="swatch foot"></i>Footprint</span><span><i class="swatch block"></i>Blocked</span></div>';
export function drawMap(canvas, p, cfg, info = {}) {
  if (!canvas || !p || !cfg) return;
  const paint = () => {
    if (!canvas.isConnected) return;
    const width = canvas.clientWidth,
      height = canvas.clientHeight;
    if (!width || !height) return;
    const dpr = Math.min(2, globalThis.devicePixelRatio || 1);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    const ctx = canvas.getContext('2d');
    ctx.scale(dpr, dpr);
    const m = p.map,
      nx = m.width,
      ny = m.height;
    const size = Math.min((width - 42) / nx, (height - 42) / ny);
    const ox = (width - size * nx) / 2,
      oy = (height - size * ny) / 2;
    const px = ([x, y]) => [ox + (x + 0.5) * size, oy + (ny - 0.5 - y) * size];
    const poly = (points, closed = false) => {
      if (!points?.length) return;
      ctx.beginPath();
      points.map(px).forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
      if (closed) ctx.closePath();
    };
    ctx.fillStyle = '#e8ede3';
    ctx.fillRect(0, 0, width, height);
    ctx.fillStyle = '#c9d4c6';
    for (let y = 8; y < height; y += 12)
      for (let x = 8; x < width; x += 12) ctx.fillRect(x, y, 1, 1);
    ctx.save();
    ctx.beginPath();
    ctx.rect(ox, oy, nx * size, ny * size);
    ctx.clip();
    ctx.fillStyle = '#e2e8db';
    ctx.fillRect(ox, oy, nx * size, ny * size);
    if (p.map_image) {
      const url = safeFrame(p.map_image);
      if (url && !cachedMaps.has(url)) {
        const im = new Image();
        cachedMaps.set(url, im);
        im.src = url;
      }
      const im = cachedMaps.get(url);
      if (im?.complete && im.naturalWidth) ctx.drawImage(im, ox, oy, nx * size, ny * size);
      else if (im && !im.complete && !canvas.dataset.imagePending) {
        canvas.dataset.imagePending = '1';
        im.addEventListener(
          'load',
          () => {
            delete canvas.dataset.imagePending;
            canvas._paint?.();
          },
          { once: true },
        );
      }
    }
    ctx.fillStyle = 'rgba(74,88,76,.55)';
    for (const [x, y] of m.blocked || []) {
      const [sx, sy] = px([x - 0.5, y + 0.5]);
      ctx.fillRect(sx, sy, size, size);
    }
    ctx.strokeStyle = 'rgba(49,75,52,.32)';
    ctx.lineWidth = 1;
    for (let x = 0; x <= nx; x++) {
      const a = ox + size * x;
      ctx.beginPath();
      ctx.moveTo(a, oy);
      ctx.lineTo(a, oy + ny * size);
      ctx.stroke();
    }
    for (let y = 0; y <= ny; y++) {
      const a = oy + size * y;
      ctx.beginPath();
      ctx.moveTo(ox, a);
      ctx.lineTo(ox + nx * size, a);
      ctx.stroke();
    }
    if (cfg.bounds) {
      const [x0, y0, x1, y1] = cfg.bounds,
        [sx, sy] = px([x0 - 0.5, y1 + 0.5]);
      ctx.strokeStyle = '#435843';
      ctx.lineWidth = 2;
      ctx.setLineDash([4, 4]);
      ctx.strokeRect(sx + 1, sy + 1, (x1 - x0 + 1) * size - 2, (y1 - y0 + 1) * size - 2);
      ctx.setLineDash([]);
    }
    const pos = [info.x ?? cfg.start?.[0], info.y ?? cfg.start?.[1]],
      heading = info.heading ?? cfg.heading;
    const polygon =
      info.polygon ??
      cameraPolygon(pos, heading, cfg.altitude, cfg.tilt, p.camera, size ? m.step_m : 1);
    if (polygon?.length) {
      ctx.fillStyle = 'rgba(152,223,100,.33)';
      ctx.strokeStyle = '#558239';
      ctx.lineWidth = 1.5;
      poly(polygon, true);
      ctx.fill();
      ctx.stroke();
    }
    const route = info.route || [];
    if (route.length > 1) {
      ctx.lineJoin = 'round';
      ctx.lineCap = 'round';
      poly(route);
      ctx.lineWidth = 4.6;
      ctx.strokeStyle = '#fffaed';
      ctx.stroke();
      ctx.lineWidth = 2.6;
      ctx.strokeStyle = '#b5522a';
      ctx.stroke();
    }
    if (cfg.start) {
      const [sx, sy] = px(cfg.start);
      ctx.beginPath();
      ctx.arc(sx, sy, 3.8, 0, 2 * Math.PI);
      ctx.fillStyle = '#fff7ea';
      ctx.fill();
      ctx.lineWidth = 1.8;
      ctx.strokeStyle = '#a54824';
      ctx.stroke();
    }
    if (pos.every(Number.isFinite)) {
      const [x, y] = px(pos);
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate((heading * Math.PI) / 180);
      ctx.fillStyle = '#244b38';
      ctx.strokeStyle = '#fcfff4';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(0, -9);
      ctx.lineTo(6, 6);
      ctx.lineTo(0, 3.5);
      ctx.lineTo(-6, 6);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.restore();
    }
    ctx.restore();
    ctx.fillStyle = '#304936';
    ctx.font = 'bold 11px ui-monospace,monospace';
    ctx.textAlign = 'left';
    ctx.fillText('N', 8, 15);
    ctx.beginPath();
    ctx.moveTo(11, 19);
    ctx.lineTo(7, 28);
    ctx.lineTo(15, 28);
    ctx.closePath();
    ctx.fill();
    if (ox > 0 && size >= 18) {
      ctx.font = '10px ui-monospace,monospace';
      ctx.textAlign = 'center';
      for (let x = 0; x < nx; x += Math.max(1, Math.ceil(nx / 9))) {
        ctx.fillText(String(x), px([x, 0])[0], oy + ny * size + 13);
      }
      ctx.textAlign = 'right';
      for (let y = 0; y < ny; y += Math.max(1, Math.ceil(ny / 9))) {
        ctx.fillText(String(y), ox - 5, px([0, y])[1] + 3);
      }
    }
  };
  canvas._paint = paint;
  if (!canvas._watch) {
    const observer = new ResizeObserver(() => {
      if (canvas.isConnected) canvas._paint?.();
      else observer.disconnect();
    });
    observer.observe(canvas);
    canvas._watch = observer;
  }
  paint();
}
