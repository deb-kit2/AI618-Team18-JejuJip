/** Unified interactive timeline for Mode A (layer tracks, trim handles, keyframe diamonds) & Mode B (chapters, time anchors, connector lines, filmstrip). */

import { ic } from './icons.js';
import {
  $,
  $$,
  beginEdit,
  boardB,
  cancelEdit,
  clamp,
  commitEdit,
  esc,
  fmtTC,
  isA,
  isBaseline,
  layerKeys,
  M,
  notify,
  pad2,
  sceneA,
  selLayer,
  store,
  toast,
} from './state.js';
import { setRange } from './modeA/inspector.js';
import { renderModeAFrame } from './modeA/engine.js';
import { updateAOverlay } from './modeA/overlay.js';
import { frameIndexAt, insertInBetween, selectFrame, setAnchor } from './modeB/inspector.js';

const HEAD_W = 152;
const PAD = 14;
let LW = 800;
let scrubbing = false;

const activeDur = () => (isA() ? sceneA()?.dur || 5 : boardB()?.dur || 10);
const thumbW = () => Math.round(38 + (store.ui.keyframes.zoom - 1) * 34);

function laneWidth() {
  const sc = $('#tlScroll');
  const vw = Math.max(240, (sc?.clientWidth || 900) - HEAD_W);
  if (isA()) return Math.round(vw * store.ui.motion.zoom);
  const n = boardB()?.frames.length || 1;
  return Math.max(vw, PAD * 2 + n * (thumbW() + 6) - 6);
}

export const t2x = (t) => PAD + (t / Math.max(0.1, activeDur())) * (LW - 2 * PAD);
export const x2t = (x) => clamp(((x - PAD) / Math.max(1, LW - 2 * PAD)) * activeDur(), 0, activeDur());

function rulerHTML() {
  const dur = activeDur();
  const pps = (LW - 2 * PAD) / Math.max(0.1, dur);
  const step = pps >= 55 ? 1 : pps >= 28 ? 2 : 5;
  const minor = pps * step >= 150 ? step / 5 : step / 2;
  let h = '';
  for (let t = 0; t <= dur + 1e-6; t += minor) {
    const maj = Math.abs(t / step - Math.round(t / step)) < 1e-6;
    h += `<span class="tick ${maj ? 'maj' : 'min'}" style="left:${t2x(t)}px"></span>`;
    if (maj) h += `<span class="tick-l" style="left:${t2x(t)}px">${+t.toFixed(1)}s</span>`;
  }
  return h;
}

