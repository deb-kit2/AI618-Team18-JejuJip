"""Comprehensive FastAPI + Media Pipeline + Mode A/B workflow tests."""

from __future__ import annotations

import base64
import io
import time
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image


def _make_jpeg_data_url(width: int, height: int, rgb: tuple[int, int, int]) -> str:
    im = Image.new("RGB", (width, height), rgb)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _make_png_bytes(width: int = 120, height: int = 80, rgb: tuple[int, int, int] = (20, 150, 160)) -> bytes:
    im = Image.new("RGB", (width, height), rgb)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    tmp_data = tmp_path_factory.mktemp("ivs_data")
    import backend.config as cfg
    from backend import main, storage
    from backend.providers.registry import registry

    # Use fast deterministic mock providers in unit tests (GPU models tested separately)
    orig_active = dict(registry.active)
    for slot in registry.active:
        registry.set_active(slot, "mock")

    orig_data = cfg.DATA_DIR
    orig_proj = cfg.PROJECTS_DIR
    cfg.DATA_DIR = tmp_data
    cfg.PROJECTS_DIR = tmp_data / "projects"
    cfg.ensure_dirs()

    # Re-mount /data to isolated test storage
    for route in list(main.app.routes):
        if getattr(route, "name", None) == "data":
            main.app.routes.remove(route)
    from fastapi.staticfiles import StaticFiles

    main.app.mount("/data", StaticFiles(directory=str(cfg.DATA_DIR)), name="data")
    storage.ensure_starter_projects()

    with TestClient(main.app) as c:
        yield c, tmp_data

    cfg.DATA_DIR = orig_data
    cfg.PROJECTS_DIR = orig_proj
    registry.active.update(orig_active)


