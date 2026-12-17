/**
 * HCI Study Mode Controller (AI618 Team 18 · Slides 20–21):
 *  - Setup modal: Participant ID, Counterbalance Order (AB / BA / Pilot), Condition (Baseline vs Ours),
 *    matched Task Presets (T1a, T1b, T2, B1), and matched Render Budget.
 *  - Baseline Condition Lock: isolates prompt-only editing (same Agent -> same V2V) by locking direct
 *    manipulation controls while preserving live playback, target guide, AI prompt bar, and Approve & Render.
 *  - Animated T1 Target Reference Overlay: renders the ground-truth dashed Bezier path + live target ghost.
 *  - Post-Trial Evaluation Survey: NASA-TLX, CSI, Perceived Control/Ownership, 10-item SUS, and Debrief notes.
 *  - Sessions & Export tab: live trials table + one-click Trials CSV, Events CSV, and JSON export.
 */

import { api } from './api.js';
import { ic } from './icons.js';
import {
  $,
  $$,
  clamp,
  curFrame,
  emitStudyEvent,
  esc,
  isA,
  isBaseline,
  loadProjectIntoStore,
  M,
  notify,
  registerStudySync,
  sceneA,
  scheduleSave,
  store,
  studyElapsedSeconds,
  toast,
} from './state.js';
import { bezEase, bezPoint } from './modeA/engine.js';
import { closeModal, showModal } from './modals.js';
import { pause } from './playback.js';

const SUS_QUESTIONS = [
  'I think that I would like to use this system frequently.',
  'I found the system unnecessarily complex.',
  'I thought the system was easy to use.',
  'I think that I would need technical support to use this system.',
  'I found the various functions in this system were well integrated.',
  'I thought there was too much inconsistency in this system.',
  'Most people would learn to use this system very quickly.',
  'I found the system very cumbersome to use.',
  'I felt very confident using the system.',
  'I needed to learn a lot of things before I could get going.',
];

let cachedTasks = [];
let timerHandle = null;

function fmtMMSS(sec) {
  const s = Math.max(0, Math.floor(sec));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
}

function fidSummary(f) {
  if (f.path_rmse_pct != null) return `RMSE ${f.path_rmse_pct}% / ${f.timing_err_s}s`;
  const pos = f.pos_err_pct != null ? `${f.pos_err_pct}%` : 'pos n/a';
  return `pos ${pos} / ${f.timing_err_s}s${f.success ? ' ✓' : ''}`;
}

async function ensureTasks() {
  if (!cachedTasks.length) {
    cachedTasks = await api.studyTasks();
  }
  return cachedTasks;
}

export function initStudyMode() {
  registerStudySync(syncStudyBanner);

  $('#sbTargetToggle')?.addEventListener('change', (e) => {
    store.study.showTarget = e.target.checked;
    emitStudyEvent('target_toggle', { visible: store.study.showTarget });
    renderStudyTargetOverlay();
  });
  $('#sbBriefBtn')?.addEventListener('click', openTaskBriefModal);
  $('#sbFinishBtn')?.addEventListener('click', openFinishSurveyModal);
  $('#sbExitBtn')?.addEventListener('click', () => abortOrExitStudy());

  if (!timerHandle) {
    timerHandle = setInterval(() => {
      if (store.study.active) {
        const el = $('#sbTimer');
        if (el) el.textContent = fmtMMSS(studyElapsedSeconds());
      }
    }, 500);
  }
}

export function syncStudyBanner() {
  const active = store.study.active;
  const t = store.study.trial;
  const p = store.study.preset;
  const app = $('#app');
  const banner = $('#studyBanner');
  const dot = $('#studyDot');

  if (dot) dot.hidden = !active;
  if (!banner || !app) return;

  if (!active || !t || !p) {
    app.removeAttribute('data-study');
    app.removeAttribute('data-condition');
    banner.hidden = true;
    renderStudyTargetOverlay();
    return;
  }

  app.dataset.study = 'active';
  app.dataset.condition = t.condition;
  banner.hidden = false;

  const pill = $('#sbCondPill');
  pill.className = `sb-pill ${t.condition}`;
  pill.textContent = t.condition === 'baseline' ? 'Baseline · Prompt-Only' : 'Ours · Direct Visual';

  $('#sbPart').textContent = `${t.participant_id} (${t.counterbalance_order})`;
  $('#sbTask').textContent = `${p.code}: ${p.title}`;
  $('#sbTimer').textContent = fmtMMSS(studyElapsedSeconds());

  const used = t.full_renders || 0;
  const budget = t.render_budget || 3;
  const bEl = $('#sbBudget');
  bEl.textContent = `Renders ${used}/${budget}`;
  bEl.classList.toggle('is-limit', used >= budget);

  const hasTarget = Boolean(p.target || p.kf_target);
  const tgtWrap = $('#sbTargetWrap');
  if (tgtWrap) tgtWrap.hidden = !hasTarget;
  const tgtChk = $('#sbTargetToggle');
  if (tgtChk) tgtChk.checked = store.study.showTarget;
}

