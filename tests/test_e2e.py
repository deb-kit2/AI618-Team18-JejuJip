"""Playwright Chromium end-to-end test for Interactive Video Studio UI + live FastAPI server."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def live_server(tmp_path_factory):
    port = _free_port()
    data_dir = tmp_path_factory.mktemp("e2e_data")
    env = os.environ.copy()
    env["IVS_DATA_DIR"] = str(data_dir)
    env["IVS_USE_MOCK"] = "1"
    env["PYTHONPATH"] = str(ROOT)

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base_url = f"http://127.0.0.1:{port}"

    import urllib.request

    deadline = time.time() + 15.0
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=1.0) as resp:
                if resp.status == 200:
                    break
        except Exception:
            time.sleep(0.2)
    else:
        proc.terminate()
        raise RuntimeError("Server failed to start")

    yield base_url
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def test_full_studio_e2e(live_server):
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        chrome_path = "/usr/bin/google-chrome"
        launch_kw = {"executable_path": chrome_path} if os.path.exists(chrome_path) else {}
        browser = p.chromium.launch(**launch_kw)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        api_errors: list[str] = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.on("response", lambda r: api_errors.append(f"{r.status} {r.url}") if "/api/" in r.url and r.status >= 400 else None)

        # 1. Boot into default Orvelle project (Mode A Code Sandbox)
        page.goto(live_server, wait_until="networkidle")
        page.wait_for_selector("#projName")
        assert "Orvelle" in page.inner_text("#projName")
        assert page.locator("#aSandbox").is_visible()
        assert page.locator("#leftList .layer").count() == 7

        # 2. Switch to Sun & Character 2D Composer project via Projects modal
        page.click("#openProjects")
        page.wait_for_selector(".proj-card")
        page.locator(".proj-card", has_text="Sun & Character").click()
        page.wait_for_function("document.querySelector('#projName').textContent.includes('Sun')")
        assert page.locator("#aCanvas").is_visible()

        # 2b. Verify timeline trim-handle dragging AND Inspector Start/End inputs actually move start/end timing
        sun_hd_l = page.locator('.bar-hd[data-trim="start"][data-id="sun"]')
        box_l = sun_hd_l.bounding_box()
        assert box_l is not None
        page.mouse.move(box_l["x"] + box_l["width"] / 2, box_l["y"] + box_l["height"] / 2)
        page.mouse.down()
        page.mouse.move(box_l["x"] + 160, box_l["y"] + box_l["height"] / 2, steps=8)
        page.mouse.up()
        page.wait_for_timeout(150)
        start_after_drag = float(page.input_value("#aStart"))
        assert start_after_drag > 0.3, f"Expected start time > 0.3s after dragging left trim handle, got {start_after_drag}"

        page.fill("#aStart", "0.4")
        page.locator("#aStart").dispatch_event("change")
        page.fill("#aEnd", "4.2")
        page.locator("#aEnd").dispatch_event("change")
        assert abs(float(page.input_value("#aStart")) - 0.4) < 0.02
        assert abs(float(page.input_value("#aEnd")) - 4.2) < 0.02

        # 3. Direct manipulation: Elements palette -> add a shape, change preset, run AI Agent bar
        before_layers = page.locator("#leftList .layer").count()
        page.click('.rail-btn[data-rail="elements"]')
        page.locator('[data-add-shape="star"]').click()
        page.click('.rail-btn[data-rail="main"]')
        assert page.locator("#leftList .layer").count() == before_layers + 1

        page.locator('#aPresets .pchip[data-preset="spin"]').click()
        page.fill("#agentInput", "Make it faster and brighter gold")
        page.click("#agentSubmit")
        page.wait_for_timeout(400)

        # Verify edit badge incremented
        assert not page.locator("#editsChip").is_hidden()

        # 4. Trigger REAL Mode A Approve & Render (captures live canvas -> FFmpeg -> V2V render -> MP4 & GIF)
        page.click("#approve")
        page.wait_for_selector("#renderExportRow:not([hidden])", timeout=35000)
        mp4_href = page.get_attribute("#dlMp4", "href")
        gif_href = page.get_attribute("#dlGif", "href")
        assert mp4_href and mp4_href.endswith(".mp4")
        assert gif_href and gif_href.endswith(".gif")

        # 5. Switch to Mode B (Keyframes -> I2V)
        page.click("#tab-keyframes")
        page.wait_for_selector("#bImg")
        assert page.locator("#leftList .frame-it").count() >= 4

        # Select region edit on Frame 3 (which has a pre-selected region) -> queue edit -> Update selected frame
        page.locator('#leftList .frame-it').nth(2).click()
        page.locator('#toolSeg button[data-v="region"]').click()
        page.fill("#bPopIn", "bright red coat")
        page.click("#bPopGo")
        page.wait_for_selector("#bNotes .note")

        old_src = page.get_attribute("#bImg", "src")
        page.click("#bUpdate")
        try:
            page.wait_for_function(
                "(prev) => document.querySelector('#bImg').getAttribute('src') !== prev",
                arg=old_src,
                timeout=15000,
            )
        except Exception:
            toast_txt = page.inner_text("#toast")
            cur_src = page.get_attribute("#bImg", "src")
            raise AssertionError(
                f"bImg src did not change (old={old_src}, cur={cur_src}, toast={toast_txt!r}, "
                f"api_errors={api_errors}, console_errors={console_errors}, page_errors={page_errors})"
            )

        # 6. Open Providers modal & verify all 4 slots render
        page.click("#openProviders")
        page.wait_for_selector(".prov-row")
        assert page.locator(".prov-row").count() >= 4
        page.click("#modalClose")

        browser.close()

    assert not page_errors, f"Uncaught page errors: {page_errors}"
    assert not console_errors, f"Console errors: {console_errors}"


def test_hci_study_mode_e2e(live_server):
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        chrome_path = "/usr/bin/google-chrome"
        launch_kw = {"executable_path": chrome_path} if os.path.exists(chrome_path) else {}
        browser = p.chromium.launch(**launch_kw)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        page.goto(live_server, wait_until="networkidle")
        page.wait_for_selector("#openStudy")

        # 1. Open Study Hub modal & start Baseline T1a trial with render budget = 1
        page.click("#openStudy")
        page.wait_for_selector("#startStudyForm")
        page.fill("#stPart", "P07")
        page.select_option("#stOrder", "AB")
        page.select_option("#stCond", "baseline")
        page.select_option("#stTask", "t1a_sun_arc")
        page.fill("#stBudget", "1")
        page.click("#stStartBtn")

        # 2. Verify Study Banner, Baseline lock, and animated T1 Target Guide overlay
        page.wait_for_selector("#studyBanner:not([hidden])")
        assert "Baseline" in page.inner_text("#sbCondPill")
        assert "P07" in page.inner_text("#sbPart")
        assert "0/1" in page.inner_text("#sbBudget")
        assert page.locator("#baselineLockNotice").is_visible()
        assert page.locator("#aPosX").is_disabled()
        assert page.locator("#aStart").is_disabled()
        assert page.locator("#aEnd").is_disabled()
        assert page.locator("#aOverlay").is_hidden()
        assert page.locator("#aStudyTarget svg").is_visible()

        # 3. Run AI Agent edit in Baseline mode
        page.fill("#agentInput", "Move sun higher and smoother")
        page.click("#agentSubmit")
        page.wait_for_timeout(400)

        # 4. Trigger approved V2V render -> budget hits 1/1
        page.click("#approve")
        try:
            page.wait_for_selector("#renderExportRow:not([hidden])", timeout=55000)
        except Exception:
            raise AssertionError(
                f"Study render timed out: toast={page.inner_text('#toast')!r}, "
                f"hud={page.inner_text('#hudPhase')!r}/{page.inner_text('#hudPct')!r}, "
                f"console_errors={console_errors}, page_errors={page_errors}"
            )
        assert "1/1" in page.inner_text("#sbBudget")

        # 5. Render budget gate blocks a second render
        page.click("#renderAgain")
        page.wait_for_timeout(250)
        assert "budget" in page.inner_text("#toast").lower()

        # 6. Finish trial & submit NASA-TLX + CSI + SUS + Debrief survey
        page.click("#sbFinishBtn")
        page.wait_for_selector("#studySurveyForm")
        assert page.locator(".fid-summary").is_visible()
        page.fill("#debriefNotes", "Prompting arc coordinates took multiple guesses.")
        page.click("#surveySubmitBtn")

        # 7. Sessions & Export tab opens with logged row & CSV links; study banner closes cleanly
        page.wait_for_selector(".trial-table")
        table_txt = page.inner_text(".trial-table")
        assert "P07" in table_txt and "baseline" in table_txt and "1/1" in table_txt
        assert page.locator('a[href="/api/study/export.csv"]').is_visible()
        assert page.locator('a[href="/api/study/events.csv"]').is_visible()
        page.click("#modalClose")
        assert page.locator("#studyBanner").is_hidden()

        browser.close()

    assert not page_errors, f"Uncaught page errors: {page_errors}"
    assert not console_errors, f"Console errors: {console_errors}"
