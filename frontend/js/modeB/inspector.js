/** Mode B Inspector, real backend Keyframe Update / In-Between synthesis, and Transition Preview. */

import { api } from '../api.js';
import { ic } from '../icons.js';
import {
  $,
  beginEdit,
  boardB,
  chapterAt,
  clamp,
  commitEdit,
  curFrame,
  esc,
  isBaseline,
  notify,
  scheduleSave,
  store,
  toast,
} from '../state.js';
import { addFrameNote, showFrameImage, updateBOverlay } from './overlay.js';

export let transState = null;

export function setAnchor(f, t) {
  const bd = boardB();
  const F = bd.frames;
  const i = F.indexOf(f);
  const lo = i > 0 ? F[i - 1].t + 0.01 : 0;
  const hi = i < F.length - 1 ? F[i + 1].t - 0.01 : bd.dur;
  f.t = Math.round(clamp(t, lo, hi) * 1000) / 1000;
  if (Math.abs(f.t - f.t0) > 1e-4 && !f.inserted) {
    addFrameNote(f, 'time', `Anchor ${f.t0.toFixed(3)} → ${f.t.toFixed(3)} s`);
  } else {
    f.notes = (f.notes || []).filter((n) => n.k !== 'time');
  }
}

export function frameIndexAt(t) {
  const F = boardB()?.frames || [];
  let k = 0;
  for (let i = 0; i < F.length; i++) {
    if (F[i].t <= t + 1e-6) k = i;
    else break;
  }
  return k;
}

export function selectFrame(i, { seekTo = true, quiet = false, onSeek } = {}) {
  const bd = boardB();
  if (!bd || !bd.frames.length) return;
  const m = store.ui.keyframes;
  i = clamp(i, 0, bd.frames.length - 1);
  if (i === m.sel && quiet) return;
  m.sel = i;
  stopTransition();
  showFrameImage();
  notify('left');
  renderModeBInspector();
  updateBOverlay();
  notify('timeline');
  if (seekTo && onSeek) onSeek(bd.frames[i].t);
}

export function insertInBetween(onSeek) {
  if (isBaseline()) {
    toast('Direct editing is locked in Baseline condition — use the Keyframe Agent prompt bar.');
    return;
  }
  const bd = boardB();
  const m = store.ui.keyframes;
  const F = bd.frames;
  const i = m.sel;
  if (i >= F.length - 1) {
    toast('Select a frame that has a next frame to add an in-between.');
    return;
  }
  const a = F[i];
  const b = F[i + 1];
  if (b.t - a.t < 0.03) {
    toast('These two anchors are too close for an in-between.');
    return;
  }
  beginEdit();
  const midT = Math.round(((a.t + b.t) / 2) * 1000) / 1000;
  const nf = {
    id: 'new_' + Date.now().toString(36).slice(-5),
    src: a.src,
    thumb: a.thumb,
    t: midT,
    t0: midT,
    name: 'In-between',
    prompt: `Transition from "${a.name}" to "${b.name}"`.slice(0, 200),
    keep: true,
    region: null,
    redits: [],
    notes: [{ k: 'new', label: 'Not generated yet' }],
    inserted: true,
    updated: false,
    version: 1,
  };
  F.splice(i + 1, 0, nf);
  commitEdit();
  selectFrame(i + 1, { seekTo: true, onSeek });
  toast(`In-between added at ${nf.t.toFixed(3)} s — click "Generate in-between frame" to synthesize`);
}

export function deleteCurrentFrame(onSeek) {
  if (isBaseline()) return;
  const bd = boardB();
  if (!bd || bd.frames.length <= 2) {
    toast('Keep at least 2 keyframes in the storyboard.');
    return;
  }
  const idx = store.ui.keyframes.sel;
  const removed = bd.frames[idx];
  beginEdit();
  bd.frames.splice(idx, 1);
  store.ui.keyframes.sel = clamp(idx, 0, bd.frames.length - 1);
  commitEdit();
  selectFrame(store.ui.keyframes.sel, { seekTo: true, onSeek });
  toast(`Removed frame "${removed.name}"`);
}