export function applyStudyConditionUI() {
  const base = isBaseline();
  const notice = $('#baselineLockNotice');
  if (notice) notice.hidden = !base;
  const noticeB = $('#baselineLockNoticeB');
  if (noticeB) noticeB.hidden = !base;

  // Mode B Baseline: the Keyframe Agent prompt bar is the only way to change the storyboard
  const kfInsp = $('.insp-body[data-for="keyframes"]');
  if (kfInsp) {
    for (const sel of ['#bDelF', '#bTime', '#bTUp', '#bTDn', '#bPrompt', '#bKeep', '#bUpdate']) {
      $$(sel, kfInsp).forEach((el) => {
        el.disabled = base;
      });
    }
  }

  // Disable direct-manipulation form inputs in Mode A inspector when in Baseline condition
  const motionInsp = $('.insp-body[data-for="motion"]');
  if (motionInsp) {
    const directSelectors = [
      '#aPosX',
      '#aPosY',
      '#aStart',
      '#aEnd',
      '#aDelLayer',
      '#aPresets button',
      '#aStretch',
      '#aOrbit',
      '#aSpeed',
      '#aEasing',
      '#aFillColor',
      '#aShapeSel',
      '#aTextVal',
      '#aLayerLoop',
      '#aRenderer',
    ];
    for (const sel of directSelectors) {
      $$(sel, motionInsp).forEach((el) => {
        el.disabled = base;
      });
    }
  }

  // Keep matched Mode A tab active during controlled T1/T2 trials
  const activePreset = store.study.active ? store.study.preset : null;
  $$('.mode-tab').forEach((tab) => {
    tab.disabled = Boolean(activePreset && tab.dataset.mode !== activePreset.mode);
  });

  syncStudyBanner();
}

/** Draw the ground-truth Target Path + animated Target Ghost for T1a/T1b in both Baseline and Studio conditions. */
export function renderStudyTargetOverlay() {
  renderKfStudyTarget();
  const layer = $('#aStudyTarget');
  if (!layer) return;
  const tgt = store.study.active ? store.study.preset?.target : null;
  const m = store.ui.motion;
  const show = Boolean(tgt && store.study.showTarget && isA() && m.step !== 'render');
  layer.hidden = !show;
  if (!show) {
    layer.innerHTML = '';
    return;
  }

  const W = layer.clientWidth;
  const H = layer.clientHeight;
  if (!W || !H) return;

  const px = (pt) => [(pt[0] / 100) * W, (pt[1] / 100) * H];
  const P = tgt.path.map(px);

  // Compute exact ground-truth ghost position at current playhead t
  const span = Math.max(0.05, tgt.end - tgt.start);
  const rawU = clamp((m.t - tgt.start) / span, 0, 1);
  const easeFn = bezEase(tgt.bez || [0.42, 0, 0.58, 1]);
  const u = easeFn(rawU);
  const ghostPct = bezPoint(tgt.path, u);
  const gx = (ghostPct[0] / 100) * W;
  const gy = (ghostPct[1] / 100) * H;
  const inRange = m.t >= tgt.start && m.t <= tgt.end;
  const rPx = Math.max(12, ((tgt.box_w || 13) / 100) * W * 0.45);

  const svg = `
    <svg class="ov-svg" viewBox="0 0 ${W} ${H}">
      <defs>
        <marker id="tgtArr" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M1 1l8 4-8 4z" fill="#22C55E"/>
        </marker>
      </defs>
      <path d="M${P[0][0]} ${P[0][1]} C${P[1][0]} ${P[1][1]} ${P[2][0]} ${P[2][1]} ${P[3][0]} ${P[3][1]}"
            fill="none" stroke="#22C55E" stroke-width="2.6" stroke-dasharray="7 5" opacity="0.92" marker-end="url(#tgtArr)"/>
      <circle cx="${P[0][0]}" cy="${P[0][1]}" r="5" fill="#22C55E" stroke="#062814" stroke-width="1.5"/>
      <circle cx="${P[3][0]}" cy="${P[3][1]}" r="5" fill="#22C55E" stroke="#062814" stroke-width="1.5"/>
      <circle cx="${gx}" cy="${gy}" r="${rPx}" fill="rgba(34,197,94,${inRange ? '0.20' : '0.09'})"
              stroke="#22C55E" stroke-width="2" stroke-dasharray="4 3" opacity="${inRange ? '0.95' : '0.45'}"/>
      <circle cx="${gx}" cy="${gy}" r="3.5" fill="#22C55E"/>
    </svg>
    <span class="tgt-tag" style="left:${clamp(tgt.path[0][0], 6, 90)}%;top:${clamp(tgt.path[0][1] + 5, 6, 92)}%">Target start · ${tgt.start.toFixed(1)}s</span>
    <span class="tgt-tag" style="left:${clamp(tgt.path[3][0], 6, 88)}%;top:${clamp(tgt.path[3][1] - 7, 4, 90)}%">Target end · ${tgt.end.toFixed(1)}s</span>
    <span class="tgt-ghost-lbl" style="left:${clamp(ghostPct[0], 8, 90)}%;top:${clamp(ghostPct[1] - 8, 4, 92)}%">Target @ ${m.t.toFixed(1)}s</span>`;

  layer.innerHTML = svg;
}

