/** Mode A direct-manipulation overlay: Move, Reshape Bezier, Freehand Draw Path, and Timing dots. */

import { $, $$, beginEdit, cancelEdit, clamp, commitEdit, esc, isBaseline, layerKeys, notify, sceneA, selLayer, store, toast } from '../state.js';
import { ic } from '../icons.js';
import { bezEase, bezPoint, renderModeAFrame } from './engine.js';
import { renderStudyTargetOverlay } from '../study.js';

const HANDLES = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];
let drawnPts = [];

export function buildAOverlay() {
  const ov = $('#aOverlay');
  if (!ov) return;
  ov.innerHTML = `
    <div class="draw-capture" id="aDraw" hidden></div>
    <svg class="ov-svg" id="aSvg"></svg>
    <div class="ghost" id="aGhost"></div>
    <div class="bbox" id="aBox">
      <span class="bb-label" id="aBoxLabel"></span>
      ${HANDLES.map((h) => `<span class="hd" data-h="${h}"></span>`).join('')}
    </div>
    <div id="aCps">${[0, 1, 2, 3].map((i) => `<span class="cp${i === 0 || i === 3 ? ' end' : ''}" data-i="${i}" title="${i === 0 ? 'Path start' : i === 3 ? 'Path end' : 'Curve handle'}"></span>`).join('')}</div>
    <div id="aDots"></div>
    <div class="tip" id="aTip"></div>
    <div class="ov-note" id="aNote" hidden></div>`;

  $('#aBox').addEventListener('pointerdown', (e) => {
    const h = e.target.dataset.h;
    dragABox(e, h || 'move');
  });
  $$('#aCps .cp').forEach((cp) => cp.addEventListener('pointerdown', dragCp));
  $('#aDraw').addEventListener('pointerdown', drawTrajectory);
  updateAOverlay();
}

