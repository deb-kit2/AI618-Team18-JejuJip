/**
 * Hybrid Mode A Motion Engine:
 *  1) Real-time 2D Canvas scene-graph renderer (shapes, text, images, particles, camera)
 *  2) Sandboxed parameterized JS Canvas 2D / Three.js Code Scene iframe
 *  3) Deterministic frame-by-frame capture for MP4 / GIF export and V2V input
 */

import { clamp, sceneA } from '../state.js';

export function bezPoint(p, u) {
  const v = 1 - u;
  return [
    v * v * v * p[0][0] + 3 * v * v * u * p[1][0] + 3 * v * u * u * p[2][0] + u * u * u * p[3][0],
    v * v * v * p[0][1] + 3 * v * v * u * p[1][1] + 3 * v * u * u * p[2][1] + u * u * u * p[3][1],
  ];
}

export function bezEase([x1, y1, x2, y2]) {
  const cx = 3 * x1;
  const bx = 3 * (x2 - x1) - cx;
  const ax = 1 - cx - bx;
  const cy = 3 * y1;
  const by = 3 * (y2 - y1) - cy;
  const ay = 1 - cy - by;
  const sx = (t) => ((ax * t + bx) * t + cx) * t;
  const sy = (t) => ((ay * t + by) * t + cy) * t;
  return (x) => {
    let lo = 0;
    let hi = 1;
    let t = clamp(x, 0, 1);
    for (let i = 0; i < 24; i++) {
      const v = sx(t);
      if (Math.abs(v - x) < 1e-5) break;
      if (v < x) lo = t;
      else hi = t;
      t = (lo + hi) / 2;
    }
    return sy(t);
  };
}

/** Deterministic kinematic evaluation of any MotionLayer at timestamp t. */
export function evalLayer(L, t) {
  const span = Math.max(0.05, (L.end ?? 5) - (L.start ?? 0));
  const spd = L.props?.speed ?? 1;
  let rawU = ((t - (L.start ?? 0)) / span) * spd;
  if (L.props?.loop) rawU = ((rawU % 1) + 1) % 1;
  else rawU = clamp(rawU, 0, 1);

  const easeFn = bezEase(L.props?.bez || [0.42, 0, 0.58, 1]);
  const u = easeFn(rawU);

  let cx = L.box.x + L.box.w / 2;
  let cy = L.box.y + L.box.h / 2;
  if (L.path && L.path.length === 4) {
    const pt = bezPoint(L.path, u);
    cx = pt[0];
    cy = pt[1];
  }

  let w = L.box.w;
  let h = L.box.h;
  let rotation = L.props?.rotation ?? 0;
  let opacity = L.props?.opacity ?? 1;

  // Orbit offset (when orbit slider > 0)
  const orb = L.props?.orbit ?? 0;
  if (orb > 0) {
    const ang = u * Math.PI * 2 + (orb * Math.PI) / 180;
    const rx = Math.min(18, w * 0.25) * (orb / 90);
    const ry = rx * 0.45;
    cx += Math.cos(ang) * rx;
    cy += Math.sin(ang) * ry;
  }

  // Motion presets (Slide 11: Walk · Bounce · Spin · Orbit · Float · Pulse)
  const preset = L.props?.preset || 'none';
  if (preset === 'bounce') {
    const bPhase = (rawU * 3) % 1;
    const bounceH = Math.abs(Math.sin(bPhase * Math.PI));
    cy -= bounceH * 14;
    const squash = 1 - Math.exp(-bounceH * 8) * 0.16;
    w = w / squash;
    h = h * squash;
  } else if (preset === 'walk') {
    const stride = rawU * Math.PI * 6;
    cy -= Math.abs(Math.sin(stride)) * 4.5;
    rotation += Math.sin(stride) * 7.5;
  } else if (preset === 'spin') {
    rotation += rawU * 360;
  } else if (preset === 'orbit') {
    const ang = rawU * Math.PI * 2;
    cx += Math.cos(ang) * 7;
    cy += Math.sin(ang) * 4;
  } else if (preset === 'float') {
    cy += Math.sin(rawU * Math.PI * 2) * 3.5;
  } else if (preset === 'pulse') {
    const sc = 1 + Math.sin(rawU * Math.PI * 4) * 0.12;
    w *= sc;
    h *= sc;
  }

  // Soft fade-in at layer entrance
  const enterT = t - (L.start ?? 0);
  if (enterT >= 0 && enterT < 0.12) opacity *= enterT / 0.12;

  return { cx, cy, w, h, rotation, opacity: clamp(opacity, 0, 1), u, rawU };
}

