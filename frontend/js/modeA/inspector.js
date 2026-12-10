/** Mode A Inspector: motion presets, Bezier easing curve editor, layer style, V2V settings, render loop card. */

import { $, $$, beginEdit, clamp, commitEdit, EASE, notify, sceneA, selLayer, store, toast } from '../state.js';
import { renderModeAFrame, resetSandboxCache } from './engine.js';
import { updateAOverlay } from './overlay.js';

const CV = { x0: 16, x1: 224, y0: 94, y1: 14 };
const bx = (v) => CV.x0 + v * (CV.x1 - CV.x0);
const by = (v) => CV.y0 - v * (CV.y0 - CV.y1);

export function setRange(el, v) {
  if (!el) return;
  el.value = v;
  const p = ((v - el.min) / (el.max - el.min)) * 100;
  el.style.setProperty('--p', clamp(p, 0, 100) + '%');
}

export function syncPosInputs() {
  const L = selLayer();
  if (!L) return;
  if (document.activeElement !== $('#aPosX')) $('#aPosX').value = (L.box.x + L.box.w / 2).toFixed(1);
  if (document.activeElement !== $('#aPosY')) $('#aPosY').value = (L.box.y + L.box.h / 2).toFixed(1);
  if ($('#aStart') && document.activeElement !== $('#aStart')) $('#aStart').value = L.start.toFixed(2);
  if ($('#aEnd') && document.activeElement !== $('#aEnd')) $('#aEnd').value = L.end.toFixed(2);
}

export function drawEasingCurve() {
  const L = selLayer();
  if (!L) return;
  const [a, b, c, d] = L.props.bez || [0.42, 0, 0.58, 1];
  const svg = $('#aCurve');
  let g = '';
  for (let i = 0; i <= 4; i++) {
    g += `<line x1="${bx(i / 4)}" y1="${CV.y1}" x2="${bx(i / 4)}" y2="${CV.y0}" stroke="var(--line)" stroke-width="1"/>
          <line x1="${CV.x0}" y1="${by(i / 4)}" x2="${CV.x1}" y2="${by(i / 4)}" stroke="var(--line)" stroke-width="1"/>`;
  }
  svg.innerHTML =
    g +
    `<line x1="${bx(0)}" y1="${by(0)}" x2="${bx(1)}" y2="${by(1)}" stroke="var(--line-strong)" stroke-dasharray="3 4"/>
     <line x1="${bx(0)}" y1="${by(0)}" x2="${bx(a)}" y2="${by(b)}" stroke="var(--select)" stroke-width="1.2"/>
     <line x1="${bx(1)}" y1="${by(1)}" x2="${bx(c)}" y2="${by(d)}" stroke="var(--select)" stroke-width="1.2"/>
     <path d="M${bx(0)} ${by(0)} C${bx(a)} ${by(b)} ${bx(c)} ${by(d)} ${bx(1)} ${by(1)}" fill="none" stroke="var(--accent)" stroke-width="2.6" stroke-linecap="round"/>
     <circle cx="${bx(0)}" cy="${by(0)}" r="3.5" fill="var(--accent)"/><circle cx="${bx(1)}" cy="${by(1)}" r="3.5" fill="var(--accent)"/>
     <circle class="h" data-h="1" cx="${bx(a)}" cy="${by(b)}" r="7" fill="var(--select)" stroke="var(--surface)" stroke-width="2.5"/>
     <circle class="h" data-h="2" cx="${bx(c)}" cy="${by(d)}" r="7" fill="var(--select)" stroke="var(--surface)" stroke-width="2.5"/>`;
  $('#aBezTxt').textContent = `cubic-bezier(${[a, b, c, d].map((v) => +Number(v).toFixed(2)).join(', ')})`;
}