export function updateAOverlay() {
  renderStudyTargetOverlay();
  const ov = $('#aOverlay');
  if (!ov || !$('#aBox')) return;
  const m = store.ui.motion;
  const L = selLayer();
  const show = m.step === 'edit' && Boolean(L) && !isBaseline();
  ov.hidden = !show;
  if (!show) return;

  const W = ov.clientWidth;
  const H = ov.clientHeight;
  if (!W) return;

  const vis = L.visible;
  const box = $('#aBox');
  const note = $('#aNote');
  const tip = $('#aTip');
  const svg = $('#aSvg');
  const drawCap = $('#aDraw');

  drawCap.hidden = !(vis && m.tool === 'draw');
  note.hidden = vis;
  if (!vis) note.innerHTML = ic('eyeOff', 16) + esc(L.name) + ' is hidden';

  const B = L.box;
  Object.assign(box.style, { left: B.x + '%', top: B.y + '%', width: B.w + '%', height: B.h + '%', display: vis ? '' : 'none' });
  box.classList.toggle('is-locked', L.locked);
  box.classList.toggle('no-drag', m.tool !== 'move');
  box.style.opacity = m.tool === 'move' ? 1 : 0.45;
  $('#aBoxLabel').innerHTML = (L.locked ? ic('lock', 12) : '') + esc(L.name);

  const B0 = L.box0 || B;
  const moved = Math.abs(B0.x - B.x) + Math.abs(B0.y - B.y) + Math.abs(B0.w - B.w) + Math.abs(B0.h - B.h) > 0.4;
  const gh = $('#aGhost');
  Object.assign(gh.style, { left: B0.x + '%', top: B0.y + '%', width: B0.w + '%', height: B0.h + '%', display: vis && moved ? '' : 'none' });

  const px = (p) => [(p[0] / 100) * W, (p[1] / 100) * H];
  let s = `<defs><marker id="arrHead" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M1 1l8 4-8 4z" fill="var(--path)"/></marker></defs>`;

  if (vis && L.path && L.path.length === 4) {
    const P = L.path.map(px);
    s += `<path d="M${P[0]} C${P[1]} ${P[2]} ${P[3]}" fill="none" stroke="var(--path)" stroke-width="${m.tool === 'shape' || m.tool === 'draw' ? 2.5 : 1.9}" stroke-dasharray="6 5" opacity="${m.tool === 'move' ? 0.78 : 1}" marker-end="url(#arrHead)"/>`;
    if (m.tool === 'shape') {
      s += `<line x1="${P[0][0]}" y1="${P[0][1]}" x2="${P[1][0]}" y2="${P[1][1]}" stroke="var(--path)" stroke-width="1" opacity=".7"/>
            <line x1="${P[3][0]}" y1="${P[3][1]}" x2="${P[2][0]}" y2="${P[2][1]}" stroke="var(--path)" stroke-width="1" opacity=".7"/>`;
    }
  }

  // Active freehand drawn preview stroke
  if (drawnPts.length > 1) {
    const dStr = drawnPts.map((pt, i) => `${i === 0 ? 'M' : 'L'}${(pt[0] / 100) * W} ${(pt[1] / 100) * H}`).join(' ');
    s += `<path d="${dStr}" fill="none" stroke="#FFFFFF" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" opacity="0.9"/>`;
  }

  if (vis && (L.props?.orbit || 0) > 0 && m.tool === 'move') {
    const cx = ((B.x + B.w / 2) / 100) * W;
    const cy = ((B.y + B.h / 2) / 100) * H;
    const rx = (B.w / 100) * W * 0.62;
    const ry = rx * 0.3;
    const a = (L.props.orbit * Math.PI) / 180;
    s += `<g transform="rotate(${-L.props.orbit * 0.25} ${cx} ${cy})"><ellipse cx="${cx}" cy="${cy}" rx="${rx}" ry="${ry}" fill="none" stroke="var(--path)" stroke-width="1.2" stroke-dasharray="2 4" opacity=".85"/><circle cx="${cx + Math.cos(a) * rx}" cy="${cy - Math.sin(a) * ry}" r="4" fill="var(--path)"/></g>`;
  }

  if (vis && moved) {
    const c0 = [((B0.x + B0.w / 2) / 100) * W, ((B0.y + B0.h / 2) / 100) * H];
    const c1 = [((B.x + B.w / 2) / 100) * W, ((B.y + B.h / 2) / 100) * H];
    s += `<line x1="${c0[0]}" y1="${c0[1]}" x2="${c1[0]}" y2="${c1[1]}" stroke="rgba(255,255,255,.75)" stroke-width="1.2" stroke-dasharray="3 3"/><circle cx="${c0[0]}" cy="${c0[1]}" r="2.5" fill="rgba(255,255,255,.85)"/>`;
  }

  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.innerHTML = s;

  const cps = $$('#aCps .cp');
  cps.forEach((cp, i) => {
    const showCp = vis && L.path && m.tool === 'shape';
    cp.style.display = showCp ? '' : 'none';
    if (showCp) {
      cp.style.left = L.path[i][0] + '%';
      cp.style.top = L.path[i][1] + '%';
    }
  });

  const dots = $('#aDots');
  if (vis && L.path && m.tool === 'timing') {
    const e = bezEase(L.props.bez);
    const N = 10;
    const keys = layerKeys(L);
    const t0 = keys[0];
    const t1 = keys[keys.length - 1];
    dots.innerHTML = Array.from({ length: N + 1 }, (_, i) => {
      const p = bezPoint(L.path, e(i / N));
      const lab = i === 0 ? `${t0.toFixed(2)} s` : i === N ? `${t1.toFixed(2)} s` : '';
      return `<span class="tdot${lab ? ' lbl' : ''}" style="left:${p[0]}%;top:${p[1]}%" data-l="${lab}"></span>`;
    }).join('');
  } else {
    dots.innerHTML = '';
  }

  tip.hidden = !vis;
  if (vis) {
    let tx;
    let ty;
    let txt;
    if (m.tool === 'move') {
      txt = L.locked ? 'Layer is locked' : 'Drag to move · handles resize';
      tx = B.x + B.w;
      ty = B.y;
    } else if (m.tool === 'shape') {
      txt = 'Drag handles to reshape Bezier trajectory';
      const p = L.path ? L.path[3] : [B.x + B.w, B.y];
      tx = p[0];
      ty = p[1];
    } else if (m.tool === 'draw') {
      txt = 'Sketch a freehand motion arrow anywhere on canvas';
      tx = 50;
      ty = 4;
    } else {
      txt = 'Dots = equal time steps · spacing follows easing';
      tx = 50;
      ty = 4;
    }
    tip.textContent = txt;
    const tw = (tip.offsetWidth / W) * 100;
    const left = clamp(tx - tw / 2, 1, 99 - tw);
    let top = ty - 9;
    if (top < 2) top = ty + 4;
    tip.style.left = left + '%';
    tip.style.top = top + '%';
  }
}

function dragABox(e, kind) {
  const m = store.ui.motion;
  const L = selLayer();
  if (!L || m.tool !== 'move' || m.step !== 'edit') return;
  e.preventDefault();
  e.stopPropagation();
  if (L.locked) {
    toast(`${L.name} is locked. Unlock it in the Layers list to edit.`);
    return;
  }
  const R = $('#aOverlay').getBoundingClientRect();
  const sx = e.clientX;
  const sy = e.clientY;
  const b0 = { ...L.box };
  const p0 = L.path ? L.path.map((p) => [...p]) : null;
  const tgt = e.currentTarget;
  beginEdit();
  tgt.setPointerCapture(e.pointerId);

  const mv = (ev) => {
    const dx = ((ev.clientX - sx) / R.width) * 100;
    const dy = ((ev.clientY - sy) / R.height) * 100;
    const b = { ...b0 };
    if (kind === 'move') {
      b.x = clamp(b0.x + dx, -b0.w / 2, 100 - b0.w / 2);
      b.y = clamp(b0.y + dy, -b0.h / 2, 100 - b0.h / 2);
      if (p0) L.path = p0.map((p) => [p[0] + (b.x - b0.x), p[1] + (b.y - b0.y)]);
    } else {
      if (kind.includes('w')) {
        const nx = clamp(b0.x + dx, -30, b0.x + b0.w - 4);
        b.w = b0.w + (b0.x - nx);
        b.x = nx;
      }
      if (kind.includes('e')) b.w = clamp(b0.w + dx, 4, 130);
      if (kind.includes('n')) {
        const ny = clamp(b0.y + dy, -30, b0.y + b0.h - 4);
        b.h = b0.h + (b0.y - ny);
        b.y = ny;
      }
      if (kind.includes('s')) b.h = clamp(b0.h + dy, 4, 130);
    }
    L.box = b;
    renderModeAFrame(m.t);
    updateAOverlay();
    notify('pos');
  };
  const up = () => {
    tgt.removeEventListener('pointermove', mv);
    tgt.removeEventListener('pointerup', up);
    tgt.removeEventListener('pointercancel', up);
    commitEdit();
  };
  tgt.addEventListener('pointermove', mv);
  tgt.addEventListener('pointerup', up);
  tgt.addEventListener('pointercancel', up);
}