def _wait_for_job(c: TestClient, job_id: str, timeout: float = 40.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = c.get(f"/api/jobs/{job_id}")
        assert r.status_code == 200
        data = r.json()
        if data["status"] in ("done", "failed", "cancelled"):
            return data
        time.sleep(0.15)
    raise AssertionError(f"Job {job_id} timed out")


def test_health_and_starters(client):
    c, _ = client
    assert c.get("/api/health").json()["status"] == "ok"
    assert c.get("/").status_code == 200

    projs = c.get("/api/projects").json()
    ids = {p["id"] for p in projs}
    assert "demo-orvelle" in ids
    assert "demo-bounce" in ids

    orvelle = c.get("/api/projects/demo-orvelle").json()
    assert orvelle["motion"]["renderer"] == "code_sandbox"
    assert len(orvelle["motion"]["layers"]) == 7
    assert len(orvelle["keyframes"]["frames"]) == 32


def test_project_crud_and_asset_upload(client):
    c, _ = client
    created = c.post(
        "/api/projects",
        json={"name": "Test Studio", "template": "blank_canvas", "aspect": "16:9", "dur": 4.0},
    ).json()
    pid = created["id"]
    assert created["motion"]["width"] == 960
    assert created["motion"]["dur"] == 4.0

    # Upload PNG asset
    up = c.post(
        f"/api/projects/{pid}/assets",
        files={"file": ("sprite.png", _make_png_bytes(), "image/png")},
    )
    assert up.status_code == 200
    asset = up.json()
    assert asset["kind"] == "image"
    assert asset["width"] == 120
    assert c.get(asset["url"]).status_code == 200
    assert c.get(asset["thumb_url"]).status_code == 200

    # Duplicate & delete
    dup = c.post(f"/api/projects/{pid}/duplicate").json()
    assert dup["id"] != pid
    assert c.delete(f"/api/projects/{dup['id']}").status_code == 200
    assert c.get(f"/api/projects/{dup['id']}").status_code == 404


def test_mode_a_agent_export_and_v2v_render(client):
    c, tmp_data = client
    created = c.post(
        "/api/projects",
        json={"name": "Mode A Pipeline", "template": "bounce_demo", "aspect": "16:9", "dur": 2.0},
    ).json()
    pid = created["id"]

    # 1. Motion Agent: edit & compose & to_code
    r1 = c.post(
        f"/api/projects/{pid}/motion/agent",
        json={"prompt": "Add a bouncing red star", "action": "edit"},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert len(d1["scene"]["layers"]) == len(created["motion"]["layers"]) + 1

    r2 = c.post(
        f"/api/projects/{pid}/motion/agent",
        json={"prompt": "Convert to code mode", "action": "to_code"},
    )
    assert r2.status_code == 200
    assert r2.json()["scene"]["renderer"] == "code_sandbox"
    assert "function render" in (r2.json()["scene"]["code"] or "")

    # 2. Export frames to real H.264 MP4 + GIF
    frames = [_make_jpeg_data_url(320, 180, (20 + i * 15, 80, 160)) for i in range(10)]
    exp = c.post(
        f"/api/projects/{pid}/motion/export-frames",
        json={"frames": frames, "width": 320, "height": 180, "fps": 10, "export_gif": True},
    )
    assert exp.status_code == 200
    mp4_url = exp.json()["mp4_url"]
    gif_url = exp.json()["gif_url"]
    assert c.get(mp4_url).status_code == 200
    assert c.get(gif_url).status_code == 200

    # Verify video actually decodes via OpenCV
    mp4_disk = tmp_data / mp4_url.removeprefix("/data/")
    cap = cv2.VideoCapture(str(mp4_disk))
    ok, fr = cap.read()
    cap.release()
    assert ok and fr.shape[:2] == (180, 320)

    # 3. Trigger real V2V render job
    job = c.post(
        f"/api/projects/{pid}/render",
        json={
            "mode": "motion",
            "motion_video_url": mp4_url,
            "structure": 0.65,
            "prompt": "Warm luxury golden studio light",
            "seed": 12345,
            "input_hash": "hash_v1",
            "export_gif": True,
        },
    ).json()
    done = _wait_for_job(c, job["id"])
    assert done["status"] == "done", done
    assert c.get(done["result"]["mp4_url"]).status_code == 200
    assert c.get(done["result"]["gif_url"]).status_code == 200

    renders = c.get(f"/api/projects/{pid}/renders").json()
    assert len(renders) == 1
    assert renders[0]["mode"] == "motion"
    assert renders[0]["latency_ms"] >= 0


def test_mode_b_storyboard_edit_inbetween_crossfade_and_i2v(client):
    c, tmp_data = client
    created = c.post(
        "/api/projects",
        json={"name": "Mode B Pipeline", "template": "blank_canvas", "aspect": "16:9", "dur": 3.0},
    ).json()
    pid = created["id"]

    # 1. Generate brand-new 4-frame storyboard
    gen = c.post(
        f"/api/projects/{pid}/keyframes/generate",
        json={"prompt": "Traveler in a yellow coat walking across meadow", "num_frames": 4, "dur": 3.0},
    )
    assert gen.status_code == 200
    sb = gen.json()
    assert len(sb["frames"]) == 4
    assert sb["crossfade_url"]
    assert c.get(sb["crossfade_url"]).status_code == 200

    # 2. Apply real spatial reposition + region edit to frame 1
    f0 = sb["frames"][0]
    orig_path = tmp_data / f0["src"].removeprefix("/data/")
    orig_arr = np.asarray(Image.open(orig_path))

    upd = c.post(
        f"/api/projects/{pid}/keyframes/{f0['id']}/update",
        json={
            "prompt": "Warm golden hour sunset lighting",
            "keep": True,
            "region": {"x": 52.0, "y": 40.0, "w": 20.0, "h": 30.0, "o": {"x": 20.0, "y": 40.0}},
            "redits": ["red jacket"],
        },
    )
    assert upd.status_code == 200
    upd_data = upd.json()
    assert upd_data["frame"]["version"] == 2
    new_path = tmp_data / upd_data["frame"]["src"].removeprefix("/data/")
    new_arr = np.asarray(Image.open(new_path))
    assert orig_arr.shape == new_arr.shape
    # Confirm actual pixel edits happened!
    assert float(np.mean(np.abs(orig_arr.astype(float) - new_arr.astype(float)))) > 2.0

    # 2b. Region-edit ONLY (without subject move) — regression check for writable buffer
    f1 = sb["frames"][1]
    upd_only_region = c.post(
        f"/api/projects/{pid}/keyframes/{f1['id']}/update",
        json={
            "keep": True,
            "region": {"x": 30.0, "y": 30.0, "w": 25.0, "h": 25.0},
            "redits": ["bright red coat"],
        },
    )
    assert upd_only_region.status_code == 200
    assert upd_only_region.json()["frame"]["version"] == 2

    # 3. Insert in-between frame and synthesize via optical flow
    doc = c.get(f"/api/projects/{pid}").json()
    f_a = doc["keyframes"]["frames"][0]
    f_b = doc["keyframes"]["frames"][1]
    inbetween = {
        "id": "new_mid",
        "src": f_a["src"],
        "thumb": f_a["thumb"],
        "t": round((f_a["t"] + f_b["t"]) / 2, 3),
        "t0": round((f_a["t"] + f_b["t"]) / 2, 3),
        "name": "In-between",
        "prompt": "Mid transition",
        "keep": True,
        "region": None,
        "redits": [],
        "notes": [{"k": "new", "label": "Not generated yet"}],
        "inserted": True,
        "updated": False,
        "version": 1,
    }
    doc["keyframes"]["frames"].insert(1, inbetween)
    assert c.put(f"/api/projects/{pid}", json=doc).status_code == 200

    synth = c.post(f"/api/projects/{pid}/keyframes/new_mid/update", json={"keep": True})
    assert synth.status_code == 200
    assert synth.json()["frame"]["inserted"] is False
    assert "Optical-flow" in synth.json()["summary"]

    # 4. Rebuild timed crossfade
    xf = c.post(f"/api/projects/{pid}/keyframes/crossfade")
    assert xf.status_code == 200
    assert c.get(xf.json()["crossfade_url"]).status_code == 200

    # 5. Trigger real I2V render job
    job = c.post(
        f"/api/projects/{pid}/render",
        json={"mode": "keyframes", "input_hash": "kf_hash_1", "export_gif": True},
    ).json()
    done = _wait_for_job(c, job["id"], timeout=60.0)
    assert done["status"] == "done", done
    assert c.get(done["result"]["mp4_url"]).status_code == 200
    assert c.get(done["result"]["gif_url"]).status_code == 200


def test_providers_endpoint(client):
    c, _ = client
    plist = c.get("/api/providers").json()
    slots = {p["slot"] for p in plist}
    assert slots == {"motion_agent", "keyframe_image", "v2v", "i2v"}
    pids = {p["id"] for p in plist}
    assert {
        "gemini",
        "gemini_image",
        "fal_wan_v2v",
        "fal_kling_v2v",
        "fal_ltx25_i2v",
        "qwen_local",
        "flux2_klein",
        "wan_vace_v2v",
        "wan_vace_i2v",
    }.issubset(pids)

    # Switching to unavailable stub returns 400
    bad = c.put("/api/providers", json={"slot": "i2v", "provider_id": "ltx25_local"})
    assert bad.status_code == 400

    # Switching to mock succeeds
    ok = c.put("/api/providers", json={"slot": "i2v", "provider_id": "mock"})
    assert ok.status_code == 200
    assert ok.json()["active"] is True


def test_dotenv_loader_and_gemini_providers(tmp_path, monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from backend import config, storage
    from backend.providers.gemini_keyframe import GeminiKeyframeImageProvider
    from backend.providers.llm_motion import GeminiMotionAgentProvider
    from backend.schemas import KeyframeItem

    # 1. Test .env parser respects comments, quotes, export prefix, and does not override shell env
    env_file = tmp_path / ".env"
    env_file.write_text(
        '# comment\nexport TEST_IVS_A="hello_world"\nTEST_IVS_B=from_file\nEMPTY_VAR=\n',
        encoding="utf-8",
    )
    monkeypatch.delenv("TEST_IVS_A", raising=False)
    monkeypatch.setenv("TEST_IVS_B", "from_shell")
    loaded = config.load_dotenv_file(env_file)
    assert loaded["TEST_IVS_A"] == "hello_world"
    assert loaded["TEST_IVS_B"] == "from_shell"

    # 2. Test GeminiMotionAgentProvider (edit JSON patch + to_code + 404 model fallback)
    monkeypatch.setenv("GEMINI_API_KEY", "test_key_123")
    calls: list[str] = []

    class FakeModels:
        def generate_content(self, *, model, contents, config=None):
            calls.append(model)
            if len(calls) == 1:
                raise RuntimeError("404 NOT_FOUND: model retired")
            if config and getattr(config, "response_modalities", None):
                buf = io.BytesIO()
                Image.new("RGB", (320, 180), (40, 110, 220)).save(buf, format="JPEG")
                part = SimpleNamespace(inline_data=SimpleNamespace(data=buf.getvalue()))
                return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))])
            if isinstance(contents, str) and "Write a polished procedural Canvas 2D" in contents:
                return SimpleNamespace(text="```javascript\n// SUMMARY: Glowing canvas\nexport function render(ctx, t, dur, state) { ctx.clearRect(0,0,10,10); }\n```")
            return SimpleNamespace(
                text='{"summary":"Added orbiting moon","add_layers":[{"id":"moon","name":"Moon","kind":"shape","color":"#E6B43A","start":0,"end":5,"box":{"x":15,"y":15,"w":14,"h":14},"path":[[20,20],[40,10],[60,10],[80,20]],"props":{"preset":"orbit","speed":1.2},"style":{"shape":"circle","fill":"#E6B43A"}}]}'
            )

    import google.genai as genai_mod

    monkeypatch.setattr(genai_mod, "Client", lambda api_key=None: SimpleNamespace(models=FakeModels()))

    agent = GeminiMotionAgentProvider(model="retired-test-model")
    assert agent.available is True
    sc = storage._build_bounce_motion(dur=5.0, width=960, height=540)
    sc2, summary = asyncio.run(agent.generate_or_edit_scene("Add an orbiting moon", sc, action="edit"))
    assert len(calls) == 2  # fell back cleanly after 404
    assert len(sc2.layers) == len(sc.layers) + 1
    assert "moon" in summary.lower()

    sc_code, _ = asyncio.run(agent.generate_or_edit_scene("", sc2, action="to_code"))
    assert sc_code.renderer == "code_sandbox"
    assert "function render" in (sc_code.code or "")

    # 3. Test GeminiKeyframeImageProvider (storyboard gen + masked region edit + in-between)
    img_prov = GeminiKeyframeImageProvider(model="gemini-2.5-flash-image")
    assert img_prov.available is True
    src_jpg = tmp_path / "src.jpg"
    Image.new("RGB", (320, 180), (220, 180, 90)).save(src_jpg, format="JPEG")
    out_gen = tmp_path / "gen.jpg"
    out_edit = tmp_path / "edit.jpg"
    out_mid = tmp_path / "mid.jpg"

    asyncio.run(img_prov.generate_storyboard_frame(out_gen, "Sunset meadow", 0, 4, "Start", "Warm meadow", 320, 180))
    assert out_gen.exists() and Image.open(out_gen).size == (320, 180)

    kf = KeyframeItem(id="kf1", src="/demo-assets/kf/kf01.jpg", thumb="/demo-assets/thumb/kf01.jpg", t=1.0, t0=1.0, name="F1", prompt="Meadow")
    msg = asyncio.run(
        img_prov.update_keyframe(
            kf, src_jpg, out_edit, None, None, "Meadow", True,
            {"x": 40.0, "y": 40.0, "w": 20.0, "h": 20.0, "o": None}, ["cobalt blue jacket"], False, 320, 180
        )
    )
    assert out_edit.exists() and "Gemini" in msg
    # Verify untouched corner pixel stayed close to original yellow (220,180,90) rather than blue (40,110,220)
    corner = np.asarray(Image.open(out_edit))[5, 5]
    assert int(corner[0]) > 180 and int(corner[2]) < 130

    msg_mid = asyncio.run(
        img_prov.update_keyframe(kf, src_jpg, out_mid, src_jpg, out_gen, "Transition", True, None, [], True, 320, 180)
    )
    assert out_mid.exists() and "in-between" in msg_mid.lower()