export function renderModeBInspector() {
  const bd = boardB();
  const f = curFrame();
  if (!bd || !f) return;
  const i = store.ui.keyframes.sel;
  const n = bd.frames.length;
  const c = chapterAt(f.t);

  const thumbUrl = f.thumb + (f.version > 1 ? `?v=${f.version}` : '');
  $('#bSumImg').src = thumbUrl;
  $('#bSumName').textContent = `Frame ${i + 1} · ${f.name}`;
  $('#bSumIdx').textContent = `${i + 1} / ${n} · ${f.id}${f.inserted ? ' (new)' : f.version > 1 ? ` · v${f.version}` : ''}`;
  const ch = $('#bSumChap');
  ch.style.setProperty('--c', c.color);
  $('span', ch).textContent = c.name;

  if (document.activeElement !== $('#bTime')) $('#bTime').value = f.t.toFixed(3);
  const lo = i > 0 ? bd.frames[i - 1].t : 0;
  const hi = i < n - 1 ? bd.frames[i + 1].t : bd.dur;
  $('#bTimeHint').textContent = `Between ${lo.toFixed(3)} s and ${hi.toFixed(3)} s${
    Math.abs(f.t - f.t0) > 1e-4 && !f.inserted ? ` · was ${f.t0.toFixed(3)} s` : ''
  }`;
  if (document.activeElement !== $('#bPrompt')) $('#bPrompt').value = f.prompt || '';
  $('#bPromptN').textContent = `${(f.prompt || '').length}/200`;
  $('#bKeep').checked = Boolean(f.keep);
  $('#bQuality').value = bd.quality || 'fast';

  const notes = $('#bNotes');
  const noteList = f.notes || [];
  notes.innerHTML = noteList.length
    ? noteList.map((x) => `<span class="note" title="${esc(x.label)}">${esc(x.label)}</span>`).join('')
    : f.updated
      ? '<span class="note ok">Applied to keyframe</span>'
      : '<span class="hint">None yet. Move a subject, edit a region, retime, or rewrite the prompt.</span>';

  $('#bUpdate').textContent = f.inserted ? 'Generate in-between frame' : 'Update selected frame';
  $('#bPrevF').disabled = i === 0;
  $('#bNextF').disabled = i === n - 1;
  $('#bDelF').disabled = n <= 2;

  renderTransitionCard();
}

export function renderTransitionCard() {
  const bd = boardB();
  const i = store.ui.keyframes.sel;
  const F = bd?.frames || [];
  const f = F[i];
  if (!f) return;
  const p = F[i - 1];
  const nx = F[i + 1];

  const ver = (x) => x.thumb + (x.version > 1 ? `?v=${x.version}` : '');
  $('#bTCur').src = ver(f);
  $('#bTCurN').textContent = `Frame ${i + 1}`;
  $('#bTPrev').src = ver(p || f);
  $('#bTPrevN').textContent = p ? `Previous (${i})` : 'Start';
  $('#bTPrev').style.opacity = p ? 1 : 0.35;
  $('#bTNext').src = ver(nx || f);
  $('#bTNextN').textContent = nx ? `Next (${i + 2})` : 'End';
  $('#bTNext').style.opacity = nx ? 1 : 0.35;

  const a = p ? f.t - p.t : f.t;
  const b = nx ? nx.t - f.t : bd.dur - f.t;
  $('#bTransDur').textContent = `${a.toFixed(3)} s from previous · ${b.toFixed(3)} s to next`;
  updateTransBtn();
}

export function updateTransBtn() {
  $('#bPlayTransIc').innerHTML = ic(transState ? 'stop' : 'play', 16);
  $('#bPlayTransTxt').textContent = transState ? 'Stop' : 'Play transition';
}

export function stopTransition() {
  const v = $('#vBtrans');
  if (v) {
    v.pause();
    v.hidden = true;
  }
  $('#bTrans')?.classList.remove('playing');
  transState = null;
  updateTransBtn();
}

export async function rebuildCrossfadeDraft({ quiet = false } = {}) {
  if (!store.project) return null;
  await scheduleSave(true);
  if (!quiet) toast('Rebuilding timed crossfade draft…');
  const res = await api.rebuildCrossfade(store.project.id);
  store.project.keyframes.crossfade_url = res.crossfade_url;
  const vPrev = $('#vBprev');
  if (vPrev && store.ui.keyframes.pv === 'xfade') {
    vPrev.setAttribute('src', res.crossfade_url);
    vPrev.load();
  }
  if (!quiet) toast(`Crossfade draft updated (${res.latency_ms} ms)`);
  notify('view');
  return res.crossfade_url;
}

