"""19종 필터 대조 시트 — 현상 엔진만 따로 돌려 PNG로 저장합니다(테스트 전용)."""
import os, sys, time, json, base64, io
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

import functools, threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright
from PIL import Image, ImageDraw

ROOT = "/workspace/work/bwcam-repo"
PORT = 8873
OUT = "/workspace/artifacts/yw-bwcam"
os.makedirs(OUT, exist_ok=True)


class Q(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Q, directory=ROOT))
threading.Thread(target=srv.serve_forever, daemon=True).start()

ids = sys.argv[1:] or ['sumiDamo', 'sumiJinmuk', 'sumiBal', 'monoWash', 'paleWash', 'vividWash']
SRC = os.environ.get("SHEET_SRC", "test/sample-scene.jpg")

with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera"], service_workers="block")
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append("c:" + m.text) if m.type == "error" else None)
    pg.goto(f"http://127.0.0.1:{PORT}/yongwoo-bwcam/")
    pg.wait_for_timeout(1500)
    pg.evaluate("""async (src)=>{const img=new Image(); img.src=src; await img.decode();
      const cv=document.createElement('canvas'); cv.width=1500; cv.height=1000;
      cv.getContext('2d').drawImage(img,0,0,1500,1000); window.__scene=cv;}""", SRC)

    tiles, info = [], {}
    for fid in ids:
        d = pg.evaluate("""([fid])=>{const t0=performance.now();
          const out=YWBW.developSource(window.__scene, fid, {aspect:null, mirror:false, stamp:false, maxEdge:1500});
          return {url:out.toDataURL('image/jpeg',0.92), ms:Math.round(performance.now()-t0), w:out.width, h:out.height};}""", [fid])
        info[fid] = {"ms": d["ms"], "w": d["w"], "h": d["h"]}
        im = Image.open(io.BytesIO(base64.b64decode(d["url"].split(",")[1]))).convert("RGB")
        im.save(f"{OUT}/film-{fid}.png")
        tiles.append((fid, im))
    print(json.dumps(info, ensure_ascii=False))
    print("paint", pg.evaluate("()=>YWBW.films.find(f=>f.id==='sumiDamo').paint.toneLo"), "ver", pg.evaluate("()=>YWBW.version"))
    print("fetch", pg.evaluate("()=>fetch('bwcam-app.js').then(r=>r.text()).then(t=>t.includes('3.4')?'new':'old')"))

    cols = 3
    tw, th = 500, 333
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * (th + 24)), (18, 18, 20))
    dr = ImageDraw.Draw(sheet)
    for i, (fid, im) in enumerate(tiles):
        x = (i % cols) * tw
        y = (i // cols) * (th + 24)
        sheet.paste(im.resize((tw, th)), (x, y))
        dr.text((x + 6, y + th + 5), fid, fill=(235, 235, 235))
    name = f"{OUT}/sheet-{int(time.time()*1000)}.png"
    sheet.save(name)
    print("saved", name, "src", SRC)
    print("errs", errs)
    b.close()