def test_fal_video_providers(tmp_path, monkeypatch):
    import asyncio
    from backend import media, storage
    from backend.providers import fal_video
    from backend.providers.fal_video import FalKlingV2VProvider, FalLTX25I2VProvider, FalWanV2VProvider
    from backend.schemas import KeyframeItem

    # Create a real tiny H.264 MP4 fixture that our mocked fal downloader returns
    sample_mp4 = tmp_path / "sample.mp4"
    frames = [np.full((180, 320, 3), (30 + i * 10, 90, 180), dtype=np.uint8) for i in range(12)]
    media.encode_rgb_frames_to_mp4(frames, sample_mp4, width=320, height=180, fps=12)

    monkeypatch.setenv("FAL_KEY", "test_fal_key_abc")
    monkeypatch.setenv("IVS_FAL_MAX_I2V_SEGMENTS", "3")

    uploads: list[str] = []
    sub_calls: list[tuple[str, dict]] = []

    class Queued:
        position = 1

    class InProgress:
        logs = [{"message": "denoising step 10/15"}]

    import fal_client

    async def fake_upload(path: str) -> str:
        uploads.append(path)
        return f"https://fal.media/files/{Path(path).name}"

    async def fake_subscribe(endpoint: str, arguments: dict, with_logs: bool = False, on_queue_update=None):
        sub_calls.append((endpoint, dict(arguments)))
        if on_queue_update:
            on_queue_update(Queued())
            on_queue_update(InProgress())
        return {"video": {"url": "https://fal.media/out/render.mp4"}}

    async def fake_download(url: str, dst: Path) -> Path:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(sample_mp4.read_bytes())
        return dst

    monkeypatch.setattr(fal_client, "upload_file_async", fake_upload)
    monkeypatch.setattr(fal_client, "subscribe_async", fake_subscribe)
    monkeypatch.setattr(fal_video, "_download_file", fake_download)

    sc = storage._build_bounce_motion(dur=2.0, width=320, height=180)
    progress_events: list[float] = []

    # 1. FalWanV2VProvider: verifies structure_strength -> strength mapping & transcoded MP4
    wan = FalWanV2VProvider()
    assert wan.available is True
    out_wan = tmp_path / "wan_out.mp4"
    meta_wan = asyncio.run(
        wan.render_v2v(
            sample_mp4,
            out_wan,
            "Warm studio cinema",
            structure_strength=0.8,
            seed=42,
            scene=sc,
            on_progress=lambda p, _s, _d: progress_events.append(p),
        )
    )
    assert out_wan.exists()
    assert meta_wan["width"] == 320 and meta_wan["height"] == 180
    assert sub_calls[0][0] == fal_video.config.FAL_WAN_V2V_ENDPOINT
    assert sub_calls[0][1]["resolution"] == "480p"
    assert sub_calls[0][1]["strength"] == pytest.approx(0.51, abs=0.02)
    assert sub_calls[0][1]["seed"] == 42
    assert progress_events[-1] == 1.0

    # 2. FalKlingV2VProvider: verifies Kling endpoint & payload
    kling = FalKlingV2VProvider()
    assert kling.available is True
    out_kling = tmp_path / "kling_out.mp4"
    meta_kling = asyncio.run(
        kling.render_v2v(
            sample_mp4,
            out_kling,
            "Photorealistic product shot",
            structure_strength=0.75,
            seed=99,
            scene=sc,
            on_progress=lambda _p, _s, _d: None,
        )
    )
    assert out_kling.exists()
    assert meta_kling["width"] == 320
    assert sub_calls[1][0] == fal_video.config.FAL_KLING_V2V_ENDPOINT
    assert "video_url" in sub_calls[1][1] and "Strictly preserve" in sub_calls[1][1]["prompt"]

    # 3. FalLTX25I2VProvider: 8 keyframes with cap=3 -> subsampled to 4 anchors / 3 stitched beats
    ltx = FalLTX25I2VProvider()
    assert ltx.available is True
    kf_pairs: list[tuple[KeyframeItem, Path]] = []
    for i in range(8):
        img_p = tmp_path / f"kf_{i:02d}.jpg"
        Image.new("RGB", (320, 180), (20 + i * 25, 100, 180)).save(img_p, format="JPEG")
        kf = KeyframeItem(
            id=f"kf_{i}",
            src=f"/data/kf_{i}.jpg",
            thumb=f"/data/kf_{i}.jpg",
            t=round(i * 0.5, 2),
            t0=round(i * 0.5, 2),
            name=f"Beat {i + 1}",
            prompt=f"Scene beat {i + 1}",
        )
        kf_pairs.append((kf, img_p))

    sub_calls.clear()
    out_i2v = tmp_path / "ltx_i2v.mp4"
    meta_i2v = asyncio.run(
        ltx.render_i2v(
            kf_pairs,
            out_i2v,
            dur=4.0,
            fps=20,
            width=320,
            height=180,
            seed=7,
            on_progress=lambda _p, _s, _d: None,
            quality="fast",
        )
    )
    assert out_i2v.exists()
    assert meta_i2v["segments"] == 3
    assert meta_i2v["anchors_used"] == 4
    assert meta_i2v["total_anchors"] == 8
    assert meta_i2v["resolution"] == "720p"
    assert len(sub_calls) == 3
    assert all(ep == fal_video.config.FAL_LTX_FAST_ENDPOINT for ep, _ in sub_calls)
    assert all("image_url" in args and "end_image_url" in args for _, args in sub_calls)
    # Confirm stitched MP4 decodes cleanly via OpenCV and matches target dimensions & duration (~4.0s)
    cap = cv2.VideoCapture(str(out_i2v))
    ok, frame = cap.read()
    cap.release()
    assert ok and frame.shape[:2] == (180, 320)
    assert 3.0 <= float(meta_i2v["duration"] or 0.0) <= 5.0

    # 4. Quality="quality" routes to LTX-2.5 Pro 1080p
    sub_calls.clear()
    out_pro = tmp_path / "ltx_pro.mp4"
    meta_pro = asyncio.run(
        ltx.render_i2v(
            kf_pairs[:2],
            out_pro,
            dur=2.0,
            fps=20,
            width=320,
            height=180,
            seed=7,
            on_progress=lambda _p, _s, _d: None,
            quality="quality",
        )
    )
    assert out_pro.exists()
    assert meta_pro["resolution"] == "1080p"
    assert sub_calls[0][0] == fal_video.config.FAL_LTX_PRO_ENDPOINT