export function renderModeAInspector() {
  const sc = sceneA();
  const L = selLayer();
  if (!sc || !L) return;
  const P = L.props;
  const m = store.ui.motion;

  const chip = $('#aSelChip');
  chip.style.setProperty('--c', L.color);
  $('span', chip).textContent = L.name;
  $('#aDelLayer').disabled = L.kind === 'camera' || sc.layers.length <= 1;

  syncPosInputs();
  $$('#aPresets .pchip').forEach((b) => b.classList.toggle('is-on', b.dataset.preset === (P.preset || 'none')));
  setRange($('#aStretch'), P.stretch);
  $('#aStretchO').textContent = P.stretch.toFixed(2).replace(/0$/, '') + '×';
  setRange($('#aOrbit'), P.orbit);
  $('#aOrbitO').textContent = Math.round(P.orbit) + '°';
  setRange($('#aSpeed'), P.speed);
  $('#aSpeedO').textContent = P.speed.toFixed(2).replace(/0$/, '') + '×';
  $('#aEasing').value = P.easing || 'inout';
  drawEasingCurve();

  const styleWrap = $('#aStyleWrap');
  styleWrap.hidden = L.kind === 'camera';
  $('#aFillColor').value = normalizeHex(L.style?.fill || L.color || '#38C6CD');
  $('#aShapeSel').hidden = L.kind !== 'shape' && L.kind !== 'code_element';
  $('#aShapeSel').value = L.style?.shape || 'circle';
  const txtWrap = $('#aTextWrap');
  txtWrap.hidden = L.kind !== 'text';
  if (L.kind === 'text' && document.activeElement !== $('#aTextVal')) {
    $('#aTextVal').value = L.style?.text || L.name;
  }

  $('#aLayerLoop').checked = Boolean(P.loop);
  $('#aLive').checked = m.live;
  $('#aQuality').value = sc.quality || 'fast';
  $('#aRenderer').value = sc.renderer;
  setRange($('#aStruct'), sc.structure);
  $('#aStructO').textContent = sc.structure.toFixed(2);
  if (document.activeElement !== $('#aPrompt')) $('#aPrompt').value = sc.prompt || '';
  $('#aPromptN').textContent = `${(sc.prompt || '').length}/200`;
  if (document.activeElement !== $('#aSeed')) $('#aSeed').value = sc.seed;

  updateRenderPreviewCard(false);
}

function normalizeHex(c) {
  return /^#[0-9a-fA-F]{6}$/.test(c) ? c : '#38C6CD';
}

export function updateRenderPreviewCard(reseek) {
  const sc = sceneA();
  const L = selLayer();
  if (!sc || !L) return;
  const m = store.ui.motion;
  const v = $('#vAcard');
  const wrap = $('#aMiniWrap');
  wrap.classList.toggle('wide', sc.width >= sc.height);

  $('#aCardTag').textContent = `${L.name} · ${L.start.toFixed(2)}–${L.end.toFixed(2)} s`;
  const note = $('#aCardNote');

  if (!sc.last_render_url) {
    v.pause();
    v.removeAttribute('src');
    note.hidden = false;
    note.textContent = 'No V2V render yet';
    $('#aCardHint').textContent = 'Edit motion first, then click Approve & Render to generate a realistic V2V video.';
    return;
  }

  if (v.getAttribute('src') !== sc.last_render_url) {
    v.setAttribute('src', sc.last_render_url);
    v.load();
  }
  note.hidden = L.visible;
  note.textContent = L.visible ? '' : `${L.name} is hidden`;
  $('#aCardHint').textContent = m.live
    ? 'Loops this layer’s time range from the last V2V render so you can judge it before re-rendering.'
    : 'Live render card is off. Turn it on to loop this layer’s slice from the last V2V render.';

  if (reseek) {
    try {
      v.currentTime = L.start + 0.01;
    } catch (_) {}
  }
  if (m.live && store.mode === 'motion' && L.visible) v.play().catch(() => {});
  else v.pause();
}

