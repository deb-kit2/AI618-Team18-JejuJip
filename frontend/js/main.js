/** Main Studio controller: boots app, renders left panel & stage views, binds controls & AI Agent bar. */

import { api } from './api.js';
import { ic } from './icons.js';
import {
  $,
  $$,
  beginEdit,
  boardB,
  chapterAt,
  commitEdit,
  curFrame,
  emitStudyEvent,
  esc,
  fmtTC,
  isA,
  isBaseline,
  loadProjectIntoStore,
  M,
  notify,
  onStateChange,
  redo,
  sceneA,
  scheduleSave,
  selLayer,
  store,
  toast,
  undo,
} from './state.js';
import { addComposedLayer, SHAPE_PALETTE } from './modeA/compose.js';
import { renderModeAFrame, resetSandboxCache } from './modeA/engine.js';
import { bindModeAInspectorEvents, renderModeAInspector, setRange, syncPosInputs, updateRenderPreviewCard } from './modeA/inspector.js';
import { buildAOverlay, updateAOverlay } from './modeA/overlay.js';
import {
  bindModeBInspectorEvents,
  insertInBetween,
  rebuildCrossfadeDraft,
  renderModeBInspector,
  selectFrame,
  stopTransition,
} from './modeB/inspector.js';
import { buildBOverlay, showFrameImage, updateBOverlay } from './modeB/overlay.js';
import { openCodeEditorModal, openGenerateStoryboardModal, openProjectsModal, openProvidersModal } from './modals.js';
import { pause, play, seek, startLoop, syncVideos } from './playback.js';
import { drawRenderNoiseTick, exportEditableMotionClip, startApprovedRender, updateRenderPane } from './renderView.js';
import { applyStudyConditionUI, initStudyMode, openStudyModal, renderStudyTargetOverlay } from './study.js';
import { bindTimelineEvents, buildTimeline } from './timeline.js';

const TOOLS = {
  motion: {
    edit: [
      ['move', 'Move', 'move'],
      ['shape', 'Shape', 'shape'],
      ['draw', 'Draw path', 'draw'],
      ['timing', 'Timing', 'timing'],
    ],
    preview: [
      ['mg', 'Motion graphic', 'video'],
      ['out', 'Last render', 'sparkle'],
      ['both', 'Side by side', 'split'],
    ],
  },
  keyframes: {
    edit: [
      ['select', 'Select', 'select'],
      ['move', 'Move', 'move'],
      ['region', 'Edit region', 'region'],
    ],
    preview: [
      ['anim', 'Animatic', 'video'],
      ['xfade', 'Crossfade draft', 'storyboard'],
      ['out', 'Last render', 'sparkle'],
    ],
  },
  render: [
    ['result', 'Result', 'sparkle'],
    ['compare', 'Compare', 'split'],
  ],
};

/** Mode B agent bar: "Edit keyframes" (Keyframe Agent) or "New storyboard"; study trials only allow editing. */
function syncAgentBarB() {
  const sel = $('#agentActionB');
  const gen = sel.querySelector('option[value="generate"]');
  gen.disabled = store.study.active;
  gen.hidden = store.study.active;
  if (store.study.active && sel.value === 'generate') sel.value = 'agent';
  if (isA()) return;
  const edit = sel.value === 'agent';
  $('#agentInput').placeholder = edit
    ? "Describe a storyboard change, e.g. 'Move the boy in keyframe 4 to the right' or 'Show keyframe 2 at 1.5 s'"
    : "Enter a story brief to generate a new realistic storyboard, e.g. 'Sunrise walk across a misty bridge'";
  $('#agentSubmit').textContent = edit ? 'Apply' : 'Generate';
}

function setVideoSrc(v, src) {
  if (!src) {
    v.removeAttribute('src');
    return;
  }
  if (v.getAttribute('src') !== src) {
    v.setAttribute('src', src);
    v.load();
  }
}

/* ---------- Meta badges, undo/redo, stepper ---------- */
function staleBadge(el) {
  const m = M();
  if (m.render.state === 'running') {
    el.className = 'badge run';
    el.textContent = 'Rendering…';
    return;
  }
  const hasRender = isA() ? Boolean(sceneA()?.last_render_url) : Boolean(boardB()?.last_render_url);
  if (!hasRender) {
    el.className = 'badge warn';
    el.textContent = 'Not rendered';
  } else if (!m.edits) {
    el.className = 'badge ok';
    el.innerHTML = ic('check', 13) + 'Up to date';
  } else {
    el.className = 'badge warn';
    el.textContent = `${m.edits} edit${m.edits > 1 ? 's' : ''} since render`;
  }
}

