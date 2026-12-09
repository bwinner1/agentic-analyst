"""Capture the demo screenshots and GIF from the real app, driving Microsoft Edge with Playwright.

    pip install playwright            # drives the installed Edge: no browser download
    python docs/demo/capture_demo.py  # add --no-live to skip the one live question (step 5)

It starts the app on a scratch registry (your own registry is not touched), loads the Sensor Hero Case, turns on
Demo replay, asks the hero question and saves into docs/demo/:
    1_sources.png     the five departments loaded as seven sources
    2_answer.png      the verified answer: verdict, summary, next step, chart
    3_proof.png       the proof: every number with its code line or PDF page, quotes, step times
    hero_case.gif     the whole flow, about 30 seconds
    4_dataset.png     the home page (the NotebookLM-style layout): sensor S-402's dataset with its chart
    5_dataset_chat.png  a question asked live in that dataset's chat, with the agents' checked reply
The hero answer is the saved replay of a real verified run (demo/replay_q01), labelled as a replay on the page.
Step 5 asks the configured model one real question (about USD 0.001 with the cloud model).
"""

from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from PIL import Image
from playwright.sync_api import Page, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WIDTH, HEIGHT = 1500, 940
QUESTION = "Supplier says the sensor broke because it was too hot. True?"
CHAT_QUESTION = "What was the peak temperature of sensor S-402, and when?"
LIVE = "--no-live" not in sys.argv


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_app(scratch: Path, port: int) -> subprocess.Popen:
    env = dict(os.environ)
    for name, folder in {"TIMENET_IMPORT_REGISTRY": "registry", "ANALYST_DOCS_DIR": "docs",
                         "ANALYST_RUNS_DIR": "runs", "TIMENET_IMPORT_UPLOADS": "uploads",
                         "TIMENET_IMPORT_LOGS": "logs"}.items():
        env[name] = str(scratch / folder)
    streamlit = Path(sys.executable).with_name("streamlit.exe" if os.name == "nt" else "streamlit")
    process = subprocess.Popen([str(streamlit), "run", str(ROOT / "app" / "Home.py"), "--server.headless", "true",
                                "--server.port", str(port), "--browser.gatherUsageStats", "false"],
                               cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(120):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=1)
            return process
        except OSError:
            time.sleep(0.5)
    process.kill()
    raise RuntimeError("the app did not start")


class Recorder:
    """Viewport frames for the GIF, each held for a given time."""

    def __init__(self, page: Page):
        self.page, self.frames = page, []

    def shot(self, hold: float) -> None:
        handle, name = tempfile.mkstemp(suffix=".png")
        os.close(handle)
        path = Path(name)
        self.page.screenshot(path=str(path))
        self.frames.append((path, hold))

    def save(self, out: Path, width: int = 1000) -> None:
        images, durations = [], []
        for path, hold in self.frames:
            with Image.open(path) as image:
                image = image.convert("RGB")
                image = image.resize((width, round(image.height * width / image.width)), Image.LANCZOS)
                images.append(image.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE))
            durations.append(round(hold * 1000))
            path.unlink(missing_ok=True)
        images[0].save(out, save_all=True, append_images=images[1:], duration=durations, loop=0, optimize=True)


def settle(page: Page, seconds: float = 0.8) -> None:
    """Wait until Streamlit has finished running the script, then a moment for the page to draw."""
    page.wait_for_timeout(300)
    page.locator('[data-testid="stStatusWidget"]').wait_for(state="hidden", timeout=60_000)
    page.wait_for_timeout(seconds * 1000)


def still(page: Page, element, out: Path) -> None:
    """A screenshot of one element in a viewport tall enough that Streamlit's container does not scroll it."""
    page.set_viewport_size({"width": WIDTH, "height": 4000})
    settle(page, 1.0)
    element.screenshot(path=str(out))
    page.set_viewport_size({"width": WIDTH, "height": HEIGHT})
    settle(page, 0.5)