async function playTransition() {
  if (transState) {
    stopTransition();
    return;
  }
  const bd = boardB();
  const i = store.ui.keyframes.sel;
  const F = bd.frames;
  let url = bd.crossfade_url;
  if (!url) {
    try {
      url = await rebuildCrossfadeDraft({ quiet: true });
    } catch (err) {
      toast('Could not build transition preview: ' + err.message);
      return;
    }
  }
  const a = i > 0 ? F[i - 1].t : 0;
  const b = i < F.length - 1 ? F[i + 1].t : bd.dur;
  const v = $('#vBtrans');
  if (v.getAttribute('src') !== url) {
    v.setAttribute('src', url);
    v.load();
  }
  v.hidden = false;
  $('#bTrans').classList.add('playing');
  v.playbackRate = clamp((b - a) / 1.8, 0.35, 1.2);
  try {
    v.currentTime = a;
  } catch (_) {}
  v.play().catch(() => {});
  transState = { a, b };
  updateTransBtn();
}

let regenBusy = false;

async function handleUpdateSelectedFrame() {
  if (regenBusy || !store.project) return;
  const f = curFrame();
  if (!f) return;
  const idx = store.ui.keyframes.sel;
  const btn = $('#bUpdate');

  regenBusy = true;
  btn.disabled = true;
  btn.textContent = f.inserted ? 'Generating in-between…' : 'Updating keyframe…';
  $('#bFrame').classList.add('is-regen');

  try {
    // Persist any local structural changes (e.g. newly inserted frame or time anchors) first
    await scheduleSave(true);

    const res = await api.updateKeyframe(store.project.id, f.id, {
      prompt: f.prompt,
      keep: f.keep,
      region: f.region,
      redits: f.redits || [],
    });

    beginEdit();
    Object.assign(f, res.frame);
    commitEdit();

    showFrameImage();
    notify('all');
    toast(`Frame ${idx + 1} updated (${res.latency_ms} ms) · ${res.summary}`);
  } catch (err) {
    toast('Keyframe update failed: ' + err.message);
  } finally {
    regenBusy = false;
    $('#bFrame').classList.remove('is-regen');
    btn.disabled = false;
    renderModeBInspector();
  }
}

export function bindModeBInspectorEvents(onSeek) {
  $('#bPrevF').addEventListener('click', () => selectFrame(store.ui.keyframes.sel - 1, { onSeek }));
  $('#bNextF').addEventListener('click', () => selectFrame(store.ui.keyframes.sel + 1, { onSeek }));
  $('#bDelF').addEventListener('click', () => deleteCurrentFrame(onSeek));

  const afterAnchor = () => {
    showFrameImage();
    renderModeBInspector();
    notify('left');
    notify('timeline');
    onSeek(curFrame().t);
  };

  $('#bTime').addEventListener('focus', beginEdit);
  $('#bTime').addEventListener('change', (e) => {
    beginEdit();
    const f = curFrame();
    setAnchor(f, +e.target.value);
    commitEdit();
    e.target.value = f.t.toFixed(3);
    afterAnchor();
  });
  $('#bTime').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') e.target.blur();
  });

  const nudge = (d) => {
    beginEdit();
    const f = curFrame();
    setAnchor(f, f.t + d);
    commitEdit();
    $('#bTime').value = f.t.toFixed(3);
    afterAnchor();
  };
  $('#bTUp').addEventListener('click', () => nudge(0.01));
  $('#bTDn').addEventListener('click', () => nudge(-0.01));

  $('#bPrompt').addEventListener('focus', beginEdit);
  $('#bPrompt').addEventListener('input', (e) => {
    const f = curFrame();
    f.prompt = e.target.value;
    $('#bPromptN').textContent = `${f.prompt.length}/200`;
    addFrameNote(f, 'prompt', 'Prompt rewritten');
  });
  $('#bPrompt').addEventListener('blur', () => {
    commitEdit();
    notify('all');
  });

  $('#bKeep').addEventListener('change', (e) => {
    beginEdit();
    const f = curFrame();
    f.keep = e.target.checked;
    addFrameNote(f, 'identity', f.keep ? 'Identity lock on' : 'Identity lock off');
    commitEdit();
    notify('all');
  });

  $('#bQuality').addEventListener('change', (e) => {
    beginEdit();
    boardB().quality = e.target.value;
    commitEdit();
    toast(`I2V render preset → ${e.target.selectedOptions[0].textContent}`);
  });

  $('#bUpdate').addEventListener('click', handleUpdateSelectedFrame);
  $('#bPlayTrans').addEventListener('click', playTransition);
}
