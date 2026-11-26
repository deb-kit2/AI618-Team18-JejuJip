/** Mode A Novice Composer helpers: add shapes, text, particles, uploaded image assets, and presets. */

import { beginEdit, clamp, commitEdit, notify, sceneA, store, toast } from '../state.js';
import { renderModeAFrame } from './engine.js';

export const SHAPE_PALETTE = [
  { id: 'circle', name: 'Sun / Orb', shape: 'circle', fill: '#F29B38', fill2: '#D96B1B', preset: 'bounce' },
  { id: 'rounded', name: 'Character Card', shape: 'rounded', fill: '#B8A3E8', fill2: '#7C62BD', preset: 'walk' },
  { id: 'star', name: 'Sparkle Star', shape: 'star', fill: '#F5CB42', fill2: '#C78A16', preset: 'spin' },
  { id: 'ring', name: 'Orbit Ring', shape: 'ring', fill: '#38C6CD', fill2: '#0B8D94', preset: 'orbit' },
  { id: 'arrow', name: 'Pointer Arrow', shape: 'arrow', fill: '#2B69E0', fill2: '#1C48A3', preset: 'float' },
  { id: 'drop', name: 'Liquid Drop', shape: 'drop', fill: '#E8B84A', fill2: '#8A5610', preset: 'none' },
  { id: 'ribbon', name: 'Silk Ribbon', shape: 'ribbon', fill: '#E57D93', fill2: '#A83853', preset: 'float' },
  { id: 'particles', name: 'Particle Burst', kind: 'particles', fill: '#7CC495', preset: 'none' },
];

export function addComposedLayer(spec) {
  const sc = sceneA();
  if (!sc) return;
  const dur = sc.dur;
  const t = clamp(store.ui.motion.t, 0, Math.max(0.2, dur - 1.5));
  const end = Math.min(dur, +(t + Math.min(dur, 3.0)).toFixed(2));
  const id = `lyr_${Date.now().toString(36).slice(-5)}`;

  beginEdit();
  const layer = {
    id,
    name: spec.name || 'New layer',
    kind: spec.kind || 'shape',
    thumb: spec.thumb || null,
    icon: spec.kind === 'text' ? 'text' : spec.kind === 'image' ? 'image' : 'sparkle',
    color: spec.fill || '#38C6CD',
    start: +t.toFixed(2),
    end,
    base: [+t.toFixed(2), +((t + end) / 2).toFixed(2), end],
    box: spec.box || { x: 20, y: 34, w: 22, h: 24 },
    box0: null,
    path: spec.path || [
      [26, 48],
      [44, 22],
      [62, 22],
      [78, 48],
    ],
    props: {
      stretch: 1,
      orbit: spec.preset === 'orbit' ? 35 : 0,
      speed: 1,
      rotation: 0,
      opacity: 1,
      loop: false,
      preset: spec.preset || 'none',
      easing: 'inout',
      bez: [0.42, 0, 0.58, 1],
    },
    style: {
      shape: spec.shape || 'circle',
      fill: spec.fill || '#38C6CD',
      fill2: spec.fill2 || '#075257',
      stroke: null,
      stroke_width: 0,
      radius: 14,
      glow: 10,
      text: spec.text || 'Motion Title',
      font_size: spec.font_size || 36,
      font_weight: 800,
      particle_count: 14,
      particle_kind: 'sparkles',
      image_url: spec.image_url || null,
    },
    visible: true,
    locked: false,
  };
  layer.box0 = { ...layer.box };

  const camIdx = sc.layers.findIndex((l) => l.kind === 'camera');
  if (camIdx >= 0) sc.layers.splice(camIdx, 0, layer);
  else sc.layers.push(layer);

  store.ui.motion.sel = layer.id;
  commitEdit();
  renderModeAFrame(store.ui.motion.t);
  notify('all');
  toast(`Added "${layer.name}" at ${layer.start.toFixed(2)} s`);
}
