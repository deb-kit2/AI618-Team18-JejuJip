/** REST client for Interactive Video Studio FastAPI backend. */

async function req(url, options = {}) {
  const res = await fetch(url, {
    headers: options.body instanceof FormData ? undefined : { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      if (data.detail) msg = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
    } catch (_) {}
    throw new Error(msg);
  }
  return res.json();
}

export const api = {
  listProjects: () => req('/api/projects'),
  getProject: (id) => req(`/api/projects/${id}`),
  createProject: (payload) => req('/api/projects', { method: 'POST', body: JSON.stringify(payload) }),
  saveProject: (id, doc) => req(`/api/projects/${id}`, { method: 'PUT', body: JSON.stringify(doc) }),
  duplicateProject: (id) => req(`/api/projects/${id}/duplicate`, { method: 'POST' }),
  deleteProject: (id) => req(`/api/projects/${id}`, { method: 'DELETE' }),

  uploadAsset: (pid, file) => {
    const fd = new FormData();
    fd.append('file', file);
    return req(`/api/projects/${pid}/assets`, { method: 'POST', body: fd });
  },
  deleteAsset: (pid, aid) => req(`/api/projects/${pid}/assets/${aid}`, { method: 'DELETE' }),

  runMotionAgent: (pid, payload) =>
    req(`/api/projects/${pid}/motion/agent`, { method: 'POST', body: JSON.stringify(payload) }),
  exportMotionFrames: (pid, payload) =>
    req(`/api/projects/${pid}/motion/export-frames`, { method: 'POST', body: JSON.stringify(payload) }),

  updateKeyframe: (pid, fid, payload) =>
    req(`/api/projects/${pid}/keyframes/${fid}/update`, { method: 'POST', body: JSON.stringify(payload) }),
  rebuildCrossfade: (pid) =>
    req(`/api/projects/${pid}/keyframes/crossfade`, { method: 'POST' }),
  runKeyframeAgent: (pid, payload) =>
    req(`/api/projects/${pid}/keyframes/agent`, { method: 'POST', body: JSON.stringify(payload) }),
  generateStoryboard: (pid, payload) =>
    req(`/api/projects/${pid}/keyframes/generate`, { method: 'POST', body: JSON.stringify(payload) }),
  uploadKeyframe: (pid, file, t, name, prompt) => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('t', String(t));
    fd.append('name', name);
    fd.append('prompt', prompt);
    return req(`/api/projects/${pid}/keyframes/upload`, { method: 'POST', body: fd });
  },

  startRender: (pid, payload) =>
    req(`/api/projects/${pid}/render`, { method: 'POST', body: JSON.stringify(payload) }),
  getJob: (jobId) => req(`/api/jobs/${jobId}`),
  cancelJob: (jobId) => req(`/api/jobs/${jobId}/cancel`, { method: 'POST' }),

  listProviders: () => req('/api/providers'),
  setProvider: (slot, provider_id) =>
    req('/api/providers', { method: 'PUT', body: JSON.stringify({ slot, provider_id }) }),
  preloadProviders: () => req('/api/providers/preload', { method: 'POST' }),

  studyTasks: () => req('/api/study/tasks'),
  studyListTrials: () => req('/api/study/trials'),
  studyStartTrial: (payload) => req('/api/study/trials', { method: 'POST', body: JSON.stringify(payload) }),
  studyLogEvent: (trialId, payload) =>
    req(`/api/study/trials/${trialId}/events`, { method: 'POST', body: JSON.stringify(payload) }),
  studyCheckFidelity: (trialId) => req(`/api/study/trials/${trialId}/fidelity`),
  studyFinishTrial: (trialId, payload) =>
    req(`/api/study/trials/${trialId}/finish`, { method: 'POST', body: JSON.stringify(payload) }),
  studyDeleteTrial: (trialId) => req(`/api/study/trials/${trialId}`, { method: 'DELETE' }),
};