def test_hci_study_mode_api(client):
    c, _ = client

    # 1. Task presets match AI618 Slide 20 (T1a, T1b, T2, B1)
    tasks = c.get("/api/study/tasks").json()
    task_ids = {t["id"] for t in tasks}
    assert task_ids == {"t1a_sun_arc", "t1b_lantern_drift", "t2_solar_explainer", "b1_keyframe_pilot"}
    t1a = next(t for t in tasks if t["id"] == "t1a_sun_arc")
    assert t1a["target"] is not None

    # Mode B pilot does not allow baseline prompt-only condition
    bad = c.post(
        "/api/study/trials",
        json={"participant_id": "P99", "condition": "baseline", "task_id": "b1_keyframe_pilot"},
    )
    assert bad.status_code == 400

    # 2. Start controlled T1a trial in studio condition
    started = c.post(
        "/api/study/trials",
        json={
            "participant_id": "P01",
            "counterbalance_order": "BA",
            "condition": "studio",
            "task_id": "t1a_sun_arc",
            "render_budget": 2,
        },
    )
    assert started.status_code == 200
    payload = started.json()
    trial_id = payload["trial"]["id"]
    pid = payload["project"]["id"]

    # 3. Initial starting scene is deliberately off-path & off-timing
    f_before = c.get(f"/api/study/trials/{trial_id}/fidelity").json()["fidelity"]
    assert f_before is not None
    assert f_before["success"] is False
    assert f_before["path_rmse_pct"] > 12.0
    assert f_before["timing_err_s"] > 0.5

    # 4. Correct the Sun layer to match the ground-truth T1a target spec
    doc = c.get(f"/api/projects/{pid}").json()
    tgt = t1a["target"]
    sun = next(l for l in doc["motion"]["layers"] if l["id"] == "sun")
    sun["path"] = tgt["path"]
    sun["start"] = tgt["start"]
    sun["end"] = tgt["end"]
    sun["props"]["preset"] = tgt["preset"]
    sun["props"]["easing"] = tgt["easing"]
    sun["props"]["bez"] = tgt["bez"]
    assert c.put(f"/api/projects/{pid}", json=doc).status_code == 200

    # Log interaction events
    assert c.post(f"/api/study/trials/{trial_id}/events", json={"kind": "direct_edit", "elapsed_s": 12.4}).status_code == 200
    assert c.post(f"/api/study/trials/{trial_id}/events", json={"kind": "preview_play", "elapsed_s": 25.0}).status_code == 200
    assert c.post(
        f"/api/study/trials/{trial_id}/events",
        json={"kind": "render_complete", "elapsed_s": 42.0, "detail": {"latency_ms": 1850, "provider": "mock"}},
    ).status_code == 200

    # Verify fidelity now passes cleanly
    f_after = c.get(f"/api/study/trials/{trial_id}/fidelity").json()["fidelity"]
    assert f_after["success"] is True
    assert f_after["path_rmse_pct"] < 1.0
    assert f_after["timing_err_s"] == 0.0
    assert f_after["preset_match"] is True

    # 5. Finish trial with NASA-TLX + CSI + Control/Ownership + 10-item SUS + Debrief
    finished = c.post(
        f"/api/study/trials/{trial_id}/finish",
        json={
            "elapsed_s": 58.2,
            "status": "completed",
            "survey": {
                "tlx_mental": 30,
                "tlx_physical": 10,
                "tlx_temporal": 20,
                "tlx_performance": 15,
                "tlx_effort": 25,
                "tlx_frustration": 10,
                "csi_enjoyment": 6,
                "csi_exploration": 6,
                "csi_expressiveness": 7,
                "csi_worth_effort": 6,
                "perceived_control": 7,
                "perceived_ownership": 6,
                "sus_items": [5, 1, 5, 1, 5, 1, 5, 1, 5, 1],
                "debrief_notes": "Target guide made arc adjustment immediate.",
            },
        },
    )
    assert finished.status_code == 200
    fin = finished.json()
    assert fin["status"] == "completed"
    assert fin["direct_edits"] == 1
    assert fin["preview_plays"] == 1
    assert fin["full_renders"] == 1
    assert fin["total_render_latency_ms"] == 1850
    assert fin["fidelity"]["success"] is True

    # 6. Verify CSV and JSON export endpoints
    csv_res = c.get("/api/study/export.csv")
    assert csv_res.status_code == 200
    assert "t1_path_rmse_pct" in csv_res.text and "P01" in csv_res.text and "100.0" in csv_res.text

    ev_res = c.get("/api/study/events.csv")
    assert ev_res.status_code == 200
    assert "render_complete" in ev_res.text and "direct_edit" in ev_res.text

    js_res = c.get("/api/study/export.json")
    assert js_res.status_code == 200
    assert any(t["id"] == trial_id for t in js_res.json()["trials"])

    # 7. Delete trial cleanly
    assert c.delete(f"/api/study/trials/{trial_id}").status_code == 200
