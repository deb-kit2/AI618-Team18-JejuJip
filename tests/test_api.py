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
    assert {"qwen_local", "flux2_klein", "wan_vace_v2v", "wan_vace_i2v"}.issubset(pids)

    # Switching to unavailable stub returns 400
    bad = c.put("/api/providers", json={"slot": "i2v", "provider_id": "ltx25_local"})
    assert bad.status_code == 400

    # Switching to mock succeeds
    ok = c.put("/api/providers", json={"slot": "i2v", "provider_id": "mock"})
    assert ok.status_code == 200
    assert ok.json()["active"] is True