/** Mode B (BT1a/BT1b): green dashed target box on the task keyframe + target time, in both conditions. */
function renderKfStudyTarget() {
  const layer = $('#bStudyTarget');
  if (!layer) return;
  const tgt = store.study.active ? store.study.preset?.kf_target : null;
  const f = tgt && !isA() ? curFrame() : null;
  const show = Boolean(tgt && f && store.study.showTarget && store.ui.keyframes.step === 'edit' && f.id === tgt.frame_id);
  layer.hidden = !show;
  if (!show) {
    layer.innerHTML = '';
    return;
  }
  const x = tgt.cx - tgt.w / 2;
  const y = tgt.cy - tgt.h / 2;
  const timeOk = Math.abs(f.t - tgt.t) <= 0.005;
  layer.innerHTML = `
    <div class="kf-tgt-box" style="left:${x}%;top:${y}%;width:${tgt.w}%;height:${tgt.h}%"></div>
    <span class="tgt-tag" style="left:${clamp(tgt.cx, 8, 90)}%;top:${clamp(y - 3.5, 3, 92)}%">Target position</span>
    <span class="tgt-ghost-lbl kf-tgt-time${timeOk ? ' is-ok' : ''}">Target time ${tgt.t.toFixed(1)} s · now ${f.t.toFixed(2)} s</span>`;
}

export function openTaskBriefModal() {
  const p = store.study.preset;
  const t = store.study.trial;
  if (!p || !t) return;
  const kf = p.mode === 'keyframes';
  const condTxt =
    t.condition === 'baseline'
      ? kf
        ? 'Baseline (Prompt-only): change the storyboard only by typing requests into the Keyframe Agent bar below (e.g. "move the boy in keyframe 4 to the right").'
        : 'Baseline (Prompt-only): edit motion exclusively using the AI Motion Agent prompt bar below.'
      : kf
        ? 'Ours (Direct Visual): select and move subjects on the keyframe, drag time anchors on the timeline or type them in the inspector, and/or use the Keyframe Agent.'
        : 'Ours (Direct Visual): edit motion using canvas manipulation, Bezier handles, presets, timeline, and/or the AI Agent.';
  const body = `
    <div class="study-brief-card">
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:8px">
        <span class="sb-pill ${t.condition}">${t.condition === 'baseline' ? 'Baseline · Prompt-Only' : 'Ours · Direct Visual'}</span>
        <span class="badge ok">${esc(p.code)}</span>
        <span class="hint mono">Budget: ${t.full_renders || 0}/${t.render_budget} full renders</span>
      </div>
      <p style="margin:0 0 10px;font-weight:600;color:var(--ink)">${esc(p.brief)}</p>
      <ol class="brief-steps">${p.instructions.map((s) => `<li>${esc(s)}</li>`).join('')}</ol>
      <p class="hint" style="margin:10px 0 0">${esc(condTxt)}</p>
    </div>`;
  showModal(`Task Brief · ${p.title}`, body, `<button type="button" class="btn btn-primary sm" id="briefOkBtn">Got it, continue</button>`);
  $('#briefOkBtn')?.addEventListener('click', closeModal);
}

