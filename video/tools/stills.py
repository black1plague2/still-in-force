"""Pictures of the film at given seconds, without rendering it. Usage: python video/tools/stills.py out.jpg 1.5 4 ...   (no times: every 4 seconds)"""
import os
import subprocess
import sys
import tempfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

HERE = Path(__file__).parents[1]


class Files(SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):       # a film can only be wound to a second if the server gives parts of a file
        path, want = Path(self.translate_path(self.path)), self.headers.get("Range")
        if not want or not path.is_file():
            return super().do_GET()
        size = path.stat().st_size
        a, b = want.split("=")[1].split("-")
        a, b = int(a), min(int(b) if b else size - 1, size - 1)
        self.send_response(206)
        for k, v in (("Content-Type", self.guess_type(str(path))), ("Accept-Ranges", "bytes"), ("Content-Range", f"bytes {a}-{b}/{size}"), ("Content-Length", str(b - a + 1))):
            self.send_header(k, v)
        self.end_headers()
        with path.open("rb") as f:
            f.seek(a)
            try:
                self.wfile.write(f.read(b - a + 1))
            except OSError:
                pass


GO = """async (t) => { window.__timelines.main.time(t); const wait = [];
  for (const v of document.querySelectorAll('video')) { const a = +v.dataset.start, d = +v.dataset.duration, on = t >= a && t < a + d; v.style.visibility = on ? 'visible' : 'hidden';
    if (on) wait.push(new Promise(r => { const m = +v.dataset.mediaStart + (t - a) * +v.dataset.playbackRate, go = () => { v.onseeked = r; v.currentTime = m; }; v.readyState ? go() : (v.onloadedmetadata = go, v.load()); setTimeout(r, 5000); })); }
  await Promise.all(wait); await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); }"""

if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Files, directory=str(HERE)))
    Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as p, tempfile.TemporaryDirectory() as tmp:
        b = p.chromium.launch(channel="msedge", headless=True)
        page = b.new_page(viewport={"width": 1920, "height": 1080})
        page.on("pageerror", lambda e: print("error:", e))
        page.goto(f"http://127.0.0.1:{server.server_port}/index.html")
        page.wait_for_function("!!(window.__timelines && window.__timelines.main)", timeout=40000, polling=300)
        times = [float(x) for x in sys.argv[2:]] or [2 + 4 * i for i in range(int(page.evaluate("D.total") // 4))]
        for i, t in enumerate(times):
            page.evaluate(GO, t)
            page.screenshot(path=f"{tmp}/{i:03}.jpg", type="jpeg", quality=88)
        wide = 3 if len(times) > 2 else 1
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"{tmp}/%03d.jpg", "-vf", f"scale={640 if wide == 3 else 1280}:-1,tile={wide}x{-(-len(times) // wide)}:padding=6", "-frames:v", "1", sys.argv[1]], check=True)
        print(len(times), "stills", times)
        sys.stdout.flush()
        os._exit(0)     # closing the browser hangs on this laptop; ending here closes it too
