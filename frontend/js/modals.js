/** Studio modals: Project Manager, AI Model Providers, Mode A Code Scene Editor, and Mode B Storyboard Generator. */

import { api } from './api.js';
import { ic } from './icons.js';
import { $, $$, beginEdit, commitEdit, esc, loadProjectIntoStore, notify, sceneA, scheduleSave, store, toast } from './state.js';
import { renderModeAFrame, resetSandboxCache } from './modeA/engine.js';

export function closeModal() {
  const bg = $('#modalBg');
  bg.hidden = true;
  bg.innerHTML = '';
}

export function showModal(title, bodyHTML, footHTML = '', { wide = false } = {}) {
  const bg = $('#modalBg');
  bg.innerHTML = `
    <div class="modal${wide ? ' wide' : ''}" role="dialog" aria-modal="true">
      <div class="modal-head">
        <h3>${esc(title)}</h3>
        <button type="button" class="icon-btn sm" id="modalClose" aria-label="Close">${ic('close', 16)}</button>
      </div>
      <div class="modal-body">${bodyHTML}</div>
      ${footHTML ? `<div class="modal-foot">${footHTML}</div>` : ''}
    </div>`;
  bg.hidden = false;
  $('#modalClose').addEventListener('click', closeModal);
  bg.onclick = (e) => {
    if (e.target === bg) closeModal();
  };
}

/* ---------- Project Switcher & New Project Modal ---------- */
export async function openProjectsModal() {
  const projects = await api.listProjects();
  store.projectsList = projects;

  const listHTML = projects
    .map(
      (p) => `
      <div class="proj-card${p.id === store.project?.id ? ' is-cur' : ''}" data-pid="${p.id}">
        <div style="flex:1;min-width:0">
          <div style="font-weight:700;font-size:14px">${esc(p.name)}</div>
          <div class="hint">${esc(p.description || 'Interactive Video Studio project')}</div>
          <div class="hint mono" style="margin-top:3px">${p.layer_count} layers · ${p.frame_count} keyframes · ${p.render_count} renders</div>
        </div>
        <button type="button" class="btn btn-ghost xs" data-act="dup" data-pid="${p.id}">Duplicate</button>
        ${projects.length > 1 ? `<button type="button" class="icon-btn xs danger" data-act="del" data-pid="${p.id}" title="Delete">${ic('trash', 15)}</button>` : ''}
      </div>`
    )
    .join('');

  const body = `
    <div class="field">
      <span class="f-lbl">Your projects</span>
      <div style="display:flex;flex-direction:column;gap:8px;max-height:220px;overflow:auto">${listHTML}</div>
    </div>
    <hr style="border:0;border-top:1px solid var(--line);margin:4px 0">
    <form id="newProjForm" style="display:flex;flex-direction:column;gap:10px">
      <span class="f-lbl">Create new project</span>
      <div class="two">
        <label class="field"><span>Project name</span><input id="npName" class="sel" style="height:34px" value="New Motion Study" required></label>
        <label class="field"><span>Template</span>
          <select id="npTpl" class="sel" style="height:34px">
            <option value="bounce_demo">Sun &amp; Character (2D Composer)</option>
            <option value="blank_canvas">Blank 2D Canvas</option>
            <option value="blank_code">Blank Code Sandbox (JS)</option>
            <option value="orvelle_demo">Orvelle + A Life in 15s (Full Demo)</option>
          </select>
        </label>
      </div>
      <div class="two">
        <label class="field"><span>Aspect ratio</span>
          <select id="npAspect" class="sel" style="height:34px">
            <option value="16:9">16:9 Landscape (960×540)</option>
            <option value="9:16">9:16 Vertical (504×896)</option>
            <option value="1:1">1:1 Square (720×720)</option>
          </select>
        </label>
        <label class="field"><span>Duration (seconds)</span>
          <input id="npDur" type="number" min="2" max="20" step="0.5" value="5" class="sel mono" style="height:34px">
        </label>
      </div>
      <div><button type="submit" class="btn btn-primary sm">${ic('plus', 15)} Create &amp; Open Project</button></div>
    </form>`;

  showModal('Projects', body);

  $$('.proj-card').forEach((card) => {
    card.addEventListener('click', async (e) => {
      const act = e.target.closest('[data-act]');
      const pid = card.dataset.pid;
      if (act) {
        e.stopPropagation();
        if (act.dataset.act === 'dup') {
          const dup = await api.duplicateProject(pid);
          loadProjectIntoStore(dup);
          closeModal();
          toast(`Duplicated as "${dup.name}"`);
        } else if (act.dataset.act === 'del') {
          await api.deleteProject(pid);
          if (pid === store.project?.id) {
            const rem = await api.listProjects();
            if (rem.length) loadProjectIntoStore(await api.getProject(rem[0].id));
          }
          openProjectsModal();
          toast('Project deleted');
        }
        return;
      }
      if (pid === store.project?.id) {
        closeModal();
        return;
      }
      await scheduleSave(true);
      const doc = await api.getProject(pid);
      loadProjectIntoStore(doc);
      closeModal();
      toast(`Opened "${doc.name}"`);
    });
  });

  $('#newProjForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    await scheduleSave(true);
    const created = await api.createProject({
      name: $('#npName').value.trim() || 'Untitled Project',
      template: $('#npTpl').value,
      aspect: $('#npAspect').value,
      dur: Number($('#npDur').value) || 5,
    });
    loadProjectIntoStore(created);
    closeModal();
    toast(`Created "${created.name}"`);
  });
}

