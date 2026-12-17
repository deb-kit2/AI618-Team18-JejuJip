/** Shared Approval Gate: exports edited Mode A clip or Mode B storyboard, triggers real async V2V/I2V render job, polls progress, and handles MP4/GIF download. */

import { api } from './api.js';
import { $, $$, boardB, clamp, contentHash, emitStudyEvent, isA, M, notify, sceneA, scheduleSave, store, toast } from './state.js';
import { captureMotionFrames } from './modeA/engine.js';
import { rebuildCrossfadeDraft, stopTransition } from './modeB/inspector.js';
import { pause, play, seek } from './playback.js';

export function drawRenderNoiseTick(frameNo) {
  const m = M();
  if (m.step !== 'render' || m.render.state !== 'running') return;
  const p = clamp(m.render.p || 0, 0, 1);
  $('#hudPhase').textContent = m.render.phase || 'Rendering';
  $('#hudPct').textContent = Math.round(p * 100) + '%';
  $('#hudBar').style.width = p * 100 + '%';
  $('#hudSub').textContent = m.render.sub || '';

  const k = clamp((p - 0.1) / 0.85, 0, 1);
  const cv = $('#noise');
  cv.style.opacity = (1 - k * k).toFixed(3);
  $('#vRender').style.filter = `blur(${((1 - k) * 20).toFixed(1)}px) saturate(${(0.45 + 0.55 * k).toFixed(2)})`;
  if (frameNo % 3 === 0) {
    const ctx = cv.getContext('2d');
    const w = cv.width;
    const h = cv.height;
    const id = ctx.createImageData(w, h);
    for (let i = 0; i < id.data.length; i += 4) {
      id.data[i] = Math.random() * 255;
      id.data[i + 1] = Math.random() * 255;
      id.data[i + 2] = Math.random() * 255;
      id.data[i + 3] = 255;
    }
    ctx.putImageData(id, 0, 0);
  }
}

export function updateRenderPane() {
  if (!store.project) return;
  const m = M();
  const r = m.render;
  const run = r.state === 'running';
  const a = isA();
  const sc = sceneA();
  const bd = boardB();

  $('#hud').hidden = !run;
  $('#noise').hidden = !run;
  const v = $('#vRender');
  if (!run) v.style.filter = '';

  const mp4 = a ? sc.last_render_url : bd.last_render_url;
  const gif = a ? sc.last_render_gif_url : bd.last_render_gif_url;
  const ts = a ? sc.last_rendered_at : bd.last_rendered_at;

  const expRow = $('#renderExportRow');
  expRow.hidden = run || !mp4;
  if (mp4) {
    $('#dlMp4').href = mp4;
    $('#dlMp4').download = `${store.project.id}_${a ? 'v2v' : 'i2v'}.mp4`;
  }
  $('#dlGif').hidden = !gif;
  if (gif) {
    $('#dlGif').href = gif;
    $('#dlGif').download = `${store.project.id}_${a ? 'v2v' : 'i2v'}.gif`;
  }

  const latestRec = (store.project.renders || []).find((x) => x.mode === (a ? 'motion' : 'keyframes'));
  const latTxt = latestRec?.latency_ms ? ` · ${(latestRec.latency_ms / 1000).toFixed(1)}s` : '';
  const qualTxt = latestRec?.settings?.quality ? ` · ${latestRec.settings.quality}` : '';
  const when = ts ? `rendered ${ago(ts * 1000)}${qualTxt}${latTxt}` : mp4 ? 'ready' : 'not rendered yet';
  $('#renderCap').innerHTML = run
    ? a
      ? 'V2V render in progress'
      : 'I2V render in progress'
    : `${a ? 'V2V render' : 'I2V render'} <span class="cap-sub">${when}</span><span class="badge" data-stale></span>`;
}

