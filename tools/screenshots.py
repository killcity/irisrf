"""Screenshots of the web page for the README, from demo mode (made-up data): docs/images/screenshots/*.png

usage: python tools/screenshots.py [CHROME]     (needs Google Chrome or Chromium; default: the macOS app path)
"""
import os
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "docs", "images", "screenshots")
CHROME = sys.argv[1] if len(sys.argv) > 1 else "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = 8097
SHOTS = [  # name, tab, (width, height), dark
    ("phone-live-dark", "live", (500, 1000), True), ("phone-live-light", "live", (500, 1000), False),
    ("phone-stats-dark", "stats", (500, 1000), True), ("phone-stats-light", "stats", (500, 1000), False),
    ("phone-repeater-dark", "repeater", (500, 1000), True), ("phone-sounds-dark", "sounds", (500, 1000), True),
    ("phone-announce-dark", "announce", (500, 1000), True), ("phone-settings-dark", "settings", (500, 1000), True),
    ("desktop-live-dark", "live", (1280, 900), True), ("desktop-jamming-dark", "stats?st=jamming", (1280, 900), True), ("desktop-plugins-dark", "plugins", (1280, 800), True), ("desktop-stats-dark", "stats", (1280, 1500), True),
    ("desktop-settings-dark", "settings", (1280, 1300), True),
    ("desktop-repeater-dark", "repeater", (1280, 900), True), ("desktop-announce-dark", "announce", (1280, 900), True),
]


def main():
    from irisrf import demo, web
    web.start(demo.DemoApi(demo.DemoSource()), "127.0.0.1", PORT, "demo")
    threading.Event().wait(0.5)
    os.makedirs(OUT, exist_ok=True)
    for name, tab, (w, h), dark in SHOTS:
        path = os.path.join(OUT, name + ".png")
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={w},{h}",
                        "--force-device-scale-factor=1", "--virtual-time-budget=4000",
                        f"--blink-settings=preferredColorScheme={0 if dark else 1}",
                        *(["--force-dark-mode"] if dark else []), f"--screenshot={path}",
                        f"http://127.0.0.1:{PORT}/" + ("?" + tab.split("?")[1] if "?" in tab else "") + "#" + tab.split("?")[0]], check=True, capture_output=True, timeout=60)
        print("wrote", os.path.relpath(path, ROOT))
        time.sleep(0.2)


if __name__ == "__main__":
    main()