export function buildTimeline() {
  const grid = $('#tlGrid');
  if (!grid || !store.project) return;
  const m = M();
  LW = laneWidth();
  const rows = [];
  let h = '';

  h += `<div class="th th-ruler">${isA() ? 'Layers' : 'Sequence'}</div><div class="lane ruler" id="ruler">${rulerHTML()}</div>`;
  rows.push(28);

  if (isA()) {
    const sc = sceneA();
    const t = m.t;
    sc.layers.forEach((L) => {
      const keys = layerKeys(L);
      const sel = L.id === m.sel;
      let hl = '';
      if (sel) {
        for (let i = 0; i < keys.length - 1; i++) {
          if (t >= keys[i] && t <= keys[i + 1]) {
            hl = `<span class="seg-hl" id="segHL" style="left:${t2x(keys[i]) - 6}px;width:${t2x(keys[i + 1]) - t2x(keys[i]) + 12}px"></span>`;
            break;
          }
        }
        if (!hl) hl = '<span class="seg-hl" id="segHL" style="display:none"></span>';
      }
      const leftPx = t2x(L.start);
      const widthPx = Math.max(12, t2x(L.end) - leftPx);
      h += `<div class="th trk${sel ? ' is-sel' : ''}${L.visible ? '' : ' dim'}" data-id="${L.id}" style="--c:${L.color}">
              <span class="sw"></span><span class="nm">${esc(L.name)}</span>
              <button class="icon-btn xs" data-act="addkey" aria-label="Add keyframe at playhead" title="Add keyframe at playhead">${ic('diaPlus', 15)}</button>
            </div>
            <div class="lane trk-lane${sel ? ' is-sel' : ''}${L.visible ? '' : ' dim'}" data-id="${L.id}" style="--c:${L.color}">
              <span class="bar" data-id="${L.id}" style="left:${leftPx}px;width:${widthPx}px">
                <span class="bar-hd l" data-trim="start" data-id="${L.id}" title="Drag to trim start"></span>
                <span class="bar-hd r" data-trim="end" data-id="${L.id}" title="Drag to trim end"></span>
              </span>
              ${hl}
              ${keys.map((k, i) => `<span class="dia" data-id="${L.id}" data-k="${i}" style="left:${t2x(k)}px" title="${esc(L.name)} · ${k.toFixed(2)} s"></span>`).join('')}
            </div>`;
      rows.push(24);
    });
  } else {
    const bd = boardB();
    const F = bd.frames;
    const T = thumbW();
    const th = Math.round((T * 9) / 16);
    const chs = bd.chapters || [];

    h += `<div class="th">Chapters</div><div class="lane">${chs
      .map(
        (c) =>
          `<span class="chapter" data-t="${c.from}" style="--c:${c.color};left:${t2x(c.from) + 1}px;width:${Math.max(8, t2x(c.to) - t2x(c.from) - 2)}px" title="${esc(c.name)} · ${c.from}–${c.to} s">${esc(c.name)}</span>`
      )
      .join('')}</div>`;
    rows.push(24);

    h += `<div class="th">Time anchors</div><div class="lane"><span class="anchor-line"></span>${F.map(
      (f, i) =>
        `<span class="adia${i === m.sel ? ' is-sel' : ''}${f.inserted ? ' is-new' : ''}${(f.notes || []).length ? ' is-dirty' : ''}" data-i="${i}" style="left:${t2x(f.t)}px" title="${i + 1} · ${esc(f.name)} · ${f.t.toFixed(3)} s"></span>`
    ).join('')}</div>`;
    rows.push(24);

    const cx = (i) => PAD + i * (T + 6) + T / 2;
    h += `<div class="th" style="font-weight:500;color:var(--ink-3);font-size:11px">anchor → frame</div><div class="lane links"><svg width="${LW}" height="20">${F.map(
      (f, i) =>
        `<line x1="${t2x(f.t)}" y1="0" x2="${cx(i)}" y2="20" stroke="${i === m.sel ? 'var(--select)' : 'var(--line-strong)'}" stroke-width="${i === m.sel ? 1.8 : 1}"/>`
    ).join('')}</svg></div>`;
    rows.push(20);

    const ab =
      m.sel < F.length - 1
        ? `<button class="add-btw" id="addBtw" style="left:${PAD + (m.sel + 1) * (T + 6) - 3 - 13}px;top:${4 + th / 2 - 13}px" aria-label="Add in-between after frame ${m.sel + 1}">${ic('plus', 15)}<span class="lbl">Add in-between</span></button>`
        : '';
    h += `<div class="th">Frames</div><div class="lane"><div class="strip">${F.map(
      (f, i) =>
        `<button class="sf${i === m.sel ? ' is-sel' : ''}${f.inserted ? ' is-new' : ''}" data-i="${i}" style="width:${T}px" title="${i + 1} · ${esc(f.name)}">
          <img src="${f.thumb}${f.version > 1 ? `?v=${f.version}` : ''}" alt="" loading="lazy" style="height:${th}px">
          <span><b>${pad2(i + 1)}</b>${esc(f.name)}</span>
        </button>`
    ).join('')}${ab}</div></div>`;
    rows.push(th + 28);
  }

  h += `<div class="ph" id="ph"><span class="ph-knob"></span><span class="ph-badge mono" id="phBadge"></span></div>`;
  grid.style.gridTemplateColumns = `${HEAD_W}px ${LW}px`;
  grid.style.gridTemplateRows = rows.map((r) => r + 'px').join(' ');
  grid.innerHTML = h;
  updatePlayhead();
}

export function updatePlayhead() {
  const m = M();
  const ph = $('#ph');
  if (!ph) return;
  const x = t2x(m.t);
  ph.style.left = HEAD_W + x + 'px';
  $('#phBadge').textContent = m.t.toFixed(2) + 's';
  $('#tcNow').textContent = fmtTC(m.t);

  if (isA() && selLayer()) {
    const hl = $('#segHL');
    if (hl) {
      const keys = layerKeys(selLayer());
      let ok = false;
      for (let i = 0; i < keys.length - 1; i++) {
        if (m.t >= keys[i] && m.t <= keys[i + 1]) {
          hl.style.display = '';
          hl.style.left = t2x(keys[i]) - 6 + 'px';
          hl.style.width = t2x(keys[i + 1]) - t2x(keys[i]) + 12 + 'px';
          ok = true;
          break;
        }
      }
      if (!ok) hl.style.display = 'none';
    }
  }

  if (!scrubbing) {
    const sc = $('#tlScroll');
    const vw = sc.clientWidth - HEAD_W;
    if (x < sc.scrollLeft + 20 || x > sc.scrollLeft + vw - 40) {
      sc.scrollLeft = Math.max(0, x - vw * (store.playing ? 0.25 : 0.45));
    }
  }
}

