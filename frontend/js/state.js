/** Central studio state store, undo/redo history, dirty tracking, and backend autosave. */

import { api } from './api.js';
import { ic } from './icons.js';

export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];
export const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
export const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
export const fmtTC = (t) => {
  t = Math.max(0, Number(t) || 0);
  const m = Math.floor(t / 60);
  const s = t - m * 60;
  return String(m).padStart(2, '0') + ':' + s.toFixed(2).padStart(5, '0');
};
export const pad2 = (n) => String(n).padStart(2, '0');

export const EASE = {
  linear: [0, 0, 1, 1],
  in: [0.42, 0, 1, 1],
  out: [0, 0, 0.58, 1],
  inout: [0.42, 0, 0.58, 1],
};

export const store = {
  project: null,
  projectsList: [],
  providers: [],
  mode: 'motion', // 'motion' | 'keyframes'
  playing: false,
  loop: true,
  rate: 1,
  rail: 'main', // 'main' | 'media' | 'elements' | 'text' | 'audio'
  ui: {
    motion: {
      t: 2.2,
      step: 'edit', // 'edit' | 'preview' | 'render'
      tool: 'move', // 'move' | 'shape' | 'draw' | 'timing'
      split: true,
      pv: 'both', // 'mg' | 'out' | 'both'
      rv: 'result', // 'result' | 'compare'
      zoom: 1,
      sel: null,
      edits: 0,
      live: true,
      ltab: 'main',
      render: { state: 'idle', p: 0, phase: '', sub: '', jobId: null },
    },
    keyframes: {
      t: 0.5,
      step: 'edit',
      tool: 'move', // 'select' | 'move' | 'region'
      split: false,
      pv: 'xfade', // 'anim' | 'xfade' | 'out'
      rv: 'result',
      zoom: 2.0,
      sel: 0,
      edits: 0,
      ltab: 'main',
      render: { state: 'idle', p: 0, phase: '', sub: '', jobId: null },
    },
  },
  hist: {
    motion: { past: [], future: [] },
    keyframes: { past: [], future: [] },
  },
  renderedHash: { motion: '', keyframes: '' },
  study: {
    active: false,
    trial: null,
    preset: null,
    showTarget: true,
    startedPerfMs: 0,
  },
};

export const isBaseline = () => Boolean(store.study.active && store.study.trial?.condition === 'baseline');

let _studySyncCb = null;
export function registerStudySync(fn) {
  _studySyncCb = fn;
}

export function studyElapsedSeconds() {
  if (!store.study.active || !store.study.startedPerfMs) return 0;
  return Math.max(0, (performance.now() - store.study.startedPerfMs) / 1000);
}

export function emitStudyEvent(kind, detail = {}) {
  if (!store.study.active || !store.study.trial?.id) return;
  const t = store.study.trial;
  const elapsed_s = Math.round(studyElapsedSeconds() * 100) / 100;
  if (kind === 'direct_edit') t.direct_edits = (t.direct_edits || 0) + 1;
  else if (kind === 'agent_prompt') t.agent_prompts = (t.agent_prompts || 0) + 1;
  else if (kind === 'undo') t.undos = (t.undos || 0) + 1;
  else if (kind === 'redo') t.redos = (t.redos || 0) + 1;
  else if (kind === 'preview_play') t.preview_plays = (t.preview_plays || 0) + 1;
  else if (kind === 'render_complete') {
    t.full_renders = (t.full_renders || 0) + 1;
    t.total_render_latency_ms = (t.total_render_latency_ms || 0) + Number(detail.latency_ms || 0);
  } else if (kind === 'render_failed') {
    t.failed_renders = (t.failed_renders || 0) + 1;
  }
  _studySyncCb?.();
  api.studyLogEvent(t.id, { kind, elapsed_s, detail }).catch(() => {});
}

const listeners = new Set();
export function onStateChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
export function notify(topic = 'all') {
  listeners.forEach((fn) => fn(topic));
}

export const isA = () => store.mode === 'motion';
export const M = () => store.ui[store.mode];
export const sceneA = () => store.project?.motion;
export const boardB = () => store.project?.keyframes;

export function selLayer() {
  const sc = sceneA();
  if (!sc || !sc.layers.length) return null;
  return sc.layers.find((l) => l.id === store.ui.motion.sel) || sc.layers[0];
}

export function curFrame() {
  const bd = boardB();
  if (!bd || !bd.frames.length) return null;
  store.ui.keyframes.sel = clamp(store.ui.keyframes.sel, 0, bd.frames.length - 1);
  return bd.frames[store.ui.keyframes.sel];
}

export function chapterAt(t) {
  const chs = boardB()?.chapters || [];
  if (!chs.length) return { name: 'Scene', from: 0, to: boardB()?.dur || 5, color: '#5A6DB5' };
  return chs.find((c) => t >= c.from && t < c.to) || chs[chs.length - 1];
}

export function layerKeys(L) {
  const spd = Math.max(0.1, L.props?.speed ?? 1);
  return (L.base || [L.start, L.end]).map((b) => clamp(L.start + (b - L.start) / spd, L.start, L.end));
}

export function contentHash(mode = store.mode) {
  if (!store.project) return '';
  if (mode === 'motion') {
    const sc = store.project.motion;
    return JSON.stringify([
      sc.renderer,
      sc.code || '',
      sc.bg_color,
      sc.bg_color2,
      sc.layers.map((L) => [L.id, L.start, L.end, L.box, L.path, L.props, L.style, L.visible, L.base]),
      sc.structure,
      sc.prompt,
      sc.seed,
    ]);
  }
  const bd = store.project.keyframes;
  return JSON.stringify([
    bd.dur,
    bd.frames.map((f) => [f.id, f.src, f.t, f.prompt, f.keep, f.inserted, f.region?.o ? [f.region.x, f.region.y] : 0, f.redits]),
  ]);
}

