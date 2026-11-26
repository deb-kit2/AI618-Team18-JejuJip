/** Unified playback engine synchronizing Mode A live canvas/sandbox, Mode B keyframes, and <video> panes. */

import { ic } from './icons.js';
import { $, $$, boardB, clamp, emitStudyEvent, isA, M, sceneA, selLayer, store } from './state.js';
import { renderModeAFrame } from './modeA/engine.js';
import { frameIndexAt, selectFrame, stopTransition, transState } from './modeB/inspector.js';
import { updatePlayhead } from './timeline.js';
import { renderStudyTargetOverlay } from './study.js';

const activeDur = () => (isA() ? sceneA()?.dur || 5 : boardB()?.dur || 10);

export function syncVideos() {
  return $$('video[data-sync]').filter(
    (v) => !v.closest('[hidden]') && Boolean(v.getAttribute('src')) && !(v.id === 'vRender' && M().render.state === 'running')
  );
}

export function seek(t) {
  const m = M();
  const dur = activeDur();
  m.t = clamp(t, 0, dur);

  if (isA()) {
    renderModeAFrame(m.t);
  }
  for (const v of syncVideos()) {
    if (v.readyState >= 1) {
      const d = v.duration || dur;
      try {
        v.currentTime = clamp(m.t, 0, Math.max(0, d - 0.03));
      } catch (_) {}
    }
  }
  onTimeUpdate();
}

function onTimeUpdate() {
  const m = M();
  updatePlayhead();
  if (isA()) renderStudyTargetOverlay();
  if (!isA() && m.step === 'edit') {
    const k = frameIndexAt(m.t);
    if (k !== m.sel) {
      selectFrame(k, { seekTo: false });
    }
  }
}

export function play() {
  const m = M();
  const dur = activeDur();
  if (m.render.state === 'running' && m.step === 'render') return;
  if (m.t >= dur - 0.05) seek(0);
  store.playing = true;
  emitStudyEvent('preview_play', { mode: store.mode, step: m.step });
  for (const v of syncVideos()) {
    v.playbackRate = store.rate;
    try {
      if (Math.abs(v.currentTime - m.t) > 0.12) v.currentTime = m.t;
    } catch (_) {}
    v.play().catch(() => {});
  }
  $('#play').innerHTML = ic('pause', 18);
  $('#play').setAttribute('aria-label', 'Pause');
}

export function pause() {
  store.playing = false;
  $$('video[data-sync]').forEach((v) => v.pause());
  $('#play').innerHTML = ic('play', 18);
  $('#play').setAttribute('aria-label', 'Play');
}

let lastTime = performance.now();
let tickFrame = 0;

export function startLoop(onRenderVisualTick) {
  function loop(now) {
    const dt = Math.min(0.1, (now - lastTime) / 1000);
    lastTime = now;
    tickFrame++;

    if (store.project) {
      const m = M();
      const dur = activeDur();

      if (store.playing) {
        if (isA() && m.step !== 'render') {
          // Master clock drives the live Mode A motion engine cleanly at 60fps
          m.t += dt * store.rate;
          if (m.t >= dur) {
            if (store.loop) m.t = 0;
            else {
              m.t = dur;
              pause();
            }
          }
          renderModeAFrame(m.t);
          for (const v of syncVideos()) {
            if (v.readyState >= 2) {
              if (Math.abs(v.currentTime - m.t) > 0.18) {
                try {
                  v.currentTime = clamp(m.t, 0, Math.max(0, (v.duration || dur) - 0.03));
                } catch (_) {}
              }
              if (v.paused && store.playing) v.play().catch(() => {});
            }
          }
          onTimeUpdate();
        } else {
          const vids = syncVideos();
          const mv = vids[0];
          if (mv && mv.readyState >= 2) {
            const t = mv.currentTime;
            const end = Math.min(dur, mv.duration || dur) - 0.06;
            if (mv.ended || t >= end) {
              if (store.loop) {
                seek(0);
                vids.forEach((v) => v.play().catch(() => {}));
              } else {
                pause();
                seek(dur);
              }
            } else {
              m.t = t;
              vids.slice(1).forEach((v) => {
                if (Math.abs(v.currentTime - t) > 0.14) v.currentTime = t;
                if (v.paused) v.play().catch(() => {});
              });
              onTimeUpdate();
            }
          } else {
            m.t += dt * store.rate;
            if (m.t >= dur) {
              if (store.loop) m.t = 0;
              else {
                m.t = dur;
                pause();
              }
            }
            onTimeUpdate();
          }
        }
      }

      // Mode A mini render card loops selected layer's [start, end]
      if (store.mode === 'motion' && store.ui.motion.live && sceneA()?.last_render_url) {
        const v = $('#vAcard');
        const L = selLayer();
        if (L && v && !v.paused && (v.currentTime >= L.end - 0.05 || v.currentTime < L.start - 0.1)) {
          try {
            v.currentTime = L.start + 0.01;
          } catch (_) {}
        }
      }

      // Mode B transition clip player
      if (transState) {
        const v = $('#vBtrans');
        if (v && (v.currentTime >= transState.b - 0.02 || v.ended)) {
          v.pause();
          stopTransition();
        }
      }

      onRenderVisualTick?.(tickFrame);
    }

    requestAnimationFrame(loop);
  }
  requestAnimationFrame(loop);
}