/* ---------- AI Model Providers Settings Modal ---------- */
const SLOT_LABELS = {
  motion_agent: 'Mode A · Motion Agent (LLM)',
  keyframe_image: 'Mode B · Keyframe Image Gen / Edit',
  v2v: 'Mode A · Video-to-Video Renderer (V2V)',
  i2v: 'Mode B · Image-to-Video Renderer (I2V)',
};

export async function openProvidersModal() {
  const list = await api.listProviders();
  store.providers = list;

  const grouped = ['motion_agent', 'keyframe_image', 'v2v', 'i2v'].map((slot) => {
    const items = list.filter((x) => x.slot === slot);
    return `
      <div class="field">
        <span class="f-lbl">${SLOT_LABELS[slot]}</span>
        ${items
          .map(
            (p) => `
            <div class="prov-row">
              <div style="min-width:0">
                <div style="font-weight:700;font-size:13px">${esc(p.label)}
                  <span class="tag">${p.kind.replace('_', ' ')}</span>
                  ${p.active ? '<span class="badge ok" style="margin-left:6px">Active</span>' : ''}
                </div>
                <div class="hint">${esc(p.note)}</div>
              </div>
              <button type="button" class="btn ${p.active ? 'btn-ghost' : 'btn-primary'} xs" data-slot="${slot}" data-pid="${p.id}" ${p.active || !p.available ? 'disabled' : ''}>
                ${p.active ? 'Selected' : p.available ? 'Use' : 'Unavailable'}
              </button>
            </div>`
          )
          .join('')}
      </div>`;
  });

  showModal(
    'AI Model Providers',
    `<div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
       <p class="hint" style="flex:1;min-width:220px">Switch between local RTX A6000 GPU models (GPUs 4–6), fast offline mocks, and external APIs on the fly.</p>
       <button type="button" class="btn btn-ghost sm" id="preloadGpuBtn">${ic('sparkle', 14)} Warm up active GPU models</button>
     </div>${grouped.join('')}`
  );

  $('#preloadGpuBtn')?.addEventListener('click', async () => {
    const btn = $('#preloadGpuBtn');
    btn.disabled = true;
    btn.textContent = 'Loading GPU models…';
    try {
      const res = await api.preloadProviders();
      toast('Loaded GPU models: ' + (Object.keys(res.loaded).join(', ') || 'none active'));
      openProvidersModal();
    } catch (err) {
      toast('Preload failed: ' + err.message);
      btn.disabled = false;
      btn.textContent = 'Warm up active GPU models';
    }
  });

  $$('[data-slot][data-pid]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      try {
        await api.setProvider(btn.dataset.slot, btn.dataset.pid);
        toast(`Switched ${btn.dataset.slot} → ${btn.dataset.pid}`);
        openProvidersModal();
      } catch (err) {
        toast(err.message);
      }
    });
  });
}