async function abortOrExitStudy() {
  if (!store.study.active) return;
  const t = store.study.trial;
  pause();
  try {
    await scheduleSave(true);
    await api.studyFinishTrial(t.id, {
      elapsed_s: Math.round(studyElapsedSeconds() * 100) / 100,
      status: 'aborted',
    });
  } catch (_) {}
  exitStudyMode();
  toast('Exited HCI Study Mode');
}

export function exitStudyMode() {
  store.study.active = false;
  store.study.trial = null;
  store.study.preset = null;
  store.study.startedPerfMs = 0;
  applyStudyConditionUI();
  notify('all');
}

/* ---------- Post-Trial Evaluation Survey Modal (Slide 21: NASA-TLX, CSI, Control/Ownership, SUS, Debrief) ---------- */
export async function openFinishSurveyModal() {
  if (!store.study.active || !store.study.trial) return;
  pause();
  await scheduleSave(true);

  const trial = store.study.trial;
  const preset = store.study.preset;
  const elapsed = Math.round(studyElapsedSeconds() * 100) / 100;

  let fidelity = null;
  if (preset?.target || preset?.kf_target) {
    toast('Scoring the final result…');
    try {
      const fRes = await api.studyCheckFidelity(trial.id);
      fidelity = fRes.fidelity;
    } catch (_) {}
  }

  const fidHTML = fidelity && preset?.kf_target
    ? `<div class="fid-summary">
         <div><span class="hint">Position err</span><b class="mono">${fidelity.pos_err_pct != null ? fidelity.pos_err_pct.toFixed(1) + '%' : fidelity.eval_error ? 'n/a' : 'not found'}</b></div>
         <div><span class="hint">Timing err</span><b class="mono">${fidelity.timing_err_s.toFixed(2)}s</b></div>
         <div><span class="hint">Image edits</span><b class="mono">${Math.max(0, (fidelity.frame_version || 1) - 1)}</b></div>
         <div><span class="hint">BT1 Success</span><span class="badge ${fidelity.success ? 'ok' : 'warn'}">${fidelity.success ? 'Passed' : 'Needs refinement'}</span></div>
       </div>`
    : fidelity
    ? `<div class="fid-summary">
         <div><span class="hint">Path RMSE</span><b class="mono">${fidelity.path_rmse_pct.toFixed(1)}%</b></div>
         <div><span class="hint">Timing err</span><b class="mono">${fidelity.timing_err_s.toFixed(2)}s</b></div>
         <div><span class="hint">Preset match</span><b class="mono">${fidelity.preset_match ? 'Yes' : 'No'}</b></div>
         <div><span class="hint">T1 Success</span><span class="badge ${fidelity.success ? 'ok' : 'warn'}">${fidelity.success ? 'Passed' : 'Needs refinement'}</span></div>
       </div>`
    : '';

  const tlxFields = [
    ['tlx_mental', 'Mental Demand', 'How mentally demanding was the task?', 45],
    ['tlx_physical', 'Physical Demand', 'How physically demanding was the task?', 20],
    ['tlx_temporal', 'Temporal Demand', 'How hurried or rushed was the pace?', 35],
    ['tlx_performance', 'Performance (0=Perfect · 100=Failure)', 'How unsuccessful were you in accomplishing the goal?', 25],
    ['tlx_effort', 'Effort', 'How hard did you have to work?', 40],
    ['tlx_frustration', 'Frustration', 'How insecure, discouraged, or stressed did you feel?', 25],
  ];

  const csiFields = [
    ['csi_enjoyment', 'Enjoyment', 'I enjoyed using this tool for this task.'],
    ['csi_exploration', 'Exploration', 'It was easy to explore different motion ideas.'],
    ['csi_expressiveness', 'Expressiveness', 'I could express the exact motion I intended.'],
    ['csi_worth_effort', 'Results Worth Effort', 'The output video was worth the effort spent.'],
    ['perceived_control', 'Perceived Control', 'I felt in direct control over the motion and timing.'],
    ['perceived_ownership', 'Creative Ownership', 'The final clip feels like my own creative work.'],
  ];

  const body = `
    <div class="study-brief-card" style="margin-bottom:4px">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
        <div>
          <b>${esc(trial.participant_id)} · ${esc(preset.code)} (${trial.condition === 'baseline' ? 'Baseline' : 'Ours'})</b>
          <div class="hint mono">Elapsed: ${fmtMMSS(elapsed)} · Renders: ${trial.full_renders || 0}/${trial.render_budget} · Direct edits: ${trial.direct_edits || 0} · Prompts: ${trial.agent_prompts || 0}</div>
        </div>
        <span class="sb-pill ${trial.condition}">${trial.condition}</span>
      </div>
      ${fidHTML}
    </div>

    <form id="studySurveyForm" class="survey-form">
      <div class="survey-sec">
        <div class="survey-head">
          <h4>1. Workload — NASA-TLX (0 = Very Low · 100 = Very High)</h4>
          <span class="badge ok mono" id="liveTlx">Mean: 31.7</span>
        </div>
        <div class="tlx-grid">
          ${tlxFields
            .map(
              ([id, lbl, hint, defVal]) => `
              <label class="survey-item">
                <div class="f-top"><span>${lbl}</span><output class="mono val" id="o_${id}">${defVal}</output></div>
                <input type="range" name="${id}" min="0" max="100" step="5" value="${defVal}">
                <span class="hint">${hint}</span>
              </label>`
            )
            .join('')}
        </div>
      </div>

      <div class="survey-sec">
        <div class="survey-head">
          <h4>2. Creative Agency — CSI &amp; Control / Ownership (1 = Strongly Disagree · 7 = Strongly Agree)</h4>
          <span class="badge ok mono" id="liveCsi">CSI: 5.0 / 7</span>
        </div>
        <div class="tlx-grid">
          ${csiFields
            .map(
              ([id, lbl, hint]) => `
              <label class="survey-item">
                <div class="f-top"><span>${lbl}</span><output class="mono val" id="o_${id}">5</output></div>
                <input type="range" name="${id}" min="1" max="7" step="1" value="5">
                <span class="hint">${hint}</span>
              </label>`
            )
            .join('')}
        </div>
      </div>

      <details class="more" open>
        <summary>3. Usability — System Usability Scale (SUS · 10 items) <span class="badge ok mono" id="liveSus" style="margin-left:auto">SUS: 75.0</span></summary>
        <div class="more-body">
          <div class="sus-list">
            ${SUS_QUESTIONS.map((q, i) => {
              const defV = i % 2 === 0 ? 4 : 2;
              return `
                <div class="sus-row">
                  <span class="sus-q"><b>${i + 1}.</b> ${esc(q)}</span>
                  <div class="sus-radios" role="radiogroup">
                    ${[1, 2, 3, 4, 5]
                      .map(
                        (v) => `<label class="sus-opt"><input type="radio" name="sus_${i}" value="${v}" ${v === defV ? 'checked' : ''}><span>${v}</span></label>`
                      )
                      .join('')}
                  </div>
                </div>`;
            }).join('')}
          </div>
        </div>
      </details>

      <div class="field">
        <label for="debriefNotes">4. Qualitative Debrief — Where did your intended motion drift or recover?</label>
        <textarea id="debriefNotes" rows="3" placeholder="Optional think-aloud summary, moments of intent drift, or recovery notes…"></textarea>
      </div>
    </form>`;

  const foot = `
    <button type="button" class="btn btn-ghost sm" id="surveyBackBtn">Resume trial</button>
    <button type="button" class="btn btn-primary sm" id="surveySubmitBtn">${ic('check', 15)} Submit Trial &amp; Save Data</button>`;

  showModal('Finish Trial & Post-Trial Questionnaire', body, foot, { wide: true });

  const form = $('#studySurveyForm');
  const recompute = () => {
    const fd = new FormData(form);
    const tlxVals = tlxFields.map(([id]) => Number(fd.get(id)));
    const tlxMean = tlxVals.reduce((a, b) => a + b, 0) / tlxVals.length;
    $('#liveTlx').textContent = `Mean: ${tlxMean.toFixed(1)}`;
    tlxFields.forEach(([id]) => {
      const o = $(`#o_${id}`);
      if (o) o.textContent = fd.get(id);
    });

    const csiIds = ['csi_enjoyment', 'csi_exploration', 'csi_expressiveness', 'csi_worth_effort'];
    const csiMean = csiIds.map((id) => Number(fd.get(id))).reduce((a, b) => a + b, 0) / csiIds.length;
    $('#liveCsi').textContent = `CSI: ${csiMean.toFixed(1)} / 7`;
    csiFields.forEach(([id]) => {
      const o = $(`#o_${id}`);
      if (o) o.textContent = fd.get(id);
    });

    let susTotal = 0;
    for (let i = 0; i < 10; i++) {
      const v = Number(fd.get(`sus_${i}`) || 3);
      susTotal += i % 2 === 0 ? v - 1 : 5 - v;
    }
    $('#liveSus').textContent = `SUS: ${(susTotal * 2.5).toFixed(1)}`;
  };
  form.addEventListener('input', recompute);
  form.addEventListener('change', recompute);
  recompute();

  $('#surveyBackBtn').addEventListener('click', closeModal);
  $('#surveySubmitBtn').addEventListener('click', async () => {
    const btn = $('#surveySubmitBtn');
    btn.disabled = true;
    btn.textContent = 'Saving trial…';
    try {
      const fd = new FormData(form);
      const sus_items = Array.from({ length: 10 }, (_, i) => Number(fd.get(`sus_${i}`) || 3));
      const survey = {
        tlx_mental: Number(fd.get('tlx_mental')),
        tlx_physical: Number(fd.get('tlx_physical')),
        tlx_temporal: Number(fd.get('tlx_temporal')),
        tlx_performance: Number(fd.get('tlx_performance')),
        tlx_effort: Number(fd.get('tlx_effort')),
        tlx_frustration: Number(fd.get('tlx_frustration')),
        csi_enjoyment: Number(fd.get('csi_enjoyment')),
        csi_exploration: Number(fd.get('csi_exploration')),
        csi_expressiveness: Number(fd.get('csi_expressiveness')),
        csi_worth_effort: Number(fd.get('csi_worth_effort')),
        perceived_control: Number(fd.get('perceived_control')),
        perceived_ownership: Number(fd.get('perceived_ownership')),
        sus_items,
        debrief_notes: $('#debriefNotes').value.trim(),
      };
      const done = await api.studyFinishTrial(trial.id, {
        elapsed_s: elapsed,
        survey,
        status: 'completed',
      });
      exitStudyMode();
      closeModal();
      const fidNote = done.fidelity ? ` · ${fidSummary(done.fidelity)}` : '';
      toast(`Saved trial ${done.participant_id} (${preset.code}/${done.condition})${fidNote}`);
      openStudyModal('sessions');
    } catch (err) {
      toast('Failed to save trial: ' + err.message);
      btn.disabled = false;
      btn.innerHTML = `${ic('check', 15)} Submit Trial &amp; Save Data`;
    }
  });
}