function refreshMeta() {
  if (!store.project) return;
  const m = M();
  $$('[data-stale]').forEach(staleBadge);
  const chip = $('#editsChip');
  const r = m.render;
  if (r.state === 'running') {
    $('#approve').disabled = true;
    $('#approveTxt').textContent = `Rendering ${Math.round((r.p || 0) * 100)}%`;
    chip.hidden = true;
  } else {
    $('#approve').disabled = false;
    $('#approveTxt').textContent = 'Approve & Render';
    chip.hidden = !m.edits;
    chip.textContent = m.edits;
  }
  $('#undo').disabled = !store.hist[store.mode].past.length;
  $('#redo').disabled = !store.hist[store.mode].future.length;
  $$('.step').forEach((b) => {
    const st = b.dataset.step;
    b.setAttribute('aria-current', st === m.step ? 'step' : 'false');
    b.classList.toggle('is-done', (st === 'edit' && m.step !== 'edit') || (st === 'preview' && m.step === 'render'));
  });
}

/* ---------- Left Panel (Layers/Storyboard, Media/Assets, Elements, Text, Audio) ---------- */
function renderLeft() {
  if (!store.project) return;
  const m = M();
  const list = $('#leftList');
  const a = isA();

  $$('.tab[data-ltab]').forEach((t) => t.classList.toggle('is-on', t.dataset.ltab === m.ltab && (store.rail === 'main' || store.rail === 'media')));
  $('.tab[data-ltab="history"]').hidden = a;
  $('#ltabMain').textContent = a ? 'Layers' : 'Storyboard';
  $('#leftCount').textContent = a ? sceneA().layers.length : boardB().frames.length;
  $$('.rail-btn').forEach((b) => b.classList.toggle('is-on', b.dataset.rail === store.rail));

  const addBtn = $('#leftAdd');
  addBtn.hidden = store.rail !== 'main' || m.ltab !== 'main';
  addBtn.setAttribute('aria-label', a ? 'Add shape layer' : 'Add in-between keyframe');
  addBtn.title = addBtn.getAttribute('aria-label');

  // Rail view: Elements palette (Mode A shape/motion starter blocks; Mode B storyboard tools)
  if (store.rail === 'elements') {
    if (a) {
      list.innerHTML = `<div class="palette-box">
        <div class="asset-group" style="padding:0">Add editable motion element</div>
        <div class="palette-grid">${SHAPE_PALETTE.map(
          (p) => `<button type="button" class="pal-card" data-add-shape="${p.id}">
            <span class="pal-swatch" style="color:${p.fill}">${ic('sparkle', 16)}</span>
            <span>${esc(p.name)}</span>
            <span class="hint mono">${p.preset}</span>
          </button>`
        ).join('')}</div>
      </div>`;
    } else {
      list.innerHTML = `<div class="palette-box">
        <div class="asset-group" style="padding:0">Storyboard actions</div>
        <button type="button" class="btn btn-primary block sm" id="sbOpenGen">${ic('sparkle', 15)} Generate new storyboard</button>
        <button type="button" class="btn btn-ghost block sm" id="sbAddBtwBtn">${ic('plus', 15)} Insert in-between frame</button>
        <button type="button" class="btn btn-ghost block sm" id="sbUploadKfBtn">${ic('upload', 15)} Upload custom keyframe</button>
      </div>`;
    }
    return;
  }

  // Rail view: Text cards
  if (store.rail === 'text') {
    list.innerHTML = `<div class="palette-box">
      <div class="asset-group" style="padding:0">Animated title cards</div>
      <p class="hint">Add editable text layers directly onto the Mode A canvas for intros, explainers, and callouts.</p>
      <label class="field"><span>Text content</span><input id="quickTextIn" class="sel" style="height:34px" value="Motion Intent First"></label>
      <button type="button" class="btn btn-primary block sm" id="addTextCardBtn">${ic('text', 15)} Add Title Layer</button>
      <button type="button" class="btn btn-ghost block sm" id="addLowerThirdBtn">${ic('text', 15)} Add Lower-Third Label</button>
    </div>`;
    return;
  }

  // Rail view: Audio track
  if (store.rail === 'audio') {
    const curAudio = sceneA().audio_url;
    list.innerHTML = `<div class="palette-box">
      <div class="asset-group" style="padding:0">Background audio track</div>
      <p class="hint">Optional MP3/WAV track muxed into exported MP4 clips.</p>
      <button type="button" class="upload-zone" id="uploadAudioBtn">
        ${ic('audio', 22)}
        <b>Upload audio track</b>
        <span>MP3, WAV, or OGG</span>
      </button>
      ${
        curAudio
          ? `<div class="prov-row"><span class="mono" style="font-size:11.5px;overflow:hidden;text-overflow:ellipsis">${esc(curAudio.split('/').pop())}</span><button type="button" class="btn btn-danger xs" id="clearAudioBtn">Remove</button></div>`
          : '<p class="hint">No audio attached.</p>'
      }
    </div>`;
    return;
  }

  // Media / Assets tab
  if (store.rail === 'media' || m.ltab === 'assets') {
    const assets = store.project.assets || [];
    list.innerHTML = `<div class="palette-box">
      <button type="button" class="upload-zone" id="uploadAssetBtn">
        ${ic('upload', 20)}
        <b>Upload image, SVG, or video</b>
        <span>PNG, JPG, SVG, MP4, WebM</span>
      </button>
      <div class="asset-group" style="padding:4px 0 0">Project assets (${assets.length})</div>
      ${
        assets.length
          ? assets
              .map(
                (as) => `<div class="item asset">
                  <span class="thumb">${as.thumb_url ? `<img src="${as.thumb_url}" alt="">` : ic(as.kind === 'video' ? 'video' : as.kind === 'audio' ? 'audio' : 'image', 18)}</span>
                  <span class="it-txt"><b>${esc(as.name)}<span class="tag">${as.role}</span></b><span class="meta">${esc(as.meta)}</span></span>
                  ${
                    as.kind === 'image' || as.kind === 'svg'
                      ? `<button type="button" class="btn btn-ghost xs" data-use-asset="${as.id}" title="${a ? 'Add to canvas' : 'Add as keyframe'}">Use</button>`
                      : ''
                  }
                </div>`
              )
              .join('')
          : '<p class="hint">Upload an image or SVG to place it on your canvas or storyboard.</p>'
      }
    </div>`;
    return;
  }

  // History tab (Mode B): every saved version of the selected keyframe, newest first
  if (!a && m.ltab === 'history') {
    const f = curFrame();
    if (!f) {
      list.innerHTML = '<p class="hint" style="padding:10px 8px">Select a keyframe to see its versions.</p>';
      return;
    }
    const versions = (f.history || []).length
      ? [...f.history].reverse()
      : [{ version: f.version, src: f.src, thumb: f.thumb, prompt: f.prompt, summary: 'Original', ts: 0 }];
    list.innerHTML = `<div class="palette-box">
      <div class="asset-group" style="padding:0">Frame ${m.sel + 1} · ${esc(f.name)} · ${versions.length} version${versions.length > 1 ? 's' : ''}</div>
      ${versions
        .map((v) => {
          const cur = v.src === f.src;
          const when = v.ts ? new Date(v.ts * 1000).toLocaleString() : '';
          return `<div class="hist-card${cur ? ' is-cur' : ''}">
            <a class="hist-img" href="${v.src}" target="_blank" rel="noopener" title="Open full size"><img src="${v.thumb}" alt="Version ${v.version}" loading="lazy"></a>
            <div class="hist-meta">
              <b>v${v.version}${cur ? ' <span class="tag">current</span>' : ''}</b>
              ${when ? `<span class="meta mono">${esc(when)}</span>` : ''}
              ${v.summary ? `<span class="meta">${esc(v.summary)}</span>` : ''}
              ${v.prompt ? `<span class="meta hist-prompt" title="${esc(v.prompt)}">“${esc(v.prompt)}”</span>` : ''}
            </div>
            ${cur ? '' : `<button type="button" class="btn btn-ghost xs" data-hist-use="${esc(v.src)}">Use this version</button>`}
          </div>`;
        })
        .join('')}
    </div>`;
    return;
  }

  // Main Layers (Mode A) or Storyboard (Mode B)
  if (a) {
    const layers = sceneA().layers;
    list.innerHTML = layers
      .map(
        (L) => `<div class="item layer${L.id === m.sel ? ' is-sel' : ''}${L.visible ? '' : ' is-hidden'}${L.locked ? ' is-locked' : ''}" data-id="${L.id}" role="button" tabindex="0" aria-pressed="${L.id === m.sel}">
          <span class="thumb" style="--c:${L.color}">${L.thumb ? `<img src="${L.thumb}" alt="">` : ic(L.icon || 'sparkle', 19)}</span>
          <span class="it-txt"><b>${esc(L.name)}</b><span class="meta mono">${L.start.toFixed(1)}–${L.end.toFixed(1)} s${L.props?.preset && L.props.preset !== 'none' ? ` · ${L.props.preset}` : ''}</span></span>
          <button class="icon-btn xs" data-act="vis" aria-label="${L.visible ? 'Hide' : 'Show'} ${esc(L.name)}" title="${L.visible ? 'Hide' : 'Show'}">${ic(L.visible ? 'eye' : 'eyeOff', 16)}</button>
          <button class="icon-btn xs" data-act="lock" aria-label="${L.locked ? 'Unlock' : 'Lock'} ${esc(L.name)}" title="${L.locked ? 'Unlock' : 'Lock'}">${ic(L.locked ? 'lock' : 'unlock', 16)}</button>
        </div>`
      )
      .join('');
  } else {
    const frames = boardB().frames;
    list.innerHTML = frames
      .map((f, i) => {
        const c = chapterAt(f.t);
        const tUrl = f.thumb + (f.version > 1 ? `?v=${f.version}` : '');
        return `<div class="item frame-it${i === m.sel ? ' is-sel' : ''}${f.inserted ? ' is-new' : ''}" data-i="${i}" role="button" tabindex="0" aria-pressed="${i === m.sel}">
          <span class="idx mono">${i + 1}</span>
          <span class="thumb"><img src="${tUrl}" alt="" loading="lazy"></span>
          <span class="it-txt"><b>${esc(f.name)}</b><span class="meta mono">${f.t.toFixed(3)} s</span><span class="chap"><i style="--c:${c.color}"></i>${esc(c.name)}</span></span>
          ${(f.notes || []).length ? '<span class="dot-warn" title="Changes not applied yet"></span>' : '<span></span>'}
        </div>`;
      })
      .join('');
  }

  const sel = $('.item.is-sel', list);
  if (sel) {
    const top = sel.offsetTop;
    const bot = top + sel.offsetHeight;
    if (top < list.scrollTop + 4) list.scrollTop = top - 8;
    else if (bot > list.scrollTop + list.clientHeight - 4) list.scrollTop = bot - list.clientHeight + 8;
  }
}

