import { $, icon, controls, showClock, playState, bounds } from './ui.js';

export function playerView(clip, blind = false) {
  return `<div class="player" style="--aspect:${clip.width}/${clip.height}">
 <div class="screen">
 <video playsinline muted preload="auto" ${blind ? '' : 'poster="' + (clip.extra ? '/api/v2/poster/' : '/poster/') + clip.id + '.jpg"'} src="${clip.extra ? '/api/v2/film/' : '/media/'}${clip.id}.mp4" aria-label="Recorded drone flight"></video>
 ${blind ? '<img id="pausedSource" hidden alt="Original decoded frame">' : ''}
 <div class="framebox" style="${bounds(clip.crop_fraction)}" hidden><span>Crop</span></div>
 <div class="hud"><span><i></i> ${blind ? 'Review' : 'Recorded'} &nbsp; / &nbsp; 24 fps</span>
 <button class="glass" id="showCrop" aria-pressed="false">${icon('crop', 15)} Crop guide</button></div>
 <button class="bigPlay" aria-label="Play flight">${icon('play', 34)}</button>
 <div id="banner" hidden></div>
 </div>${controls(clip.duration_s)}</div>`;
}

// Media timestamps drive the state in both directions. Never accumulate confirmation state in JS.
export function player(clip, tick, scope) {
  const v = $('video'),
    pos = $('#position'),
    max = clip.duration_s;
  let handle,
    playing = false;
  const render = (t, meta) => {
    if (!scope.active()) return;
    const pts = Math.min(max, Math.max(t, 0));
    showClock(pts);
    tick(pts, v, meta);
  };
  function refresh(now, meta) {
    if (!scope.active()) return;
    if (!v.seeking && !v.paused) render(meta?.mediaTime ?? v.currentTime, meta);
    if (!v.paused) schedule();
  }
  function schedule() {
    cancel();
    handle = v.requestVideoFrameCallback
      ? v.requestVideoFrameCallback(refresh)
      : requestAnimationFrame(refresh);
  }
  function cancel() {
    if (handle != null) {
      if (v.cancelVideoFrameCallback) v.cancelVideoFrameCallback(handle);
      else cancelAnimationFrame(handle);
      handle = null;
    }
  }
  function set(on) {
    playing = on;
    if (!scope.active()) return;
    playState(on);
    $('.bigPlay').hidden = on || v.currentTime > 0 || !!$('#blind');
    if (on) schedule();
    else {
      cancel();
      render(v.currentTime);
    }
  }
  function play() {
    if (v.ended || v.currentTime >= max) seek(0);
    v.play().catch((e) => {
      if (e.name !== 'AbortError' && scope.active())
        $('#status').textContent = 'Playback unavailable. Try a browser with H.264 support.';
    });
  }
  v.onseeking = () => {
    if (scope.active()) render(v.currentTime);
  };
  function seek(t) {
    t = Math.min(max, Math.max(t, 0));
    v.currentTime = t;
    render(t);
  }
  v.onplay = () => {
    set(true);
    render(v.currentTime);
  };
  v.onpause = () => set(false);
  v.onended = () => set(false);
  v.onseeked = () => {
    render(v.currentTime);
    if (playing) schedule();
  };
  v.onerror = () => {
    if (scope.active())
      $('#status').textContent = 'Could not decode this clip. Use a browser with H.264 support.';
  };
  $('#play').onclick = $('.bigPlay').onclick = () => (v.paused ? play() : v.pause());
  $('#replay').onclick = () => {
    seek(0);
    play();
  };
  pos.oninput = () => seek(+pos.value);
  $('#showCrop').onclick = (e) => {
    const el = $('.framebox');
    el.hidden = !el.hidden;
    e.currentTarget.setAttribute('aria-pressed', String(!el.hidden));
  };
  scope.onExit(() => {
    cancel();
    v.onpause = v.onerror = v.onseeking = v.onseeked = v.onended = v.onplay = null;
    v.pause();
    v.removeAttribute('src');
    v.load();
  });
  render(0);
  return { v, seek, play };
}