/* ---------- Main HCI Study Hub Modal (Start Trial + Sessions & CSV Export) ---------- */
export async function openStudyModal(initialTab = 'setup') {
  const [tasks, trials] = await Promise.all([ensureTasks(), api.studyListTrials()]);
  const nextPartNum = trials.length ? Math.max(...trials.map((t) => parseInt(t.participant_id.replace(/\D/g, ''), 10) || 0)) + 1 : 1;
  const defPart = `P${String(Math.max(1, nextPartNum)).padStart(2, '0')}`;

  const renderSetup = () => {
    const activeNotice = store.study.active
      ? `<div class="baseline-note" style="margin-bottom:8px"><b>Active trial in progress:</b> ${esc(store.study.trial.participant_id)} · ${esc(store.study.preset.code)} (${store.study.trial.condition}). Finish or exit it before starting another.</div>`
      : '';
    return `
      ${activeNotice}
      <form id="startStudyForm" style="display:flex;flex-direction:column;gap:12px">
        <div class="two">
          <label class="field"><span>Participant ID</span>
            <input id="stPart" class="sel mono" style="height:36px" value="${esc(defPart)}" required>
          </label>
          <label class="field"><span>Counterbalance Order</span>
            <select id="stOrder" class="sel" style="height:36px">
              <option value="AB">AB · Baseline → Ours</option>
              <option value="BA">BA · Ours → Baseline</option>
              <option value="pilot">Pilot · Mode B Exploratory</option>
            </select>
          </label>
        </div>
        <div class="two">
          <label class="field"><span>Experimental Condition</span>
            <select id="stCond" class="sel" style="height:36px">
              <option value="studio">Ours · Direct Visual Motion Editing</option>
              <option value="baseline">Baseline · Prompt-Only (same Agent → V2V)</option>
            </select>
          </label>
          <label class="field"><span>Max Render Budget (full V2V/I2V)</span>
            <input id="stBudget" type="number" min="1" max="15" value="3" class="sel mono" style="height:36px">
          </label>
        </div>
        <label class="field"><span>Matched Study Task Preset (Slide 20)</span>
          <select id="stTask" class="sel" style="height:36px">
            ${tasks.map((t) => `<option value="${t.id}">${esc(t.code)} · ${esc(t.title)}</option>`).join('')}
          </select>
        </label>
        <div class="study-brief-card" id="stBriefPreview"></div>
        <div style="display:flex;justify-content:flex-end;gap:8px">
          <button type="submit" class="btn btn-primary sm" id="stStartBtn" ${store.study.active ? 'disabled' : ''}>${ic('flask', 15)} Start Study Trial</button>
        </div>
      </form>`;
  };

  const renderSessions = () => {
    const rows = trials.length
      ? trials
          .map((t) => {
            const sv = t.survey;
            const tlx = sv
              ? ((sv.tlx_mental + sv.tlx_physical + sv.tlx_temporal + sv.tlx_performance + sv.tlx_effort + sv.tlx_frustration) / 6).toFixed(1)
              : '—';
            const csi = sv
              ? ((sv.csi_enjoyment + sv.csi_exploration + sv.csi_expressiveness + sv.csi_worth_effort) / 4).toFixed(1)
              : '—';
            let sus = '—';
            if (sv && Array.isArray(sv.sus_items) && sv.sus_items.length >= 10) {
              const s = sv.sus_items.slice(0, 10).reduce((acc, v, i) => acc + (i % 2 === 0 ? v - 1 : 5 - v), 0) * 2.5;
              sus = s.toFixed(1);
            }
            const fid = t.fidelity ? fidSummary(t.fidelity) : '—';
            return `<tr>
              <td class="mono"><b>${esc(t.participant_id)}</b> <span class="hint">(${esc(t.counterbalance_order)})</span></td>
              <td><span class="sb-pill ${t.condition}">${t.condition}</span></td>
              <td class="mono">${esc(t.task_id.split('_')[0].toUpperCase())}</td>
              <td class="mono">${fmtMMSS(t.elapsed_s)}</td>
              <td class="mono">${t.full_renders}/${t.render_budget}</td>
              <td class="mono">${t.direct_edits} / ${t.agent_prompts}</td>
              <td class="mono">${fid}</td>
              <td class="mono">${tlx}</td>
              <td class="mono">${csi}</td>
              <td class="mono">${sus}</td>
              <td><button type="button" class="icon-btn xs danger" data-del-trial="${t.id}" title="Delete trial">${ic('trash', 14)}</button></td>
            </tr>`;
          })
          .join('')
      : `<tr><td colspan="11" style="text-align:center;padding:18px;color:var(--ink-3)">No study trials recorded yet. Start a trial from the Setup tab.</td></tr>`;

    return `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
        <span class="hint">${trials.length} trial(s) saved in <code>data/study/trials.json</code></span>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          <a class="btn btn-primary xs" href="/api/study/export.csv" download="ivs_study_trials.csv">${ic('download', 13)} Trials CSV</a>
          <a class="btn btn-ghost xs" href="/api/study/events.csv" download="ivs_study_events.csv">${ic('download', 13)} Events CSV</a>
          <a class="btn btn-ghost xs" href="/api/study/export.json" download="ivs_study_trials.json">${ic('download', 13)} JSON</a>
        </div>
      </div>
      <div class="trial-table-wrap">
        <table class="trial-table">
          <thead>
            <tr>
              <th>Part.</th><th>Cond.</th><th>Task</th><th>Time</th><th>Renders</th>
              <th title="Direct edits / AI prompts">Edits/AI</th><th>RMSE/Time</th>
              <th>TLX</th><th>CSI</th><th>SUS</th><th></th>
            </tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      </div>`;
  };

  const body = `
    <div class="study-tabs" role="tablist">
      <button type="button" class="tab ${initialTab === 'setup' ? 'is-on' : ''}" data-stab="setup">Start Trial</button>
      <button type="button" class="tab ${initialTab === 'sessions' ? 'is-on' : ''}" data-stab="sessions">Sessions &amp; Export <span class="tab-n mono">${trials.length}</span></button>
    </div>
    <div id="studyTabSetup" ${initialTab === 'setup' ? '' : 'hidden'}>${renderSetup()}</div>
    <div id="studyTabSessions" ${initialTab === 'sessions' ? '' : 'hidden'}>${renderSessions()}</div>`;

  showModal('HCI Study Mode · AI618 Protocol', body, '', { wide: true });

  $$('.study-tabs .tab').forEach((btn) => {
    btn.addEventListener('click', () => {
      const tab = btn.dataset.stab;
      $$('.study-tabs .tab').forEach((b) => b.classList.toggle('is-on', b.dataset.stab === tab));
      $('#studyTabSetup').hidden = tab !== 'setup';
      $('#studyTabSessions').hidden = tab !== 'sessions';
    });
  });

  const syncTaskPreview = () => {
    const sel = $('#stTask')?.value;
    const p = tasks.find((x) => x.id === sel) || tasks[0];
    const condSel = $('#stCond');
    if (p && condSel) {
      const baseOpt = condSel.querySelector('option[value="baseline"]');
      if (baseOpt) baseOpt.disabled = !p.supports_baseline;
      if (!p.supports_baseline && condSel.value === 'baseline') condSel.value = 'studio';
    }
    const prev = $('#stBriefPreview');
    if (p && prev) {
      prev.innerHTML = `
        <div style="font-weight:700;font-size:13px;margin-bottom:4px">${esc(p.title)}</div>
        <p class="hint" style="margin:0 0 6px;color:var(--ink-2)">${esc(p.brief)}</p>
        <ul class="brief-steps">${p.instructions.map((s) => `<li>${esc(s)}</li>`).join('')}</ul>`;
    }
  };
  $('#stTask')?.addEventListener('change', syncTaskPreview);
  syncTaskPreview();

  $('#startStudyForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = $('#stStartBtn');
    btn.disabled = true;
    btn.textContent = 'Starting trial…';
    try {
      await scheduleSave(true);
      const res = await api.studyStartTrial({
        participant_id: $('#stPart').value.trim() || 'P01',
        counterbalance_order: $('#stOrder').value,
        condition: $('#stCond').value,
        task_id: $('#stTask').value,
        render_budget: Number($('#stBudget').value) || 3,
      });
      store.study.active = true;
      store.study.trial = res.trial;
      store.study.preset = res.preset;
      store.study.showTarget = Boolean(res.preset.target || res.preset.kf_target);
      store.study.startedPerfMs = performance.now();

      loadProjectIntoStore(res.project, res.preset.mode);
      if (res.preset.target?.layer_id) {
        const match = store.project.motion.layers.find((l) => l.id === res.preset.target.layer_id);
        if (match) store.ui.motion.sel = match.id;
      }
      store.ui.motion.t = res.preset.target ? res.preset.target.start : 0.0;
      store.ui.motion.split = false;
      if (res.preset.kf_target) {
        const i = store.project.keyframes.frames.findIndex((f) => f.id === res.preset.kf_target.frame_id);
        store.ui.keyframes.sel = Math.max(0, i);
        store.ui.keyframes.t = store.project.keyframes.frames[Math.max(0, i)].t;
        store.ui.keyframes.step = 'edit';
      }

      closeModal();
      applyStudyConditionUI();
      notify('all');
      renderStudyTargetOverlay();
      toast(`Started ${res.trial.participant_id} · ${res.preset.code} (${res.trial.condition})`);
    } catch (err) {
      toast('Could not start study trial: ' + err.message);
      btn.disabled = false;
      btn.innerHTML = `${ic('flask', 15)} Start Study Trial`;
    }
  });

  $$('[data-del-trial]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      await api.studyDeleteTrial(btn.dataset.delTrial);
      toast('Deleted study trial');
      openStudyModal('sessions');
    });
  });
}