function dragCp(e) {
  const L = selLayer();
  if (!L) return;
  e.preventDefault();
  e.stopPropagation();
  if (L.locked) {
    toast(`${L.name} is locked.`);
    return;
  }
  const i = +e.currentTarget.dataset.i;
  const R = $('#aOverlay').getBoundingClientRect();
  const tgt = e.currentTarget;
  beginEdit();
  tgt.setPointerCapture(e.pointerId);

  const mv = (ev) => {
    L.path[i] = [
      clamp(((ev.clientX - R.left) / R.width) * 100, -10, 110),
      clamp(((ev.clientY - R.top) / R.height) * 100, -10, 110),
    ];
    renderModeAFrame(store.ui.motion.t);
    updateAOverlay();
  };
  const up = () => {
    tgt.removeEventListener('pointermove', mv);
    tgt.removeEventListener('pointerup', up);
    tgt.removeEventListener('pointercancel', up);
    commitEdit();
  };
  tgt.addEventListener('pointermove', mv);
  tgt.addEventListener('pointerup', up);
  tgt.addEventListener('pointercancel', up);
}

/** Fit a smooth 4-point Cubic Bezier to a freehand stroke (Notational Animating). */
function fitCubicBezier(pts) {
  const n = pts.length;
  const p0 = pts[0];
  const p3 = pts[n - 1];
  const p1 = pts[Math.floor((n - 1) * 0.33)] || p0;
  const p2 = pts[Math.floor((n - 1) * 0.66)] || p3;
  // Pull control points slightly outward so the Bezier passes closely through p1 & p2
  const c1 = [clamp(p1[0] * 1.15 - p0[0] * 0.15, -10, 110), clamp(p1[1] * 1.15 - p0[1] * 0.15, -10, 110)];
  const c2 = [clamp(p2[0] * 1.15 - p3[0] * 0.15, -10, 110), clamp(p2[1] * 1.15 - p3[1] * 0.15, -10, 110)];
  return [p0, c1, c2, p3].map((p) => [Math.round(p[0] * 10) / 10, Math.round(p[1] * 10) / 10]);
}

function drawTrajectory(e) {
  const L = selLayer();
  if (!L || store.ui.motion.tool !== 'draw') return;
  if (L.locked) {
    toast(`${L.name} is locked.`);
    return;
  }
  e.preventDefault();
  const R = $('#aOverlay').getBoundingClientRect();
  const tgt = e.currentTarget;
  const toPct = (ev) => [
    clamp(((ev.clientX - R.left) / R.width) * 100, 0, 100),
    clamp(((ev.clientY - R.top) / R.height) * 100, 0, 100),
  ];
  drawnPts = [toPct(e)];
  beginEdit();
  tgt.setPointerCapture(e.pointerId);

  const mv = (ev) => {
    const pt = toPct(ev);
    const last = drawnPts[drawnPts.length - 1];
    if (Math.hypot(pt[0] - last[0], pt[1] - last[1]) > 1.2) {
      drawnPts.push(pt);
      updateAOverlay();
    }
  };
  const up = () => {
    tgt.removeEventListener('pointermove', mv);
    tgt.removeEventListener('pointerup', up);
    tgt.removeEventListener('pointercancel', up);
    if (drawnPts.length >= 2) {
      L.path = fitCubicBezier(drawnPts);
      L.box.x = clamp(L.path[0][0] - L.box.w / 2, -20, 100);
      L.box.y = clamp(L.path[0][1] - L.box.h / 2, -20, 100);
      drawnPts = [];
      commitEdit();
      renderModeAFrame(store.ui.motion.t);
      updateAOverlay();
      notify('inspector');
      toast(`Trajectory drawn for ${L.name}`);
    } else {
      cancelEdit();
      drawnPts = [];
      updateAOverlay();
    }
  };
  tgt.addEventListener('pointermove', mv);
  tgt.addEventListener('pointerup', up);
  tgt.addEventListener('pointercancel', up);
}