export function bindModeAInspectorEvents(onNeedFullRefresh) {
  const rng = (id, fn) => {
    const el = $(id);
    el.addEventListener('pointerdown', beginEdit);
    el.addEventListener('keydown', beginEdit);
    el.addEventListener('input', () => {
      beginEdit();
      fn(+el.value);
    });
    el.addEventListener('change', () => commitEdit());
  };

  rng('#aStretch', (v) => {
    const L = selLayer();
    const o = L.props.stretch || 1;
    const cy = L.box.y + L.box.h / 2;
    L.box.h = clamp((L.box.h * v) / o, 4, 140);
    L.box.y = cy - L.box.h / 2;
    L.props.stretch = v;
    renderModeAInspector();
    renderModeAFrame(store.ui.motion.t);
    updateAOverlay();
  });

  rng('#aOrbit', (v) => {
    selLayer().props.orbit = v;
    renderModeAInspector();
    renderModeAFrame(store.ui.motion.t);
    updateAOverlay();
  });

  rng('#aSpeed', (v) => {
    selLayer().props.speed = v;
    renderModeAInspector();
    renderModeAFrame(store.ui.motion.t);
    updateAOverlay();
    notify('timeline');
  });

  rng('#aStruct', (v) => {
    sceneA().structure = v;
    $('#aStructO').textContent = v.toFixed(2);
    setRange($('#aStruct'), v);
  });

  $('#aPresets').addEventListener('click', (e) => {
    const btn = e.target.closest('.pchip[data-preset]');
    if (!btn) return;
    beginEdit();
    selLayer().props.preset = btn.dataset.preset;
    commitEdit();
    renderModeAInspector();
    renderModeAFrame(store.ui.motion.t);
    toast(`Motion preset → ${btn.dataset.preset}`);
  });

  $('#aEasing').addEventListener('change', (e) => {
    beginEdit();
    const P = selLayer().props;
    P.easing = e.target.value;
    if (EASE[P.easing]) P.bez = [...EASE[P.easing]];
    commitEdit();
    drawEasingCurve();
    renderModeAFrame(store.ui.motion.t);
    updateAOverlay();
  });

  $('#aCurve').addEventListener('pointerdown', (e) => {
    const h = e.target.closest('.h');
    if (!h) return;
    e.preventDefault();
    const svg = $('#aCurve');
    const P = selLayer().props;
    const k = +h.dataset.h;
    beginEdit();
    svg.setPointerCapture(e.pointerId);
    const mv = (ev) => {
      const R = svg.getBoundingClientRect();
      const vx = ((ev.clientX - R.left) / R.width) * 240;
      const vy = ((ev.clientY - R.top) / R.height) * 108;
      const x = clamp((vx - CV.x0) / (CV.x1 - CV.x0), 0, 1);
      const y = clamp((CV.y0 - vy) / (CV.y0 - CV.y1), -0.15, 1.15);
      if (k === 1) {
        P.bez[0] = x;
        P.bez[1] = y;
      } else {
        P.bez[2] = x;
        P.bez[3] = y;
      }
      P.easing = 'cubic';
      $('#aEasing').value = 'cubic';
      drawEasingCurve();
      renderModeAFrame(store.ui.motion.t);
      updateAOverlay();
    };
    const up = () => {
      svg.removeEventListener('pointermove', mv);
      svg.removeEventListener('pointerup', up);
      svg.removeEventListener('pointercancel', up);
      commitEdit();
    };
    svg.addEventListener('pointermove', mv);
    svg.addEventListener('pointerup', up);
    svg.addEventListener('pointercancel', up);
  });

  const bindPos = (id, axis) => {
    const el = $(id);
    el.addEventListener('focus', beginEdit);
    el.addEventListener('change', () => {
      beginEdit();
      const L = selLayer();
      const v = +el.value;
      if (!Number.isFinite(v)) return;
      const b = L.box;
      const o = axis === 'x' ? b.x + b.w / 2 : b.y + b.h / 2;
      const d = clamp(v, 0, 100) - o;
      if (axis === 'x') b.x += d;
      else b.y += d;
      if (L.path) L.path = L.path.map((p) => (axis === 'x' ? [p[0] + d, p[1]] : [p[0], p[1] + d]));
      commitEdit();
      syncPosInputs();
      renderModeAFrame(store.ui.motion.t);
      updateAOverlay();
    });
  };
  bindPos('#aPosX', 'x');
  bindPos('#aPosY', 'y');

  const bindTime = (id, edge) => {
    const el = $(id);
    if (!el) return;
    el.addEventListener('focus', beginEdit);
    el.addEventListener('change', () => {
      beginEdit();
      const sc = sceneA();
      const L = selLayer();
      const v = +el.value;
      if (!Number.isFinite(v) || !L || !sc) return;
      const oldStart = L.start;
      const oldEnd = L.end;
      if (edge === 'start') L.start = +clamp(v, 0, L.end - 0.2).toFixed(2);
      else L.end = +clamp(v, L.start + 0.2, sc.dur).toFixed(2);
      const oldSpan = Math.max(0.05, oldEnd - oldStart);
      const newSpan = Math.max(0.05, L.end - L.start);
      L.base = (Array.isArray(L.base) && L.base.length >= 2 ? L.base : [oldStart, oldEnd]).map((b) =>
        +(L.start + clamp((b - oldStart) / oldSpan, 0, 1) * newSpan).toFixed(2)
      );
      commitEdit();
      syncPosInputs();
      renderModeAFrame(store.ui.motion.t);
      updateAOverlay();
      notify('left');
      notify('timeline');
    });
  };
  bindTime('#aStart', 'start');
  bindTime('#aEnd', 'end');

  $('#aFillColor').addEventListener('input', (e) => {
    beginEdit();
    const L = selLayer();
    L.color = e.target.value;
    L.style.fill = e.target.value;
    renderModeAFrame(store.ui.motion.t);
    notify('left');
    notify('timeline');
  });
  $('#aFillColor').addEventListener('change', () => commitEdit());

  $('#aShapeSel').addEventListener('change', (e) => {
    beginEdit();
    selLayer().style.shape = e.target.value;
    commitEdit();
    renderModeAFrame(store.ui.motion.t);
  });

  $('#aTextVal').addEventListener('focus', beginEdit);
  $('#aTextVal').addEventListener('input', (e) => {
    const L = selLayer();
    L.style.text = e.target.value;
    L.name = e.target.value.slice(0, 22) || 'Text';
    renderModeAFrame(store.ui.motion.t);
    notify('left');
  });
  $('#aTextVal').addEventListener('blur', () => commitEdit());

  $('#aLayerLoop').addEventListener('change', (e) => {
    beginEdit();
    selLayer().props.loop = e.target.checked;
    commitEdit();
    renderModeAFrame(store.ui.motion.t);
  });

  $('#aLive').addEventListener('change', (e) => {
    store.ui.motion.live = e.target.checked;
    updateRenderPreviewCard(true);
  });

  $('#aQuality').addEventListener('change', (e) => {
    beginEdit();
    sceneA().quality = e.target.value;
    commitEdit();
    toast(`V2V render preset → ${e.target.selectedOptions[0].textContent}`);
  });

  $('#aRenderer').addEventListener('change', (e) => {
    beginEdit();
    const sc = sceneA();
    sc.renderer = e.target.value;
    if (sc.renderer === 'code_sandbox' && !sc.code) {
      sc.code = `export function render(ctx, t, dur, state) {\n  const W = ctx.canvas.width, H = ctx.canvas.height;\n  ctx.fillStyle = state.bg_color || '#0F1518';\n  ctx.fillRect(0, 0, W, H);\n  for (const L of state.layers) {\n    if (!L.visible || L.kind === 'camera' || t < L.start || t > L.end) continue;\n    state.drawDefaultLayer(ctx, L, state.evalLayer(L, t), W, H);\n  }\n}`;
    }
    resetSandboxCache();
    commitEdit();
    onNeedFullRefresh();
    toast(`Engine switched to ${sc.renderer === 'code_sandbox' ? 'Code Sandbox' : '2D Canvas Composer'}`);
  });

  $('#aPrompt').addEventListener('focus', beginEdit);
  $('#aPrompt').addEventListener('input', (e) => {
    sceneA().prompt = e.target.value;
    $('#aPromptN').textContent = `${e.target.value.length}/200`;
  });
  $('#aPrompt').addEventListener('blur', () => commitEdit());

  $('#aSeed').addEventListener('focus', beginEdit);
  $('#aSeed').addEventListener('change', (e) => {
    sceneA().seed = Math.round(+e.target.value) || 0;
    commitEdit();
  });
  $('#aSeedRnd').addEventListener('click', () => {
    beginEdit();
    sceneA().seed = Math.floor(Math.random() * 99999);
    $('#aSeed').value = sceneA().seed;
    commitEdit();
  });

  $('#aDelLayer').addEventListener('click', () => {
    const sc = sceneA();
    const L = selLayer();
    if (!L || L.kind === 'camera' || sc.layers.length <= 1) return;
    beginEdit();
    sc.layers = sc.layers.filter((x) => x.id !== L.id);
    store.ui.motion.sel = sc.layers[0].id;
    commitEdit();
    onNeedFullRefresh();
    toast(`Deleted layer "${L.name}"`);
  });
}