def main() -> None:
    port = free_port()
    with tempfile.TemporaryDirectory() as scratch:
        app = start_app(Path(scratch), port)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(channel="msedge", headless=True)
                page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=1.5)
                rec = Recorder(page)
                page.goto(f"http://127.0.0.1:{port}/Discuss")
                page.get_by_role("button", name="Load Sensor Hero Case").wait_for(timeout=60_000)
                settle(page)
                rec.shot(2.0)

                page.get_by_role("button", name="Load Sensor Hero Case").click()
                page.get_by_text("Active sources (7/7 selected)").wait_for(timeout=120_000)
                settle(page)
                rec.shot(2.5)
                page.screenshot(path=str(HERE / "1_sources.png"))

                page.locator('[data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapsedControl"]') \
                    .first.click()
                page.get_by_text("Demo replay (offline)").scroll_into_view_if_needed()
                page.get_by_text("Demo replay (offline)").click()
                settle(page, 0.5)
                rec.shot(2.0)
                page.locator('[data-testid="stSidebarCollapseButton"] button, '
                             '[data-testid="stSidebarCollapseButton"]').first.click()
                page.wait_for_timeout(600)

                page.get_by_role("button", name=QUESTION).click()
                rec.shot(0.8)
                done = page.get_by_text("Replay of a real, verified run")
                for _ in range(40):                       # the steps appear one by one
                    if done.count():
                        break
                    rec.shot(0.6)
                    page.wait_for_timeout(250)
                done.wait_for(timeout=60_000)
                settle(page)
                done.scroll_into_view_if_needed()
                page.mouse.wheel(0, -120)
                page.wait_for_timeout(400)
                rec.shot(3.5)
                for _ in range(3):                         # read down the answer to the chart
                    page.mouse.wheel(0, 380)
                    page.wait_for_timeout(500)
                    rec.shot(2.2)
                still(page, page.locator('[data-testid="stChatMessage"]').last, HERE / "2_answer.png")

                page.get_by_text("Proof & fact-check").click()
                settle(page, 0.6)
                page.get_by_text("Proof & fact-check").scroll_into_view_if_needed()
                page.wait_for_timeout(400)
                rec.shot(3.5)
                page.mouse.wheel(0, 500)
                page.wait_for_timeout(500)
                rec.shot(3.0)
                proof = page.locator('[data-testid="stExpander"]').filter(has_text="Proof & fact-check").first
                still(page, proof.locator('[data-testid="stTable"]').first, HERE / "3_proof.png")
                rec.save(HERE / "hero_case.gif")

                # the home page: one dataset of the hero case, its chart and its chat
                page.goto(f"http://127.0.0.1:{port}/")
                settle(page, 1.0)
                expand = page.locator('[data-testid="stExpandSidebarButton"]')
                if expand.count() and expand.first.is_visible():      # still collapsed from the Discuss page
                    expand.first.click()
                    page.wait_for_timeout(600)
                # visible=True: each list item also has a hidden copy (its tooltip) that matches the text
                item = page.locator('[data-testid="stSidebar"] button').filter(
                    has_text=re.compile(r"S-?402", re.I), visible=True).first
                item.wait_for(timeout=60_000)
                item.click()
                page.mouse.move(WIDTH - 20, HEIGHT - 20)                 # off the list: no tooltip in the shot
                settle(page, 1.5)
                page.screenshot(path=str(HERE / "4_dataset.png"))
                if LIVE:
                    box = page.get_by_placeholder(re.compile("^Ask about"))
                    box.scroll_into_view_if_needed()
                    box.fill(CHAT_QUESTION)
                    box.press("Enter")
                    page.get_by_text("numbers checked against the computed values").wait_for(timeout=300_000)
                    settle(page, 1.0)
                    still(page, page.locator('[data-testid="stChatMessage"]').last, HERE / "5_dataset_chat.png")
                browser.close()
        finally:
            app.kill()
    names = ["1_sources.png", "2_answer.png", "3_proof.png", "hero_case.gif", "4_dataset.png"]
    for name in names + (["5_dataset_chat.png"] if LIVE else []):
        print(f"wrote {HERE / name} ({(HERE / name).stat().st_size // 1024} KiB)")


if __name__ == "__main__":
    main()
