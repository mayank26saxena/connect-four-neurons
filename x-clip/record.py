"""Record the X clips: step each clip page frame by frame in Chrome, then encode to MP4 with ./encode (Swift).

Run from this folder:
    swiftc -O encode.swift -o encode
    uv run --python 3.11 --with playwright==1.55.0 python record.py [clip ...]
Clips: connect4 (default). Output: out/<clip>.mp4 and out/<clip>-poster.png.
Uses the installed Google Chrome (channel="chrome"); no browser download.
"""
import shutil
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
FPS, SCALE = 30, 1.5  # 1280x720 CSS px -> 1920x1080 video
CLIPS = ["connect4"]


def record(page, name):
    page.goto((HERE / f"{name}.html").as_uri())
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(300)
    dur = page.evaluate("CLIP.duration")
    frames = HERE / "frames" / name
    shutil.rmtree(frames, ignore_errors=True)
    frames.mkdir(parents=True)
    n = round(dur * FPS)
    for i in range(n):
        page.evaluate(f"CLIP.render({i / FPS})")
        page.screenshot(path=frames / f"{i:05d}.png")
    out = HERE / "out"
    out.mkdir(exist_ok=True)
    shutil.copy(frames / f"{round(n * 0.92):05d}.png", out / f"{name}-poster.png")
    subprocess.run([str(HERE / "encode"), str(frames), str(FPS), str(out / f"{name}.mp4")], check=True)


if __name__ == "__main__":
    names = sys.argv[1:] or CLIPS
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=SCALE).new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        for name in names:
            record(page, name)
        browser.close()
        if errors:
            sys.exit("page errors: " + "; ".join(errors))