export function bindTimelineEvents({ onSeek, onPlay, onPause, onSelectLayer }) {
  const setZoom = (z) => {
    const m = M();
    m.zoom = clamp(Math.round(z * 10) / 10, 1, 4);
    setRange($('#zoom'), m.zoom);
    buildTimeline();
  };

  $('#zoom').addEventListener('input', (e) => setZoom(+e.target.value));
  $('#zoomIn').addEventListener('click', () => setZoom(M().zoom + 0.3));
  $('#zoomOut').addEventListener('click', () => setZoom(M().zoom - 0.3));
  $('#fitBtn').addEventListener('click', () => {
    if (isA()) setZoom(1);
    else {
      const vw = $('#tlScroll').clientWidth - HEAD_W - PAD * 2;
      const n = Math.max(1, boardB()?.frames.length || 1);
      const T = Math.max(38, (vw + 6) / n - 6);
      setZoom(1 + (T - 38) / 34);
    }
    $('#tlScroll').scrollLeft = 0;
  });

  const grid = $('#tlGrid');

  function scrub(e) {
    const lane = $('#ruler');
    if (!lane) return;
    e.preventDefault();
    const tgt = e.currentTarget;
    tgt.setPointerCapture(e.pointerId);
    const was = store.playing;
    if (was) onPause();
    scrubbing = true;
    const go = (ev) => {
      const R = lane.getBoundingClientRect();
      onSeek(x2t(ev.clientX - R.left));
    };
    go(e);
    const up = () => {
      scrubbing = false;
      tgt.removeEventListener('pointermove', go);
      tgt.removeEventListener('pointerup', up);
      tgt.removeEventListener('pointercancel', up);
      if (was) onPlay();
    };
    tgt.addEventListener('pointermove', go);
    tgt.addEventListener('pointerup', up);
    tgt.addEventListener('pointercancel', up);
  }

  function dragDia(e) {
    const d = e.target;
    const sc = sceneA();
    const L = sc.layers.find((l) => l.id === d.dataset.id);
    const k = +d.dataset.k;
    e.preventDefault();
    e.stopPropagation();
    if (store.ui.motion.sel !== L.id) {
      onSelectLayer(L.id);
      return;
    }
    const lane = d.parentElement;
    const R = lane.getBoundingClientRect();
    const sx = e.clientX;
    let moved = false;
    const tgt = $$('.dia', lane)[k];
    beginEdit();
    tgt.setPointerCapture(e.pointerId);
    const mv = (ev) => {
      if (Math.abs(ev.clientX - sx) > 2) moved = true;
      if (!moved) return;
      const t = clamp(x2t(ev.clientX - R.left), L.start, L.end);
      L.base[k] = L.start + (t - L.start) * (L.props.speed || 1);
      tgt.style.left = t2x(t) + 'px';
      tgt.title = `${L.name} · ${t.toFixed(2)} s`;
    };
    const up = () => {
      tgt.removeEventListener('pointermove', mv);
      tgt.removeEventListener('pointerup', up);
      tgt.removeEventListener('pointercancel', up);
      if (moved) {
        L.base.sort((a, b) => a - b);
        commitEdit();
        buildTimeline();
        updateAOverlay();
      } else {
        cancelEdit();
        onSeek(layerKeys(L)[k]);
      }
    };
    tgt.addEventListener('pointermove', mv);
    tgt.addEventListener('pointerup', up);
    tgt.addEventListener('pointercancel', up);
  }

  function rescaleBase(L, oldStart, oldEnd, newStart, newEnd) {
    const oldSpan = Math.max(0.05, oldEnd - oldStart);
    const newSpan = Math.max(0.05, newEnd - newStart);
    if (!Array.isArray(L.base) || L.base.length < 2) {
      L.base = [newStart, +((newStart + newEnd) / 2).toFixed(2), newEnd];
      return;
    }
    L.base = L.base.map((b) => {
      const frac = clamp((b - oldStart) / oldSpan, 0, 1);
      return +(newStart + frac * newSpan).toFixed(2);
    });
  }

  function syncTrackDOM(lane, L) {
    const bar = $('.bar', lane);
    if (bar) {
      const leftPx = t2x(L.start);
      bar.style.left = leftPx + 'px';
      bar.style.width = Math.max(12, t2x(L.end) - leftPx) + 'px';
    }
    const keys = layerKeys(L);
    $$('.dia', lane).forEach((el, idx) => {
      if (idx < keys.length) {
        el.style.left = t2x(keys[idx]) + 'px';
        el.title = `${L.name} · ${keys[idx].toFixed(2)} s`;
      }
    });
    if (store.ui.motion.sel === L.id) {
      if ($('#aStart') && document.activeElement !== $('#aStart')) $('#aStart').value = L.start.toFixed(2);
      if ($('#aEnd') && document.activeElement !== $('#aEnd')) $('#aEnd').value = L.end.toFixed(2);
    }
  }

  function dragTrim(e) {
    const hd = e.target;
    const edge = hd.dataset.trim;
    const sc = sceneA();
    const L = sc.layers.find((l) => l.id === hd.dataset.id);
    if (!L) return;
    if (L.locked) {
      toast(`${L.name} is locked.`);
      return;
    }
    e.preventDefault();
    e.stopPropagation();
    const lane = hd.closest('.trk-lane');
    const R = lane.getBoundingClientRect();
    const needSelect = store.ui.motion.sel !== L.id;
    beginEdit();
    hd.setPointerCapture(e.pointerId);
    const mv = (ev) => {
      const t = x2t(ev.clientX - R.left);
      const prevStart = L.start;
      const prevEnd = L.end;
      if (edge === 'start') L.start = +clamp(t, 0, L.end - 0.2).toFixed(2);
      else L.end = +clamp(t, L.start + 0.2, sc.dur).toFixed(2);
      rescaleBase(L, prevStart, prevEnd, L.start, L.end);
      syncTrackDOM(lane, L);
      renderModeAFrame(store.ui.motion.t);
      updateAOverlay();
    };
    const up = () => {
      hd.removeEventListener('pointermove', mv);
      hd.removeEventListener('pointerup', up);
      hd.removeEventListener('pointercancel', up);
      commitEdit();
      if (needSelect) onSelectLayer(L.id);
      buildTimeline();
      notify('left');
      notify('inspector');
    };
    hd.addEventListener('pointermove', mv);
    hd.addEventListener('pointerup', up);
    hd.addEventListener('pointercancel', up);
  }

  function dragBarMove(e) {
    const bar = e.target.closest('.bar');
    if (!bar) return;
    const sc = sceneA();
    const L = sc.layers.find((l) => l.id === bar.dataset.id);
    if (!L) return;
    if (L.locked) {
      toast(`${L.name} is locked.`);
      return;
    }
    e.preventDefault();
    e.stopPropagation();
    const lane = bar.closest('.trk-lane');
    const R = lane.getBoundingClientRect();
    const sx = e.clientX;
    const start0 = L.start;
    const end0 = L.end;
    const span = end0 - start0;
    const pps = Math.max(1, LW - 2 * PAD) / Math.max(0.1, sc.dur);
    let moved = false;
    beginEdit();
    bar.setPointerCapture(e.pointerId);
    const mv = (ev) => {
      if (Math.abs(ev.clientX - sx) > 3) moved = true;
      if (!moved) return;
      const dt = (ev.clientX - sx) / pps;
      const prevStart = L.start;
      const prevEnd = L.end;
      const ns = +clamp(start0 + dt, 0, sc.dur - span).toFixed(2);
      L.start = ns;
      L.end = +(ns + span).toFixed(2);
      rescaleBase(L, prevStart, prevEnd, L.start, L.end);
      syncTrackDOM(lane, L);
      renderModeAFrame(store.ui.motion.t);
      updateAOverlay();
    };
    const up = (ev) => {
      bar.removeEventListener('pointermove', mv);
      bar.removeEventListener('pointerup', up);
      bar.removeEventListener('pointercancel', up);
      if (moved) {
        commitEdit();
        buildTimeline();
        notify('left');
        notify('inspector');
      } else {
        cancelEdit();
        onSeek(x2t(ev.clientX - R.left));
        onSelectLayer(L.id);
      }
    };
    bar.addEventListener('pointermove', mv);
    bar.addEventListener('pointerup', up);
    bar.addEventListener('pointercancel', up);
  }

  function dragAnchor(e) {
    const d = e.target;
    const bd = boardB();
    const i = +d.dataset.i;
    const f = bd.frames[i];
    e.preventDefault();
    e.stopPropagation();
    const lane = d.parentElement;
    const R = lane.getBoundingClientRect();
    const sx = e.clientX;
    let moved = false;
    beginEdit();
    d.setPointerCapture(e.pointerId);
    const mv = (ev) => {
      if (Math.abs(ev.clientX - sx) > 2) moved = true;
      if (!moved) return;
      setAnchor(f, x2t(ev.clientX - R.left));
      d.style.left = t2x(f.t) + 'px';
      const ln = $$('.links line')[i];
      if (ln) ln.setAttribute('x1', t2x(f.t));
      d.title = `${i + 1} · ${f.name} · ${f.t.toFixed(3)} s`;
      if (i === store.ui.keyframes.sel && document.activeElement !== $('#bTime')) $('#bTime').value = f.t.toFixed(3);
    };
    const up = () => {
      d.removeEventListener('pointermove', mv);
      d.removeEventListener('pointerup', up);
      d.removeEventListener('pointercancel', up);
      if (moved) {
        commitEdit();
        selectFrame(i, { seekTo: true, onSeek });
      } else {
        cancelEdit();
        selectFrame(i, { seekTo: true, onSeek });
      }
    };
    d.addEventListener('pointermove', mv);
    d.addEventListener('pointerup', up);
    d.addEventListener('pointercancel', up);
  }

  grid.addEventListener('pointerdown', (e) => {
    const t = e.target;
    if (t.closest('#ruler') || t.closest('.ph-badge')) return scrub(e);
    if (isBaseline()) {
      if (t.dataset.trim || t.classList.contains('dia') || t.classList.contains('adia') || t.closest('.bar')) {
        toast('Direct timeline editing is locked in Baseline condition — use the AI prompt bar.');
      }
      return;
    }
    if (t.dataset.trim) return dragTrim(e);
    if (t.classList.contains('dia')) return dragDia(e);
    if (t.closest('.bar')) return dragBarMove(e);
    if (t.classList.contains('adia')) return dragAnchor(e);
  });

  grid.addEventListener('click', (e) => {
    const t = e.target;
    const add = t.closest('[data-act="addkey"]');
    if (add) {
      if (isBaseline()) {
        toast('Direct timeline editing is locked in Baseline condition — use the AI prompt bar.');
        return;
      }
      const id = add.closest('.th').dataset.id;
      const L = sceneA().layers.find((l) => l.id === id);
      const curT = store.ui.motion.t;
      if (curT < L.start || curT > L.end) {
        toast(`Playhead is outside ${L.name} (${L.start.toFixed(1)}–${L.end.toFixed(1)} s).`);
        return;
      }
      if (layerKeys(L).some((k) => Math.abs(k - curT) < 0.05)) {
        toast('There is already a keyframe at this timestamp.');
        return;
      }
      beginEdit();
      L.base.push(L.start + (curT - L.start) * (L.props.speed || 1));
      L.base.sort((a, b) => a - b);
      commitEdit();
      if (store.ui.motion.sel !== id) onSelectLayer(id);
      buildTimeline();
      updateAOverlay();
      toast(`Keyframe added to ${L.name} at ${curT.toFixed(2)} s`);
      return;
    }
    if (t.closest('#addBtw')) {
      insertInBetween(onSeek);
      return;
    }
    const sf = t.closest('.sf');
    if (sf) {
      selectFrame(+sf.dataset.i, { onSeek });
      return;
    }
    const ch = t.closest('.chapter');
    if (ch) {
      onPause();
      onSeek(+ch.dataset.t + 0.001);
      if (!isA() && store.ui.keyframes.step === 'edit') {
        selectFrame(frameIndexAt(store.ui.keyframes.t), { seekTo: false });
      }
      return;
    }
    const tr = t.closest('.th.trk,.trk-lane');
    if (tr && isA()) {
      if (tr.classList.contains('trk-lane') && !t.classList.contains('dia') && !t.dataset.trim) {
        const R = tr.getBoundingClientRect();
        onSeek(x2t(e.clientX - R.left));
      }
      onSelectLayer(tr.dataset.id);
    }
  });
}