/* ---------- Views / Stage Layout ---------- */
function activeViews() {
  const m = M();
  const st = m.step;
  if (st === 'render') return m.rv === 'compare' ? (isA() ? ['a-mg', 'render'] : ['b-prev', 'render']) : ['render'];
  if (isA()) {
    if (st === 'edit') return m.split ? ['a-mg', 'a-out'] : ['a-mg'];
    return m.pv === 'both' ? ['a-mg', 'a-out'] : m.pv === 'mg' ? ['a-mg'] : ['a-out'];
  }
  if (st === 'edit') return m.split ? ['b-kf', 'b-out'] : ['b-kf'];
  return ['b-prev'];
}

function applyView() {
  if (!store.project) return;
  const m = M();
  const st = m.step;
  const a = isA();
  const sc = sceneA();
  const bd = boardB();

  $$('.mode-tab').forEach((t) => t.setAttribute('aria-selected', t.dataset.mode === store.mode));
  $('#app').dataset.mode = store.mode;
  $('#app').dataset.step = st;
  $('#projName').textContent = store.project.name;
  $('#railMainIc').innerHTML = ic(a ? 'layers' : 'storyboard', 20);
  $('#railMainTxt').textContent = a ? 'Layers' : 'Storyboard';

  $('#edTitle').textContent =
    st === 'edit' ? (a ? 'Motion editor' : 'Keyframe editor') : st === 'preview' ? (a ? 'Motion preview' : 'Sequence preview') : a ? 'V2V render' : 'I2V render';
  $('#edPill').innerHTML = ic(a ? 'video' : 'image', 14) + (a ? 'Video-to-video' : 'Image-to-video');

  const rp = $('#rendererPill');
  rp.hidden = !a;
  if (a) {
    rp.innerHTML = ic(sc.renderer === 'code_sandbox' ? 'code' : 'elements', 13) + (sc.renderer === 'code_sandbox' ? 'Code Sandbox' : '2D Composer');
  }

  const opts = st === 'render' ? TOOLS.render : TOOLS[store.mode][st];
  const cur = st === 'edit' ? m.tool : st === 'preview' ? m.pv : m.rv;
  $('#toolSeg').setAttribute('aria-label', st === 'edit' ? 'Tool' : st === 'preview' ? 'Preview source' : 'Render view');
  $('#toolSegLbl').textContent = st === 'edit' ? 'Tools' : st === 'preview' ? 'Preview source' : 'Render view';
  $('#toolSeg').innerHTML = opts.map(([v, l, i]) => `<button role="radio" aria-checked="${v === cur}" data-v="${v}">${ic(i, 14)}${l}</button>`).join('');

  $('#splitRow').hidden = st !== 'edit';
  $('#split').checked = m.split;
  $('#exportClipBtn').hidden = !a || st === 'render';
  $('#rebuildXfadeBtn').hidden = a || st === 'render';
  $('#renderAgain').hidden = !(st === 'render' && m.render.state !== 'running');
  $('#backEdit').hidden = st === 'edit';

  // Agent bar context
  $('#agentAction').hidden = !a;
  $('#agentActionB').hidden = a;
  $('#openCodeBtn').hidden = !a;
  syncAgentBarB();
  if (a) {
    $('#agentInput').placeholder = "Describe a motion edit, e.g. 'Add a bouncing orange sun' or 'Make bottle faster'";
    $('#agentSubmit').textContent = 'Apply';
  }

  // Stage pane aspect ratios & media sources
  const arA = sc.width / Math.max(1, sc.height);
  const arB = bd.width / Math.max(1, bd.height);
  $('.pane[data-view="a-mg"]').dataset.aspect = arA;
  $('.pane[data-view="a-out"]').dataset.aspect = arA;
  $('.pane[data-view="b-kf"]').dataset.aspect = arB;
  $('.pane[data-view="b-out"]').dataset.aspect = arB;
  $('.pane[data-view="b-prev"]').dataset.aspect = arB;
  $('.pane[data-view="render"]').dataset.aspect = a ? arA : arB;

  $('#aMgSub').textContent = `${sc.renderer === 'code_sandbox' ? 'code' : 'canvas'} · ${sc.width}×${sc.height}`;

  setVideoSrc($('#vAout'), sc.last_render_url);
  $('#aOutEmpty').hidden = Boolean(sc.last_render_url);

  setVideoSrc($('#vBout'), bd.last_render_url);
  $('#bOutEmpty').hidden = Boolean(bd.last_render_url);

  if (!a) {
    const k = st === 'render' ? 'xfade' : m.pv;
    const prevUrl = k === 'anim' ? bd.animatic_url || bd.crossfade_url : k === 'xfade' ? bd.crossfade_url : bd.last_render_url;
    setVideoSrc($('#vBprev'), prevUrl);
    $('#bPrevEmpty').hidden = Boolean(prevUrl);
    $('#bPrevCap').innerHTML =
      k === 'anim'
        ? 'Animatic <span class="cap-sub">reference</span>'
        : k === 'xfade'
          ? 'Crossfade draft <span class="cap-sub">timed anchors · no diffusion</span>'
          : 'Last render <span class="cap-sub">I2V</span><span class="badge" data-stale></span>';
  }

  const renderUrl = a ? sc.last_render_url : bd.last_render_url;
  setVideoSrc($('#vRender'), renderUrl);
  const nz = $('#noise');
  if (a && arA < 1) {
    nz.width = 27;
    nz.height = 48;
  } else {
    nz.width = 48;
    nz.height = 27;
  }

  const vs = activeViews();
  $$('.pane').forEach((p) => (p.hidden = !vs.includes(p.dataset.view)));

  $('#tlLabel').textContent = st === 'edit' ? (a ? 'Replay motion' : 'Play keyframes') : st === 'preview' ? (a ? 'Replay motion' : 'Play sequence') : 'Play render';
  $('#tcDur').textContent = fmtTC(a ? sc.dur : bd.dur);
  setRange($('#zoom'), m.zoom);

  updateRenderPane();
  applyStudyConditionUI();
  refreshMeta();
  requestAnimationFrame(() => {
    layoutStage();
    seek(m.t);
    renderStudyTargetOverlay();
  });
}