/* ---------- image cache for uploaded image/SVG layers ---------- */
const imgCache = new Map();
function getCachedImage(url, onLoad) {
  if (!url) return null;
  let rec = imgCache.get(url);
  if (!rec) {
    const im = new Image();
    im.crossOrigin = 'anonymous';
    rec = { im, ready: false };
    im.onload = () => {
      rec.ready = true;
      onLoad?.();
    };
    im.src = url;
    imgCache.set(url, rec);
  }
  return rec.ready ? rec.im : null;
}

export function drawLayer2D(ctx, L, ev, W, H, onAssetReady) {
  const cx = (ev.cx / 100) * W;
  const cy = (ev.cy / 100) * H;
  const bw = Math.max(4, (ev.w / 100) * W);
  const bh = Math.max(4, (ev.h / 100) * H);
  const st = L.style || {};

  ctx.save();
  ctx.globalAlpha = ev.opacity;
  ctx.translate(cx, cy);
  ctx.rotate((ev.rotation * Math.PI) / 180);

  if (st.glow > 0) {
    ctx.shadowColor = st.fill || L.color || '#38C6CD';
    ctx.shadowBlur = st.glow;
  }

  if (L.kind === 'image' && st.image_url) {
    const im = getCachedImage(st.image_url, onAssetReady);
    if (im) {
      ctx.drawImage(im, -bw / 2, -bh / 2, bw, bh);
    } else {
      ctx.fillStyle = 'rgba(255,255,255,.15)';
      ctx.fillRect(-bw / 2, -bh / 2, bw, bh);
    }
    ctx.restore();
    return;
  }

  if (L.kind === 'text') {
    const fs = Math.max(14, Math.round((st.font_size || 34) * (W / 960)));
    ctx.font = `${st.font_weight || 700} ${fs}px "Plus Jakarta Sans", sans-serif`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillStyle = st.fill || L.color || '#FFFFFF';
    ctx.fillText(st.text || L.name, 0, 0);
    ctx.restore();
    return;
  }

  if (L.kind === 'particles') {
    const count = st.particle_count || 14;
    for (let i = 0; i < count; i++) {
      const sd = i * 1.618;
      const px = ((i / count) - 0.5) * bw + Math.sin(ev.rawU * 6 + sd) * 18;
      const py = (((ev.rawU * 1.2 + i * 0.13) % 1) - 0.5) * bh;
      ctx.save();
      ctx.translate(px, py);
      ctx.rotate(ev.rawU * 4 + sd);
      ctx.fillStyle = st.fill || L.color || '#E57D93';
      ctx.beginPath();
      if (st.particle_kind === 'sparkles') {
        for (let k = 0; k < 4; k++) {
          const a = (k * Math.PI) / 2;
          ctx.lineTo(Math.cos(a) * 8, Math.sin(a) * 8);
          ctx.lineTo(Math.cos(a + Math.PI / 4) * 3, Math.sin(a + Math.PI / 4) * 3);
        }
        ctx.closePath();
      } else {
        ctx.ellipse(0, 0, 8, 4.5, 0, 0, Math.PI * 2);
      }
      ctx.fill();
      ctx.restore();
    }
    ctx.restore();
    return;
  }

  // Shapes
  const fill1 = st.fill || L.color || '#38C6CD';
  const fill2 = st.fill2 || fill1;
  const grad = ctx.createLinearGradient(-bw / 2, -bh / 2, bw / 2, bh / 2);
  grad.addColorStop(0, fill1);
  grad.addColorStop(1, fill2);
  ctx.fillStyle = grad;

  const shp = st.shape || 'circle';
  ctx.beginPath();
  if (shp === 'rect' || shp === 'rounded') {
    const r = shp === 'rounded' ? Math.min(bw, bh) * 0.18 : 2;
    ctx.roundRect(-bw / 2, -bh / 2, bw, bh, r);
    ctx.fill();
  } else if (shp === 'triangle') {
    ctx.moveTo(0, -bh / 2);
    ctx.lineTo(bw / 2, bh / 2);
    ctx.lineTo(-bw / 2, bh / 2);
    ctx.closePath();
    ctx.fill();
  } else if (shp === 'star') {
    const outer = Math.min(bw, bh) / 2;
    const inner = outer * 0.44;
    for (let i = 0; i < 10; i++) {
      const a = -Math.PI / 2 + (i * Math.PI) / 5;
      const rad = i % 2 === 0 ? outer : inner;
      if (i === 0) ctx.moveTo(Math.cos(a) * rad, Math.sin(a) * rad);
      else ctx.lineTo(Math.cos(a) * rad, Math.sin(a) * rad);
    }
    ctx.closePath();
    ctx.fill();
  } else if (shp === 'ring') {
    ctx.strokeStyle = fill1;
    ctx.lineWidth = Math.max(3, Math.min(bw, bh) * 0.12);
    ctx.ellipse(0, 0, bw * 0.44, bh * 0.44, 0, 0, Math.PI * 2);
    ctx.stroke();
  } else if (shp === 'arrow') {
    ctx.moveTo(-bw * 0.45, -bh * 0.16);
    ctx.lineTo(bw * 0.1, -bh * 0.16);
    ctx.lineTo(bw * 0.1, -bh * 0.45);
    ctx.lineTo(bw * 0.48, 0);
    ctx.lineTo(bw * 0.1, bh * 0.45);
    ctx.lineTo(bw * 0.1, bh * 0.16);
    ctx.lineTo(-bw * 0.45, bh * 0.16);
    ctx.closePath();
    ctx.fill();
  } else if (shp === 'drop') {
    ctx.moveTo(0, -bh * 0.5);
    ctx.bezierCurveTo(bw * 0.48, -bh * 0.05, bw * 0.48, bh * 0.48, 0, bh * 0.5);
    ctx.bezierCurveTo(-bw * 0.48, bh * 0.48, -bw * 0.48, -bh * 0.05, 0, -bh * 0.5);
    ctx.closePath();
    ctx.fill();
  } else if (shp === 'bottle') {
    ctx.roundRect(-bw * 0.32, -bh * 0.2, bw * 0.64, bh * 0.68, 12);
    ctx.fill();
    ctx.fillStyle = '#E8BE5E';
    ctx.fillRect(-bw * 0.14, -bh * 0.48, bw * 0.28, bh * 0.26);
  } else if (shp === 'ribbon') {
    ctx.strokeStyle = fill1;
    ctx.lineWidth = Math.max(5, bh * 0.22);
    ctx.lineCap = 'round';
    for (let i = 0; i <= 20; i++) {
      const s = i / 20;
      const rx = -bw * 0.45 + s * bw * 0.9;
      const ry = Math.sin(s * Math.PI * 2 + ev.rawU * 6) * bh * 0.35;
      if (i === 0) ctx.moveTo(rx, ry);
      else ctx.lineTo(rx, ry);
    }
    ctx.stroke();
  } else if (shp === 'blob') {
    const pts = 8;
    const rx = bw * 0.46;
    const ry = bh * 0.46;
    for (let i = 0; i <= pts; i++) {
      const a = (i / pts) * Math.PI * 2;
      const wob = 1 + 0.14 * Math.sin(a * 3 + ev.rawU * 5);
      const px = Math.cos(a) * rx * wob;
      const py = Math.sin(a) * ry * wob;
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.closePath();
    ctx.fill();
  } else {
    // Circle / ellipse
    ctx.ellipse(0, 0, bw / 2, bh / 2, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  if (st.stroke && (st.stroke_width || 0) > 0 && shp !== 'ring' && shp !== 'ribbon') {
    ctx.strokeStyle = st.stroke;
    ctx.lineWidth = st.stroke_width;
    ctx.stroke();
  }

  ctx.restore();
}

/** Draw the full Canvas 2D MotionScene onto any 2D context at timestamp t. */
export function renderCanvas2DScene(ctx, scene, t, onAssetReady) {
  const W = ctx.canvas.width;
  const H = ctx.canvas.height;

  // Backdrop
  if (scene.bg_type === 'solid') {
    ctx.fillStyle = scene.bg_color || '#0F1518';
    ctx.fillRect(0, 0, W, H);
  } else {
    const bg = ctx.createLinearGradient(0, 0, 0, H);
    bg.addColorStop(0, scene.bg_color || '#0F1518');
    bg.addColorStop(1, scene.bg_color2 || '#1C2A32');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);
  }
  if (scene.bg_image) {
    const bgIm = getCachedImage(scene.bg_image, onAssetReady);
    if (bgIm) ctx.drawImage(bgIm, 0, 0, W, H);
  }

  // Camera transform
  const cam = scene.layers.find((l) => l.kind === 'camera' && l.visible);
  ctx.save();
  if (cam) {
    const ev = evalLayer(cam, t);
    const zoom = 1 + Math.max(0, (100 - cam.box.w) / 100) * 0.45;
    ctx.translate(W / 2, H / 2);
    ctx.scale(zoom, zoom);
    ctx.translate(-W * (ev.cx / 100), -H * (ev.cy / 100));
  }

  for (const L of scene.layers) {
    if (!L.visible || L.kind === 'camera') continue;
    if (t < L.start || t > L.end) continue;
    const ev = evalLayer(L, t);
    drawLayer2D(ctx, L, ev, W, H, onAssetReady);
  }
  ctx.restore();
}

/* ---------- Sandboxed Parameterized Code Scene Runtime ---------- */

let sandboxLoadedCode = null;
let sandboxReady = false;
let pendingSandboxRender = null;
const captureResolvers = new Map();

function buildSandboxHTML(userCode) {
  const safeCode = (userCode || '').replace(/<\/script>/gi, '<\\/script>');
  // Strip leading `export ` so user module code runs smoothly in sandbox runtime
  const executable = safeCode.replace(/\bexport\s+function\s+render\b/, 'function render').replace(/\bexport\s+default\s+/, '');
  return `<!doctype html><html><head><meta charset="utf-8"><style>
    html,body,canvas{margin:0;padding:0;width:100%;height:100%;overflow:hidden;background:#0F1518;display:block}
  </style></head><body>
  <canvas id="c"></canvas>
  <script>
  const cv = document.getElementById('c');
  const ctx = cv.getContext('2d');
  const clamp = (v,a,b)=>Math.min(b,Math.max(a,v));
  function bezPoint(p,u){const v=1-u;return[v*v*v*p[0][0]+3*v*v*u*p[1][0]+3*v*u*u*p[2][0]+u*u*u*p[3][0],v*v*v*p[0][1]+3*v*v*u*p[1][1]+3*v*u*u*p[2][1]+u*u*u*p[3][1]];}
  function bezEase(b){const[x1,y1,x2,y2]=b||[.42,0,.58,1];const cx=3*x1,bx=3*(x2-x1)-cx,ax=1-cx-bx,cy=3*y1,by=3*(y2-y1)-cy,ay=1-cy-by;
    const sx=t=>((ax*t+bx)*t+cx)*t,sy=t=>((ay*t+by)*t+cy)*t;
    return x=>{let lo=0,hi=1,t=clamp(x,0,1);for(let i=0;i<22;i++){const v=sx(t);if(Math.abs(v-x)<1e-5)break;if(v<x)lo=t;else hi=t;t=(lo+hi)/2;}return sy(t);};}
  function evalLayer(L,t){
    const span=Math.max(.05,(L.end??5)-(L.start??0)),spd=L.props?.speed??1;
    let rawU=((t-(L.start??0))/span)*spd;rawU=L.props?.loop?((rawU%1)+1)%1:clamp(rawU,0,1);
    const u=bezEase(L.props?.bez)(rawU);
    let cx=L.box.x+L.box.w/2,cy=L.box.y+L.box.h/2;
    if(L.path&&L.path.length===4){const pt=bezPoint(L.path,u);cx=pt[0];cy=pt[1];}
    let w=L.box.w,h=L.box.h,rotation=L.props?.rotation??0,opacity=L.props?.opacity??1;
    const orb=L.props?.orbit??0;
    if(orb>0){const ang=u*Math.PI*2+orb*Math.PI/180,rx=Math.min(18,w*.25)*(orb/90);cx+=Math.cos(ang)*rx;cy+=Math.sin(ang)*rx*.45;}
    const pr=L.props?.preset||'none';
    if(pr==='bounce'){const bp=(rawU*3)%1,bh=Math.abs(Math.sin(bp*Math.PI));cy-=bh*14;}
    else if(pr==='walk'){const st=rawU*Math.PI*6;cy-=Math.abs(Math.sin(st))*4.5;rotation+=Math.sin(st)*7.5;}
    else if(pr==='spin'){rotation+=rawU*360;}
    else if(pr==='orbit'){const a=rawU*Math.PI*2;cx+=Math.cos(a)*7;cy+=Math.sin(a)*4;}
    else if(pr==='float'){cy+=Math.sin(rawU*Math.PI*2)*3.5;}
    else if(pr==='pulse'){const sc=1+Math.sin(rawU*Math.PI*4)*.12;w*=sc;h*=sc;}
    const et=t-(L.start??0);if(et>=0&&et<.12)opacity*=et/.12;
    return {cx,cy,w,h,rotation,opacity:clamp(opacity,0,1),u,rawU};
  }
  function drawDefaultLayer(ctx,L,ev,W,H){
    const cx=ev.cx/100*W,cy=ev.cy/100*H,bw=ev.w/100*W,bh=ev.h/100*H;
    ctx.save();ctx.translate(cx,cy);ctx.rotate(ev.rotation*Math.PI/180);ctx.fillStyle=L.style?.fill||L.color||'#38C6CD';
    if(L.kind==='text'){ctx.font=(L.style?.font_weight||700)+' '+Math.max(14,Math.round((L.style?.font_size||34)*W/960))+'px sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(L.style?.text||L.name,0,0);}
    else{ctx.beginPath();ctx.ellipse(0,0,bw/2,bh/2,0,0,Math.PI*2);ctx.fill();}
    ctx.restore();
  }
  let userRender = null;
  let compileErr = null;
  try {
    ${executable}
    if (typeof render === 'function') userRender = render;
    else compileErr = 'Code scene must define export function render(ctx, t, dur, state)';
  } catch (e) { compileErr = String(e); }

  function draw(msg){
    if(cv.width!==msg.width||cv.height!==msg.height){cv.width=msg.width;cv.height=msg.height;}
    if(compileErr){
      ctx.fillStyle='#1C1315';ctx.fillRect(0,0,cv.width,cv.height);
      ctx.fillStyle='#FF8A8A';ctx.font='600 14px monospace';ctx.fillText('Code error: '+compileErr.slice(0,90),14,34);
      return;
    }
    try {
      const state = Object.assign({}, msg.scene, { evalLayer, drawDefaultLayer });
      userRender(ctx, msg.t, msg.dur, state);
    } catch (e) {
      ctx.fillStyle='rgba(28,19,21,0.85)';ctx.fillRect(0,0,cv.width,cv.height);
      ctx.fillStyle='#FF8A8A';ctx.font='600 13px monospace';ctx.fillText('Runtime error: '+String(e).slice(0,90),14,34);
    }
  }
  window.addEventListener('message', ev => {
    const d = ev.data || {};
    if(d.type==='RENDER'){ draw(d); }
    else if(d.type==='CAPTURE'){ draw(d); parent.postMessage({type:'CAPTURED', reqId:d.reqId, dataUrl:cv.toDataURL('image/jpeg',0.9)}, '*'); }
  });
  parent.postMessage({type:'SANDBOX_READY', error: compileErr}, '*');
  </script></body></html>`;
}

window.addEventListener('message', (ev) => {
  const d = ev.data || {};
  if (d.type === 'SANDBOX_READY') {
    sandboxReady = true;
    if (pendingSandboxRender) {
      const iframe = document.getElementById('aSandbox');
      iframe?.contentWindow?.postMessage(pendingSandboxRender, '*');
      pendingSandboxRender = null;
    }
  } else if (d.type === 'CAPTURED' && captureResolvers.has(d.reqId)) {
    const resolve = captureResolvers.get(d.reqId);
    captureResolvers.delete(d.reqId);
    resolve(d.dataUrl);
  }
});

/** Render Mode A at timestamp t using either Canvas 2D or Sandboxed Code Engine. */
export function renderModeAFrame(t) {
  const sc = sceneA();
  if (!sc) return;
  const canvas = document.getElementById('aCanvas');
  const iframe = document.getElementById('aSandbox');
  if (!canvas || !iframe) return;

  if (sc.renderer === 'code_sandbox' && sc.code) {
    canvas.hidden = true;
    iframe.hidden = false;
    if (sandboxLoadedCode !== sc.code) {
      sandboxLoadedCode = sc.code;
      sandboxReady = false;
      iframe.srcdoc = buildSandboxHTML(sc.code);
    }
    const payload = { type: 'RENDER', t, dur: sc.dur, width: sc.width, height: sc.height, scene: sc };
    if (sandboxReady && iframe.contentWindow) {
      iframe.contentWindow.postMessage(payload, '*');
    } else {
      pendingSandboxRender = payload;
    }
  } else {
    iframe.hidden = true;
    canvas.hidden = false;
    if (canvas.width !== sc.width || canvas.height !== sc.height) {
      canvas.width = sc.width;
      canvas.height = sc.height;
    }
    const ctx = canvas.getContext('2d');
    renderCanvas2DScene(ctx, sc, t, () => renderModeAFrame(t));
  }
}

export function resetSandboxCache() {
  sandboxLoadedCode = null;
  sandboxReady = false;
}

/** Capture deterministic frames across [0, scene.dur] for MP4/GIF export & V2V input. */
export async function captureMotionFrames(onProgress) {
  const sc = sceneA();
  if (!sc) throw new Error('No Mode A scene loaded');
  const fps = Math.max(8, Math.min(24, sc.fps || 20));
  const total = Math.max(4, Math.round(sc.dur * fps));
  const frames = [];

  if (sc.renderer === 'code_sandbox' && sc.code) {
    const iframe = document.getElementById('aSandbox');
    if (sandboxLoadedCode !== sc.code) {
      sandboxLoadedCode = sc.code;
      sandboxReady = false;
      iframe.srcdoc = buildSandboxHTML(sc.code);
    }
    // Wait briefly until sandbox reports ready
    let tries = 0;
    while (!sandboxReady && tries < 60) {
      await new Promise((r) => setTimeout(r, 30));
      tries++;
    }
    for (let i = 0; i < total; i++) {
      const t = (i / Math.max(1, total - 1)) * sc.dur;
      const reqId = `cap_${Date.now()}_${i}`;
      const dataUrl = await new Promise((resolve) => {
        captureResolvers.set(reqId, resolve);
        iframe.contentWindow.postMessage({ type: 'CAPTURE', reqId, t, dur: sc.dur, width: sc.width, height: sc.height, scene: sc }, '*');
      });
      frames.push(dataUrl);
      if (i % 5 === 0 || i === total - 1) onProgress?.((i + 1) / total);
    }
  } else {
    const off = document.createElement('canvas');
    off.width = sc.width;
    off.height = sc.height;
    const ctx = off.getContext('2d');
    for (let i = 0; i < total; i++) {
      const t = (i / Math.max(1, total - 1)) * sc.dur;
      renderCanvas2DScene(ctx, sc, t);
      frames.push(off.toDataURL('image/jpeg', 0.9));
      if (i % 8 === 0 || i === total - 1) {
        onProgress?.((i + 1) / total);
        await new Promise((r) => setTimeout(r, 0));
      }
    }
  }
  return { frames, width: sc.width, height: sc.height, fps };
}
