import os
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

import base64
import functools
import io
import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT = "/workspace/work/bwcam-repo"
PORT = 8894
BASE = f"http://127.0.0.1:{PORT}/yongwoo-bwcam/"
OUT = "/workspace/artifacts/yw-bwcam"


class Q(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Q, directory=ROOT))
threading.Thread(target=srv.serve_forever, daemon=True).start()

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
    pg = ctx.new_page()
    pg.goto(BASE)
    pg.wait_for_timeout(1200)
    pg.evaluate("""async () => {
      const img = new Image();
      img.src = 'test/sample-portrait.jpg';
      await img.decode();
      window.__sample = img;
      window.__dev = document.createElement('canvas');
    }""")
    pg.wait_for_function("window.__sample && window.__sample.naturalWidth > 0")
    ids = pg.evaluate("YWBW.films.map(f=>f.id)")
    urls = {}
    for fid in ids:
        data = pg.evaluate("""(fid) => {
          const src = window.__sample;
          const maxW = 760;
          const s = Math.min(1, maxW / src.naturalWidth);
          const cv = document.createElement('canvas');
          cv.width = Math.round(src.naturalWidth * s);
          cv.height = Math.round(src.naturalHeight * s);
          const c2 = cv.getContext('2d');
          c2.drawImage(src, 0, 0, cv.width, cv.height);
          const out = YWBW.developSource(cv, fid, {aspect: null, mirror: false, stamp: false, maxEdge: 760});
          return out.toDataURL('image/png');
        }""", fid)
        urls[fid] = data
    b.close()

names = {
    "trix400": "Tri-X 400", "hp5": "Ilford HP5 Plus", "tmax100": "T-Max 100", "neopan400": "Neopan 400",
    "apx100": "Agfa APX 100", "noir90": "90s Noir (+2)", "newsprint": "80s Newsprint", "ortho80": "Ortho 80s",
    "warmsilver": "Warm Silver 90s", "snap90": "90s Snap B&W", "portraitSoft": "Portrait Soft",
    "studioClassic": "Studio Classic", "portraitDeep": "Portrait Deep",
}

tiles = []
for fid in ids:
    raw = base64.b64decode(urls[fid].split(",")[1])
    im = Image.open(io.BytesIO(raw)).convert("RGB")
    im.thumbnail((360, 240))
    tiles.append((fid, im))

cols, rows = 4, 4
cw, ch = 380, 300
sheet = Image.new("RGB", (cols * cw + 20, rows * ch + 20), (18, 18, 20))
d = ImageDraw.Draw(sheet)
for i, (fid, im) in enumerate(tiles):
    cx = 10 + (i % cols) * cw
    cy = 10 + (i // cols) * ch
    sheet.paste(im, (cx, cy))
    d.text((cx + 4, cy + im.height + 6), names.get(fid, fid), fill=(235, 232, 225))
sheet.save(OUT + "/filters-contact-sheet.jpg", quality=90)
print("saved", OUT + "/filters-contact-sheet.jpg", sheet.size)