function ago(tsMs) {
  const s = Math.max(0, Math.round((Date.now() - tsMs) / 1000));
  return s < 45 ? 'just now' : s < 3600 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`;
}

export async function exportEditableMotionClip() {
  if (!store.project) return;
  const btn = $('#exportClipBtn');
  btn.disabled = true;
  toast('Capturing edited motion graphic frames…');
  try {
    await scheduleSave(true);
    const cap = await captureMotionFrames();
    const res = await api.exportMotionFrames(store.project.id, { ...cap, export_gif: true });
    store.project.motion.last_motion_video_url = res.mp4_url;
    toast(`Motion clip exported (${res.frames} frames) — downloading MP4`);
    const a = document.createElement('a');
    a.href = res.mp4_url;
    a.download = `${store.project.id}_motion.mp4`;
    a.click();
  } catch (err) {
    toast('Motion clip export failed: ' + err.message);
  } finally {
    btn.disabled = false;
  }
}

export async function startApprovedRender() {
  if (!store.project) return;
  const mode = store.mode;
  const m = store.ui[mode];
  if (m.render.state === 'running') return;

  if (store.study.active && store.study.trial) {
    const used = store.study.trial.full_renders || 0;
    const budget = store.study.trial.render_budget || 3;
    if (used >= budget) {
      toast(`Render budget reached (${used}/${budget}) — click Finish & Survey to submit your clip.`);
      return;
    }
  }

  pause();
  stopTransition();
  emitStudyEvent('render_start', { mode, edits_since_render: m.edits });

  const snapHash = contentHash(mode);
  m.step = 'render';
  m.rv = 'result';
  m.render = { state: 'running', p: 0.02, phase: 'Preparing input…', sub: 'Saving project state', jobId: null };
  notify('view');

  try {
    await scheduleSave(true);
    let motionVideoUrl = null;

    if (mode === 'motion') {
      m.render.phase = 'Capturing edited motion graphic';
      const cap = await captureMotionFrames((frac) => {
        m.render.p = 0.02 + frac * 0.2;
        m.render.sub = `Frame ${Math.round(frac * 100)}% · ${sceneA().width}×${sceneA().height}`;
      });
      m.render.phase = 'Encoding motion preview MP4';
      m.render.p = 0.24;
      const exp = await api.exportMotionFrames(store.project.id, { ...cap, export_gif: false });
      motionVideoUrl = exp.mp4_url;
      store.project.motion.last_motion_video_url = motionVideoUrl;
    } else if (!boardB().crossfade_url) {
      m.render.phase = 'Building crossfade reference';
      m.render.p = 0.1;
      await rebuildCrossfadeDraft({ quiet: true });
    }

    const job = await api.startRender(store.project.id, {
      mode,
      input_hash: snapHash,
      motion_video_url: motionVideoUrl,
      structure: mode === 'motion' ? sceneA().structure : undefined,
      prompt: mode === 'motion' ? sceneA().prompt : undefined,
      seed: mode === 'motion' ? sceneA().seed : boardB().seed,
      quality: mode === 'motion' ? sceneA().quality || 'fast' : boardB().quality || 'fast',
      export_gif: true,
    });
    m.render.jobId = job.id;
    toast(mode === 'motion' ? 'V2V render job started' : 'I2V render job started');

    // Poll until done or failed
    while (true) {
      await new Promise((r) => setTimeout(r, 250));
      const st = await api.getJob(job.id);
      const baseP = mode === 'motion' ? 0.25 : 0.05;
      m.render.p = baseP + st.progress * (1 - baseP);
      m.render.phase = st.phase;
      m.render.sub = st.sub;
      notify('meta');

      if (st.status === 'done') {
        const fresh = await api.getProject(store.project.id);
        store.project.motion.last_render_url = fresh.motion.last_render_url;
        store.project.motion.last_render_gif_url = fresh.motion.last_render_gif_url;
        store.project.motion.last_rendered_at = fresh.motion.last_rendered_at;
        store.project.motion.last_rendered_hash = fresh.motion.last_rendered_hash;
        store.project.keyframes.last_render_url = fresh.keyframes.last_render_url;
        store.project.keyframes.last_render_gif_url = fresh.keyframes.last_render_gif_url;
        store.project.keyframes.last_rendered_at = fresh.keyframes.last_rendered_at;
        store.project.keyframes.last_rendered_hash = fresh.keyframes.last_rendered_hash;
        store.project.renders = fresh.renders;

        store.renderedHash[mode] = snapHash;
        m.edits = contentHash(mode) === snapHash ? 0 : Math.max(1, m.edits);
        m.render = { state: 'done', p: 1, phase: 'Done', sub: '', jobId: job.id };

        const lat = st.result?.latency_ms ? `${(st.result.latency_ms / 1000).toFixed(1)} s` : '';
        emitStudyEvent('render_complete', {
          mode,
          provider: st.provider,
          latency_ms: st.result?.latency_ms || 0,
        });
        toast(`${mode === 'motion' ? 'V2V' : 'I2V'} render complete ${lat ? `(${lat})` : ''}`);
        notify('all');
        if (store.mode === mode && m.step === 'render') {
          // A render may suggest where to start playback (e.g. the scripted demo); default is the beginning
          const from = Number(st.result?.render?.settings?.play_from) || 0;
          setTimeout(() => {
            seek(from);
            play();
          }, 120);
        }
        break;
      } else if (st.status === 'failed' || st.status === 'cancelled') {
        throw new Error(st.error || `Render ${st.status}`);
      }
    }
  } catch (err) {
    m.render = { state: 'idle', p: 0, phase: '', sub: '', jobId: null };
    emitStudyEvent('render_failed', { mode, error: err.message });
    notify('all');
    toast('Render failed: ' + err.message);
  }
}
