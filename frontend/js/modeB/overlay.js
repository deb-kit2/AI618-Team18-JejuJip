/** Mode B interactive keyframe overlay: Select subject, Move subject with ghost vector, Edit region popover. */

import { $, $$, beginEdit, clamp, commitEdit, curFrame, notify, store, toast } from '../state.js';
import { ic } from '../icons.js';
import { renderStudyTargetOverlay } from '../study.js';

const HANDLES = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];

export function addFrameNote(f, k, label) {
  if (!f.notes) f.notes = [];
  const i = k === 'region' ? -1 : f.notes.findIndex((n) => n.k === k);
  if (i >= 0) f.notes[i].label = label;
  else f.notes.push({ k, label });
  f.updated = false;
}

export function showFrameImage() {
  const f = curFrame();
  if (!f) return;
  const img = $('#bImg');
  const srcWithVer = f.src + (f.version > 1 ? `?v=${f.version}` : '');
  if (img.getAttribute('src') !== srcWithVer) img.src = srcWithVer;
  img.style.filter = f.inserted ? 'grayscale(.6) brightness(.75)' : '';
  const nPending = (f.notes || []).length;
  $('#bCap').innerHTML = `Keyframe ${store.ui.keyframes.sel + 1} <span class="cap-sub">${f.t.toFixed(3)} s${nPending ? ` · ${nPending} pending` : ''}</span>`;
  $('#bOutCap').textContent = `Last render at ${f.t.toFixed(3)} s`;
  renderStudyTargetOverlay();
}

export function buildBOverlay() {
  const ov = $('#bOverlay');
  if (!ov) return;
  ov.innerHTML = `
    <div class="draw-capture" id="bDraw"></div>
    <svg class="ov-svg" id="bSvg"></svg>
    <div class="ghost" id="bGhost"></div>
    <div class="bbox" id="bBox">
      <span class="bb-label" id="bBoxLabel"></span>
      ${HANDLES.map((h) => `<span class="hd" data-h="${h}"></span>`).join('')}
    </div>
    <div class="tip" id="bTip"></div>
    <div class="pop" id="bPop">
      <input id="bPopIn" type="text" placeholder="Describe change, e.g. red jacket" aria-label="Region edit">
      <button type="button" class="btn btn-primary sm" id="bPopGo">Apply</button>
    </div>
    <div class="ov-note" id="bNote" hidden></div>`;

  $('#bDraw').addEventListener('pointerdown', drawRegion);
  $('#bBox').addEventListener('pointerdown', (e) => {
    const h = e.target.dataset.h;
    const t = store.ui.keyframes.tool;
    if (h && t === 'select') return resizeRegion(e, h);
    if (t === 'move') return moveRegion(e);
    if (t === 'select') return drawRegion(e);
  });
  $('#bPopGo').addEventListener('click', applyRegionEdit);
  $('#bPopIn').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      applyRegionEdit();
    }
  });
  updateBOverlay();
}