/* ---------- Mode A Code Scene Editor Modal ---------- */
export function openCodeEditorModal() {
  const sc = sceneA();
  if (!sc) return;
  const starterCode =
    sc.code ||
    `export function render(ctx, t, dur, state) {\n  const W = ctx.canvas.width, H = ctx.canvas.height;\n  const g = ctx.createLinearGradient(0, 0, 0, H);\n  g.addColorStop(0, state.bg_color || '#0F1518');\n  g.addColorStop(1, state.bg_color2 || '#1C2A32');\n  ctx.fillStyle = g;\n  ctx.fillRect(0, 0, W, H);\n  for (const L of state.layers) {\n    if (!L.visible || L.kind === 'camera' || t < L.start || t > L.end) continue;\n    state.drawDefaultLayer(ctx, L, state.evalLayer(L, t), W, H);\n  }\n}`;

  const body = `
    <p class="hint">Edit the parameterized JavaScript Canvas 2D scene directly. Every layer in the left panel is passed inside <code>state.layers</code> with live <code>state.evalLayer(L, t)</code> kinematics.</p>
    <textarea id="codeArea" class="code-editor" spellcheck="false">${esc(starterCode)}</textarea>`;
  const foot = `
    <button type="button" class="btn btn-ghost sm" id="codeSwitch2D">Switch back to 2D Composer</button>
    <button type="button" class="btn btn-primary sm" id="codeApply">Apply &amp; Run Code Scene</button>`;

  showModal('Code Scene Editor (Mode A Sandbox)', body, foot, { wide: true });

  $('#codeSwitch2D').addEventListener('click', () => {
    beginEdit();
    sc.renderer = 'canvas2d';
    commitEdit();
    closeModal();
    notify('all');
    toast('Switched to 2D Canvas Composer');
  });

  $('#codeApply').addEventListener('click', () => {
    beginEdit();
    sc.renderer = 'code_sandbox';
    sc.code = $('#codeArea').value;
    resetSandboxCache();
    commitEdit();
    closeModal();
    notify('all');
    renderModeAFrame(store.ui.motion.t);
    toast('Code scene applied live');
  });
}

/* ---------- Mode B Generate Storyboard Modal ---------- */
export function openGenerateStoryboardModal() {
  const body = `
    <form id="genSbForm" style="display:flex;flex-direction:column;gap:12px">
      <label class="field"><span>Story / Scene Brief</span>
        <textarea id="sbPrompt" rows="3" required placeholder="e.g. A traveler in a yellow coat walking across a meadow from dawn to golden sunset"></textarea>
      </label>
      <div class="two">
        <label class="field"><span>Number of keyframes</span>
          <input id="sbCount" type="number" min="2" max="12" value="6" class="sel mono" style="height:34px">
        </label>
        <label class="field"><span>Clip duration (s)</span>
          <input id="sbDur" type="number" min="2" max="18" step="0.5" value="6" class="sel mono" style="height:34px">
        </label>
      </div>
      <div style="display:flex;justify-content:flex-end;gap:8px">
        <button type="submit" class="btn btn-primary sm" id="sbGoBtn">${ic('sparkle', 15)} Generate Realistic Storyboard</button>
      </div>
    </form>`;

  showModal('Generate Storyboard (Mode B)', body);

  $('#genSbForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = $('#sbGoBtn');
    btn.disabled = true;
    btn.textContent = 'Generating keyframes…';
    try {
      const sb = await api.generateStoryboard(store.project.id, {
        prompt: $('#sbPrompt').value.trim(),
        num_frames: Number($('#sbCount').value) || 6,
        dur: Number($('#sbDur').value) || 6,
      });
      beginEdit();
      store.project.keyframes = sb;
      store.ui.keyframes.sel = 0;
      store.ui.keyframes.t = sb.frames[0]?.t || 0;
      commitEdit();
      closeModal();
      notify('all');
      toast(`Generated ${sb.frames.length}-keyframe storyboard + crossfade draft`);
    } catch (err) {
      toast('Storyboard generation failed: ' + err.message);
      btn.disabled = false;
      btn.textContent = 'Generate Realistic Storyboard';
    }
  });
}