function layoutStage() {
  const st = $('#stage');
  if (!st) return;
  const W = st.clientWidth - 28;
  const H = st.clientHeight - 28 - 54;
  const panes = $$('.pane', st).filter((p) => !p.hidden);
  const n = panes.length;
  if (!n || W <= 0 || H <= 0) return;
  const ar = +panes[0].dataset.aspect || 1.7778;
  const gap = 18;
  let fh = H;
  let fw = fh * ar;
  if (fw * n + gap * (n - 1) > W) {
    fw = (W - gap * (n - 1)) / n;
    fh = fw / ar;
  }
  panes.forEach((p) => {
    const f = $('.frame', p);
    f.style.width = Math.max(80, Math.floor(fw)) + 'px';
    f.style.height = Math.max(80, Math.floor(fh)) + 'px';
    p.style.width = Math.max(80, Math.floor(fw)) + 'px';
  });
  if (isA()) {
    renderModeAFrame(store.ui.motion.t);
    updateAOverlay();
  } else {
    updateBOverlay();
  }
}

function renderInspector() {
  $$('[data-for]').forEach((el) => (el.hidden = el.dataset.for !== store.mode));
  if (isA()) renderModeAInspector();
  else renderModeBInspector();
}

function renderModeAll() {
  if (!store.project) return;
  renderLeft();
  renderInspector();
  if (isA()) {
    buildAOverlay();
    renderModeAFrame(store.ui.motion.t);
  } else {
    showFrameImage();
    buildBOverlay();
  }
  applyView();
  buildTimeline();
}