export function updateBOverlay() {
  const ov = $('#bOverlay');
  if (!ov || !$('#bBox')) return;
  const m = store.ui.keyframes;
  const f = curFrame();
  ov.hidden = m.step !== 'edit' || !f;
  if (ov.hidden) return;

  const W = ov.clientWidth;
  const H = ov.clientHeight;
  if (!W) return;

  const r = f.region;
  const box = $('#bBox');
  const tip = $('#bTip');
  const pop = $('#bPop');
  const note = $('#bNote');
  const gh = $('#bGhost');

  $('#bDraw').style.display = m.tool === 'select' ? '' : 'none';
  note.hidden = !f.inserted;
  if (f.inserted) note.innerHTML = ic('sparkle', 15) + 'In-between · click Update frame to synthesize';

  box.style.display = r ? '' : 'none';
  if (r) {
    Object.assign(box.style, { left: r.x + '%', top: r.y + '%', width: r.w + '%', height: r.h + '%' });
    box.classList.toggle('no-drag', m.tool === 'region');
    box.classList.remove('is-locked');
    box.style.cursor = m.tool === 'move' ? 'move' : m.tool === 'select' ? 'crosshair' : 'default';
    $$('.hd', box).forEach((h) => (h.style.display = m.tool === 'select' ? '' : 'none'));
    $('#bBoxLabel').textContent = m.tool === 'region' ? 'Edit region' : r.o ? 'Subject · moved' : 'Subject';
  }

  const o = r && r.o;
  Object.assign(gh.style, o ? { display: '', left: o.x + '%', top: o.y + '%', width: r.w + '%', height: r.h + '%' } : { display: 'none' });

  let s = '';
  if (o) {
    const a = [((o.x + r.w / 2) / 100) * W, ((o.y + r.h / 2) / 100) * H];
    const b = [((r.x + r.w / 2) / 100) * W, ((r.y + r.h / 2) / 100) * H];
    s = `<line x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" stroke="rgba(255,255,255,.85)" stroke-width="1.4" stroke-dasharray="3 3"/><circle cx="${a[0]}" cy="${a[1]}" r="2.8" fill="rgba(255,255,255,.95)"/>`;
  }
  const svg = $('#bSvg');
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.innerHTML = s;

  pop.style.display = r && m.tool === 'region' ? '' : 'none';
  if (r && m.tool === 'region') {
    const pw = (280 / W) * 100;
    pop.style.left = clamp(r.x + r.w / 2 - pw / 2, 0, Math.max(0, 100 - pw)) + '%';
    const below = r.y + r.h + 2;
    pop.style.top = (below > 82 ? Math.max(0, r.y - 16) : below) + '%';
  }

  let txt = '';
  let tx = 50;
  let ty = 50;
  if (m.tool === 'select') {
    txt = r ? 'Drag anywhere to select a new region' : 'Drag on the keyframe to select a subject';
    if (r) {
      tx = r.x + r.w;
      ty = r.y + r.h + 3;
    } else {
      tx = 50;
      ty = 6;
    }
  } else if (m.tool === 'move') {
    txt = r ? 'Drag subject to reposition' : 'Use Select tool to outline a subject first';
    if (r) {
      tx = r.x + r.w + 1;
      ty = r.y + r.h * 0.72;
    } else {
      tx = 50;
      ty = 6;
    }
  } else {
    txt = r ? '' : 'Select a region first, then describe the edit';
    tx = 50;
    ty = 6;
  }

  tip.hidden = !txt;
  tip.textContent = txt;
  if (txt) {
    const tw = (tip.offsetWidth / W) * 100;
    tip.style.left = clamp(m.tool === 'move' && r ? tx : tx - tw / 2, 1, Math.max(1, 99 - tw)) + '%';
    tip.style.top = clamp(ty, 1, 92) + '%';
  }
}

function drawRegion(e) {
  if (store.ui.keyframes.tool !== 'select') return;
  e.preventDefault();
  const f = curFrame();
  if (!f) return;
  const R = $('#bOverlay').getBoundingClientRect();
  const x0 = ((e.clientX - R.left) / R.width) * 100;
  const y0 = ((e.clientY - R.top) / R.height) * 100;
  const tgt = e.currentTarget;
  beginEdit();
  tgt.setPointerCapture(e.pointerId);
  const prev = f.region;
  f.region = { x: x0, y: y0, w: 0, h: 0, o: null };

  const mv = (ev) => {
    const x = clamp(((ev.clientX - R.left) / R.width) * 100, 0, 100);
    const y = clamp(((ev.clientY - R.top) / R.height) * 100, 0, 100);
    f.region = { x: Math.min(x0, x), y: Math.min(y0, y), w: Math.abs(x - x0), h: Math.abs(y - y0), o: null };
    updateBOverlay();
  };
  const up = () => {
    tgt.removeEventListener('pointermove', mv);
    tgt.removeEventListener('pointerup', up);
    tgt.removeEventListener('pointercancel', up);
    if (f.region.w < 1.5 || f.region.h < 1.5) f.region = prev;
    updateBOverlay();
    commitEdit();
  };
  tgt.addEventListener('pointermove', mv);
  tgt.addEventListener('pointerup', up);
  tgt.addEventListener('pointercancel', up);
}