function snap(mode = store.mode) {
  if (!store.project) return '{}';
  return JSON.stringify(mode === 'motion' ? store.project.motion : store.project.keyframes);
}

let pend = null;
let pendHash = null;

export function beginEdit() {
  if (pend === null && store.project) {
    pend = snap();
    pendHash = contentHash();
  }
}

export function commitEdit({ silent = false, source = 'direct' } = {}) {
  if (pend === null || !store.project) return;
  const now = snap();
  if (now !== pend) {
    const h = store.hist[store.mode];
    h.past.push(pend);
    if (h.past.length > 80) h.past.shift();
    h.future = [];
    const curH = contentHash();
    if (curH !== pendHash) {
      M().edits = curH === store.renderedHash[store.mode] ? 0 : M().edits + 1;
      if (source === 'direct') emitStudyEvent('direct_edit', { mode: store.mode });
    }
    scheduleSave();
  }
  pend = null;
  pendHash = null;
  if (!silent) notify('meta');
}

export function cancelEdit() {
  pend = null;
  pendHash = null;
}

export function undo() {
  const h = store.hist[store.mode];
  if (!h.past.length || !store.project) return;
  h.future.push(snap());
  const prev = JSON.parse(h.past.pop());
  if (isA()) {
    store.project.motion = prev;
    if (!prev.layers.find((l) => l.id === store.ui.motion.sel)) {
      store.ui.motion.sel = prev.layers[0]?.id || null;
    }
  } else {
    store.project.keyframes = prev;
    store.ui.keyframes.sel = clamp(store.ui.keyframes.sel, 0, Math.max(0, prev.frames.length - 1));
  }
  recountEdits(-1);
  emitStudyEvent('undo', { mode: store.mode });
  scheduleSave();
  notify('all');
  toast('Undone');
}

export function redo() {
  const h = store.hist[store.mode];
  if (!h.future.length || !store.project) return;
  h.past.push(snap());
  const next = JSON.parse(h.future.pop());
  if (isA()) {
    store.project.motion = next;
  } else {
    store.project.keyframes = next;
    store.ui.keyframes.sel = clamp(store.ui.keyframes.sel, 0, Math.max(0, next.frames.length - 1));
  }
  recountEdits(1);
  emitStudyEvent('redo', { mode: store.mode });
  scheduleSave();
  notify('all');
  toast('Redone');
}

export function recountEdits(delta = 0) {
  const m = M();
  const h = contentHash();
  if (h === store.renderedHash[store.mode]) m.edits = 0;
  else m.edits = Math.max(1, m.edits + delta);
}

export function loadProjectIntoStore(doc, modeOverride = null) {
  store.project = doc;
  store.hist.motion = { past: [], future: [] };
  store.hist.keyframes = { past: [], future: [] };

  // Ensure box0 exists on every layer
  for (const L of doc.motion.layers) {
    if (!L.box0) L.box0 = { ...L.box };
  }

  store.mode = modeOverride || doc.default_mode || 'motion';
  const defLayer = doc.motion.layers.find((l) => l.id === 'bottle' || l.id === 'sun') || doc.motion.layers[0];
  store.ui.motion.sel = defLayer?.id || null;
  store.ui.motion.t = clamp(defLayer ? Math.min(doc.motion.dur * 0.45, defLayer.end - 0.1) : 0, 0, doc.motion.dur);
  store.ui.motion.step = 'edit';
  store.ui.motion.split = Boolean(doc.motion.last_render_url);
  store.ui.motion.edits = 0;
  store.ui.motion.render = { state: doc.motion.last_render_url ? 'done' : 'idle', p: 1, phase: '', sub: '', jobId: null };

  const defIdx = doc.keyframes.frames.length > 20 ? 20 : 0;
  store.ui.keyframes.sel = defIdx;
  store.ui.keyframes.t = doc.keyframes.frames[defIdx]?.t ?? 0;
  store.ui.keyframes.step = 'edit';
  store.ui.keyframes.edits = 0;
  store.ui.keyframes.zoom = doc.keyframes.frames.length > 12 ? 2.4 : 1.5;
  store.ui.keyframes.render = { state: doc.keyframes.last_render_url ? 'done' : 'idle', p: 1, phase: '', sub: '', jobId: null };

  store.renderedHash.motion = doc.motion.last_rendered_hash || contentHash('motion');
  store.renderedHash.keyframes = doc.keyframes.last_rendered_hash || contentHash('keyframes');
  notify('all');
}

/* ---------- debounced autosave ---------- */
let saveTimer = null;
export function scheduleSave(immediate = false) {
  if (!store.project) return;
  const el = $('#save');
  if (el) {
    el.dataset.state = 'saving';
    $('.save-ic', el).innerHTML = ic('spin', 15);
    $('#saveTxt').textContent = 'Saving…';
  }
  clearTimeout(saveTimer);
  const run = async () => {
    try {
      await api.saveProject(store.project.id, store.project);
      if (el) {
        el.dataset.state = 'saved';
        $('.save-ic', el).innerHTML = ic('check', 15);
        $('#saveTxt').textContent = 'Saved';
      }
    } catch (err) {
      if (el) {
        el.dataset.state = 'error';
        $('#saveTxt').textContent = 'Save error';
      }
      console.error('Autosave failed:', err);
    }
  };
  if (immediate) return run();
  saveTimer = setTimeout(run, 450);
}

/* ---------- toast ---------- */
let toastTimer = null;
export function toast(msg) {
  const el = $('#toast');
  if (!el) return;
  el.textContent = msg;
  el.classList.add('on');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('on'), 2800);
}