function setMode(mode) {
  if (mode === store.mode) return;
  pause();
  stopTransition();
  store.mode = mode;
  if (store.rail !== 'main' && store.rail !== 'media') store.rail = 'main';
  $('#vAcard')?.pause();
  $('.insp').scrollTop = 0;
  renderModeAll();
}

function setStep(step) {
  const m = M();
  if (m.step === step) return;
  pause();
  m.step = step;
  applyView();
  if (isA()) updateAOverlay();
  else updateBOverlay();
}

function selectLayer(id) {
  const m = store.ui.motion;
  if (m.sel === id) return;
  m.sel = id;
  const L = selLayer();
  if (L && (m.t < L.start || m.t > L.end)) seek(L.start + 0.02);
  renderLeft();
  renderModeAInspector();
  updateRenderPreviewCard(true);
  buildAOverlay();
  buildTimeline();
}

/* ---------- Hidden File Upload Orchestrator ---------- */
let uploadIntent = 'asset';

function triggerFileUpload(accept, intent) {
  uploadIntent = intent;
  const inp = $('#hiddenUpload');
  inp.accept = accept;
  inp.value = '';
  inp.click();
}

/* ---------- Bind Global UI Events ---------- */
function bindAll() {
  $$('.mode-tab').forEach((t) => t.addEventListener('click', () => setMode(t.dataset.mode)));
  $$('.step').forEach((b) => b.addEventListener('click', () => setStep(b.dataset.step)));
  $('#openProjects').addEventListener('click', openProjectsModal);
  $('#openStudy').addEventListener('click', () => openStudyModal('setup'));
  $('#openProviders').addEventListener('click', openProvidersModal);
  $('#openCodeBtn').addEventListener('click', openCodeEditorModal);
  $('#approve').addEventListener('click', startApprovedRender);
  $('#renderAgain').addEventListener('click', startApprovedRender);
  $('#exportClipBtn').addEventListener('click', exportEditableMotionClip);
  $('#rebuildXfadeBtn').addEventListener('click', () => rebuildCrossfadeDraft());
  $('#backEdit').addEventListener('click', () => setStep('edit'));
  $('#undo').addEventListener('click', undo);
  $('#redo').addEventListener('click', redo);

  $('#toolSeg').addEventListener('click', (e) => {
    const b = e.target.closest('button[data-v]');
    if (!b) return;
    const m = M();
    const v = b.dataset.v;
    if (m.step === 'edit') m.tool = v;
    else if (m.step === 'preview') {
      pause();
      m.pv = v;
    } else {
      pause();
      m.rv = v;
    }
    applyView();
    if (isA()) updateAOverlay();
    else updateBOverlay();
  });

  $('#split').addEventListener('change', (e) => {
    pause();
    M().split = e.target.checked;
    applyView();
  });

  $$('.rb-tab').forEach((t) =>
    t.addEventListener('click', () => {
      $$('.rb-tab').forEach((x) => x.setAttribute('aria-selected', x === t));
      $$('.rb-panel').forEach((p) => (p.hidden = p.dataset.rb !== t.dataset.rb));
    })
  );

  $$('.tab[data-ltab]').forEach((t) =>
    t.addEventListener('click', () => {
      M().ltab = t.dataset.ltab;
      store.rail = t.dataset.ltab === 'assets' ? 'media' : 'main';
      renderLeft();
    })
  );

  $$('.rail-btn').forEach((b) =>
    b.addEventListener('click', () => {
      const r = b.dataset.rail;
      store.rail = r;
      if (r === 'main') M().ltab = 'main';
      else if (r === 'media') M().ltab = 'assets';
      renderLeft();
    })
  );

  $('#leftAdd').addEventListener('click', () => {
    if (isBaseline()) {
      toast('Direct editing is locked in Baseline condition — use the AI prompt bar.');
      return;
    }
    if (isA()) addComposedLayer(SHAPE_PALETTE[0]);
    else insertInBetween(seek);
  });

  // Left list delegated clicks
  const list = $('#leftList');
  list.addEventListener('click', async (e) => {
    const shapeBtn = e.target.closest('[data-add-shape]');
    if (shapeBtn) {
      const spec = SHAPE_PALETTE.find((x) => x.id === shapeBtn.dataset.addShape);
      if (spec) addComposedLayer(spec);
      return;
    }
    if (e.target.closest('#addTextCardBtn')) {
      const txt = $('#quickTextIn')?.value.trim() || 'Motion Title';
      if (!isA()) setMode('motion');
      addComposedLayer({ name: txt.slice(0, 22), kind: 'text', text: txt, fill: '#FFFFFF', box: { x: 18, y: 12, w: 64, h: 12 }, path: [[50, 18], [50, 16], [50, 16], [50, 16]], preset: 'float' });
      return;
    }
    if (e.target.closest('#addLowerThirdBtn')) {
      const txt = $('#quickTextIn')?.value.trim() || 'Caption';
      if (!isA()) setMode('motion');
      addComposedLayer({ name: 'Lower third', kind: 'text', text: txt, fill: '#38C6CD', font_size: 26, box: { x: 14, y: 80, w: 72, h: 10 }, path: [[30, 85], [44, 85], [50, 85], [50, 85]], preset: 'none' });
      return;
    }
    if (e.target.closest('#uploadAssetBtn')) {
      triggerFileUpload('.png,.jpg,.jpeg,.webp,.svg,.mp4,.webm', 'asset');
      return;
    }
    if (e.target.closest('#uploadAudioBtn')) {
      triggerFileUpload('.mp3,.wav,.ogg', 'audio');
      return;
    }
    if (e.target.closest('#clearAudioBtn')) {
      beginEdit();
      sceneA().audio_url = null;
      commitEdit();
      renderLeft();
      toast('Audio track removed');
      return;
    }
    if (e.target.closest('#sbOpenGen')) {
      openGenerateStoryboardModal();
      return;
    }
    if (e.target.closest('#sbAddBtwBtn')) {
      insertInBetween(seek);
      return;
    }
    if (e.target.closest('#sbUploadKfBtn')) {
      triggerFileUpload('.png,.jpg,.jpeg,.webp', 'keyframe');
      return;
    }
    const histUse = e.target.closest('[data-hist-use]');
    if (histUse) {
      const f = curFrame();
      const v = f && (f.history || []).find((x) => x.src === histUse.dataset.histUse);
      if (!v) return;
      beginEdit();
      f.src = v.src;
      f.thumb = v.thumb;
      f.prompt = v.prompt;
      commitEdit();
      showFrameImage();
      notify('all');
      toast(`Frame ${M().sel + 1} restored to v${v.version}`);
      return;
    }
    const useAsset = e.target.closest('[data-use-asset]');
    if (useAsset) {
      const asset = store.project.assets.find((x) => x.id === useAsset.dataset.useAsset);
      if (!asset) return;
      if (isA()) {
        addComposedLayer({
          name: asset.name.replace(/\.[^.]+$/, '').slice(0, 20),
          kind: 'image',
          image_url: asset.url,
          thumb: asset.thumb_url || asset.url,
          box: { x: 26, y: 24, w: 36, h: 36 },
          preset: 'float',
        });
      } else {
        toast('Tip: Use Elements → Upload custom keyframe to insert an image directly into the storyboard.');
      }
      return;
    }

    const it = e.target.closest('.item');
    if (!it || it.classList.contains('asset')) return;
    if (isA()) {
      const L = sceneA().layers.find((l) => l.id === it.dataset.id);
      if (!L) return;
      const act = e.target.closest('[data-act]');
      if (act) {
        if (isBaseline()) {
          toast('Direct layer controls are locked in Baseline condition — use the AI prompt bar.');
          return;
        }
        beginEdit();
        if (act.dataset.act === 'vis') L.visible = !L.visible;
        else L.locked = !L.locked;
        commitEdit();
        renderLeft();
        buildTimeline();
        renderModeAFrame(store.ui.motion.t);
        updateAOverlay();
        updateRenderPreviewCard(false);
        return;
      }
      selectLayer(L.id);
    } else {
      selectFrame(+it.dataset.i, { onSeek: seek });
    }
  });

  // Hidden upload handler
  $('#hiddenUpload').addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (!file || !store.project) return;
    try {
      if (uploadIntent === 'keyframe') {
        const kf = await api.uploadKeyframe(store.project.id, file, store.ui.keyframes.t, file.name.replace(/\.[^.]+$/, ''), 'Custom uploaded keyframe');
        const fresh = await api.getProject(store.project.id);
        store.project.keyframes.frames = fresh.keyframes.frames;
        const idx = store.project.keyframes.frames.findIndex((f) => f.id === kf.id);
        selectFrame(idx >= 0 ? idx : 0, { onSeek: seek });
        toast(`Inserted uploaded keyframe "${kf.name}"`);
      } else {
        const rec = await api.uploadAsset(store.project.id, file);
        store.project.assets.unshift(rec);
        if (uploadIntent === 'audio') {
          beginEdit();
          sceneA().audio_url = rec.url;
          commitEdit();
          toast(`Attached audio "${rec.name}"`);
        } else {
          toast(`Uploaded "${rec.name}"`);
        }
        renderLeft();
      }
    } catch (err) {
      toast('Upload failed: ' + err.message);
    }
  });

  // AI Agent Prompt Bar
  $('#agentActionB').addEventListener('change', syncAgentBarB);
  $('#agentForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const prompt = $('#agentInput').value.trim();
    if (!prompt || !store.project) return;
    const btn = $('#agentSubmit');
    btn.disabled = true;

    try {
      if (isA()) {
        btn.textContent = 'Thinking…';
        const action = $('#agentAction').value;
        const res = await api.runMotionAgent(store.project.id, {
          prompt,
          action,
          selected_layer_id: store.ui.motion.sel,
          scene_snapshot: sceneA(),
        });
        beginEdit();
        store.project.motion = res.scene;
        for (const L of store.project.motion.layers) {
          if (!L.box0) L.box0 = { ...L.box };
        }
        if (!store.project.motion.layers.find((l) => l.id === store.ui.motion.sel)) {
          store.ui.motion.sel = store.project.motion.layers[0]?.id || null;
        }
        resetSandboxCache();
        commitEdit({ source: 'agent' });
        emitStudyEvent('agent_prompt', {
          mode: 'motion',
          action,
          prompt_len: prompt.length,
          latency_ms: res.latency_ms,
          provider: res.provider,
        });
        $('#agentInput').value = '';
        renderModeAll();
        toast(`${res.summary} (${res.latency_ms} ms)`);
      } else if ($('#agentActionB').value === 'agent') {
        btn.textContent = 'Working…';
        $('#bFrame').classList.add('is-regen');
        await scheduleSave(true);
        const cur = curFrame();
        const res = await api.runKeyframeAgent(store.project.id, {
          prompt,
          selected_frame_id: cur?.id || null,
          keyframes_snapshot: store.project.keyframes,
        });
        beginEdit();
        store.project.keyframes = res.keyframes;
        // Stay on the same keyframe (and move the playhead with it if it was retimed)
        const F = store.project.keyframes.frames;
        const keep = Math.max(0, F.findIndex((f) => f.id === cur?.id));
        store.ui.keyframes.sel = Math.min(keep, F.length - 1);
        store.ui.keyframes.t = F[store.ui.keyframes.sel].t;
        commitEdit({ source: 'agent' });
        emitStudyEvent('agent_prompt', {
          mode: 'keyframes',
          action: 'keyframe_agent',
          prompt_len: prompt.length,
          latency_ms: res.latency_ms,
          provider: res.provider,
          ops: res.ops,
        });
        $('#agentInput').value = '';
        renderModeAll();
        const nOps = res.ops.length;
        toast(nOps ? `${res.summary} (${(res.latency_ms / 1000).toFixed(1)} s)` : `No change: ${res.summary}`);
      } else {
        btn.textContent = 'Generating…';
        const sb = await api.generateStoryboard(store.project.id, { prompt, num_frames: 6, dur: 6 });
        beginEdit();
        store.project.keyframes = sb;
        store.ui.keyframes.sel = 0;
        store.ui.keyframes.t = sb.frames[0]?.t || 0;
        commitEdit({ source: 'agent' });
        emitStudyEvent('agent_prompt', {
          mode: 'keyframes',
          action: 'generate_storyboard',
          prompt_len: prompt.length,
          frames: sb.frames.length,
        });
        $('#agentInput').value = '';
        renderModeAll();
        toast(`Generated ${sb.frames.length}-keyframe storyboard`);
      }
    } catch (err) {
      toast('Agent error: ' + err.message);
    } finally {
      btn.disabled = false;
      $('#bFrame').classList.remove('is-regen');
      if (isA()) btn.textContent = 'Apply';
      else syncAgentBarB();
    }
  });

  // Playback controls
  $('#play').addEventListener('click', () => (store.playing ? pause() : play()));
  $('#loopBtn').addEventListener('click', (e) => {
    store.loop = !store.loop;
    const b = e.currentTarget;
    b.classList.toggle('is-on', store.loop);
    b.setAttribute('aria-pressed', store.loop);
  });
  $('#rateSel').addEventListener('change', (e) => {
    store.rate = +e.target.value;
    syncVideos().forEach((v) => (v.playbackRate = store.rate));
  });

  bindModeAInspectorEvents(renderModeAll);
  bindModeBInspectorEvents(seek);
  bindTimelineEvents({ onSeek: seek, onPlay: play, onPause: pause, onSelectLayer: selectLayer });

  // Global keyboard shortcuts
  document.addEventListener('keydown', (e) => {
    const tag = (e.target.tagName || '').toLowerCase();
    const typing = tag === 'input' || tag === 'textarea' || tag === 'select';
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z' && !typing) {
      e.preventDefault();
      e.shiftKey ? redo() : undo();
      return;
    }
    if (typing) return;
    if (e.key === ' ' && !e.target.closest('button,[role=button]')) {
      e.preventDefault();
      store.playing ? pause() : play();
    } else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      const d = e.key === 'ArrowRight' ? 1 : -1;
      if (isA()) {
        pause();
        seek(M().t + d * 0.05);
      } else {
        selectFrame(store.ui.keyframes.sel + d, { onSeek: seek });
      }
      e.preventDefault();
    }
  });

  // Observers for crisp responsive layout
  new ResizeObserver(() => layoutStage()).observe($('#stage'));
  let rw = 0;
  new ResizeObserver((entries) => {
    const w = Math.round(entries[0].contentRect.width);
    if (w !== rw) {
      rw = w;
      if (isA()) buildTimeline();
    }
  }).observe($('#tlScroll'));

  // Subscribe to store notifications
  onStateChange((topic) => {
    if (topic === 'all') renderModeAll();
    else if (topic === 'meta') refreshMeta();
    else if (topic === 'pos') syncPosInputs();
    else if (topic === 'left') renderLeft();
    else if (topic === 'inspector') renderInspector();
    else if (topic === 'timeline') buildTimeline();
    else if (topic === 'view') applyView();
  });
}

async function boot() {
  $$('[data-ic]').forEach((el) => el.insertAdjacentHTML('afterbegin', ic(el.dataset.ic, +el.dataset.s || 18)));
  $('#play').innerHTML = ic('play', 18);
  bindAll();
  initStudyMode();

  try {
    const list = await api.listProjects();
    store.projectsList = list;
    const params = new URLSearchParams(location.search);
    const reqPid = params.get('project');
    const reqMode = params.get('mode') || (location.hash.slice(1) === 'keyframes' ? 'keyframes' : null);
    const targetId = (reqPid && list.find((p) => p.id === reqPid)?.id) || list.find((p) => p.id === 'demo-orvelle')?.id || list[0]?.id;

    if (targetId) {
      const doc = await api.getProject(targetId);
      loadProjectIntoStore(doc, reqMode);
    } else {
      const created = await api.createProject({ name: 'Starter Studio', template: 'bounce_demo' });
      loadProjectIntoStore(created, reqMode);
    }
  } catch (err) {
    toast('Failed to load studio backend: ' + err.message);
    console.error(err);
  }

  startLoop(drawRenderNoiseTick);
}

boot();