function resizeRegion(e, kind) {
  e.preventDefault();
  e.stopPropagation();
  const f = curFrame();
  if (!f?.region) return;
  const R = $('#bOverlay').getBoundingClientRect();
  const sx = e.clientX;
  const sy = e.clientY;
  const b0 = { ...f.region };
  const tgt = e.target;
  beginEdit();
  tgt.setPointerCapture(e.pointerId);

  const mv = (ev) => {
    const dx = ((ev.clientX - sx) / R.width) * 100;
    const dy = ((ev.clientY - sy) / R.height) * 100;
    const b = { ...b0 };
    if (kind.includes('w')) {
      const nx = clamp(b0.x + dx, 0, b0.x + b0.w - 2);
      b.w = b0.w + (b0.x - nx);
      b.x = nx;
    }
    if (kind.includes('e')) b.w = clamp(b0.w + dx, 2, 100 - b0.x);
    if (kind.includes('n')) {
      const ny = clamp(b0.y + dy, 0, b0.y + b0.h - 2);
      b.h = b0.h + (b0.y - ny);
      b.y = ny;
    }
    if (kind.includes('s')) b.h = clamp(b0.h + dy, 2, 100 - b0.y);
    f.region = b;
    updateBOverlay();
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

function moveRegion(e) {
  e.preventDefault();
  e.stopPropagation();
  const f = curFrame();
  const r = f?.region;
  if (!r) return;
  const R = $('#bOverlay').getBoundingClientRect();
  const sx = e.clientX;
  const sy = e.clientY;
  const x0 = r.x;
  const y0 = r.y;
  const tgt = e.currentTarget;
  beginEdit();
  tgt.setPointerCapture(e.pointerId);
  if (!r.o) r.o = { x: r.x, y: r.y };

  const mv = (ev) => {
    r.x = clamp(x0 + ((ev.clientX - sx) / R.width) * 100, 0, 100 - r.w);
    r.y = clamp(y0 + ((ev.clientY - sy) / R.height) * 100, 0, 100 - r.h);
    updateBOverlay();
  };
  const up = () => {
    tgt.removeEventListener('pointermove', mv);
    tgt.removeEventListener('pointerup', up);
    tgt.removeEventListener('pointercancel', up);
    const dx = r.x - r.o.x;
    const dy = r.y - r.o.y;
    if (Math.abs(dx) + Math.abs(dy) < 0.2) {
      r.o = null;
      f.notes = (f.notes || []).filter((n) => n.k !== 'move');
    } else {
      addFrameNote(f, 'move', `Subject moved ${dx >= 0 ? '+' : ''}${dx.toFixed(1)}%, ${dy >= 0 ? '+' : ''}${dy.toFixed(1)}%`);
    }
    commitEdit();
    notify('all');
  };
  tgt.addEventListener('pointermove', mv);
  tgt.addEventListener('pointerup', up);
  tgt.addEventListener('pointercancel', up);
}

function applyRegionEdit() {
  const inp = $('#bPopIn');
  const v = inp.value.trim();
  const f = curFrame();
  if (!v || !f) {
    inp.focus();
    return;
  }
  beginEdit();
  if (!f.redits) f.redits = [];
  f.redits.push(v);
  addFrameNote(f, 'region', `Region: ${v}`);
  commitEdit();
  inp.value = '';
  toast(`Queued region edit on frame ${store.ui.keyframes.sel + 1}. Click "Update selected frame" to apply.`);
  notify('all');
}
