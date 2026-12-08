"""필터 파라미터 훑어보기 — 한 필름의 paint 값을 바꿔 가며 대조 시트를 만듭니다(테스트 전용).

사용: python3 sweep.py sumiDamo ink 0.7 0.85 1.0
      python3 sweep.py sumiDamo lineWeight 0.4 0.8 1.2
"""
import os, sys, json, base64, io
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")
import functools, threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright
from PIL import Image, ImageDraw

ROOT = "/workspace/work/bwcam-repo"
PORT = 8876
OUT = "/workspace/artifacts/yw-bwcam"


class Q(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Q, directory=ROOT))
threading.Thread(target=srv.serve_forever, daemon=True).start()

fid = sys.argv[1]
param = sys.argv[2]
vals = [float(v) if v.replace('.', '').replace('-', '').isdigit() else v for v in sys.argv[3:]]

with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera"], service_workers="block")
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(f"http://127.0.0.1:{PORT}/yongwoo-bwcam/")
    pg.wait_for_timeout(1200)
    pg.evaluate("""async ()=>{const img=new Image(); img.src='test/sample-scene.jpg'; await img.decode();
      const cv=document.createElement('canvas'); cv.width=1200; cv.height=800;
      cv.getContext('2d').drawImage(img,0,0,1200,800); window.__scene=cv;}""")
    tiles = []
    for v in vals:
        d = pg.evaluate("""([fid,param,v])=>{const f=YWBW.films.find(x=>x.id===fid); f.paint[param]=v;
          const out=YWBW.developSource(window.__scene,fid,{aspect:null});
          return out.toDataURL('image/jpeg',0.9);}""", [fid, param, v])
        tiles.append((f"{param}={v}", Image.open(io.BytesIO(base64.b64decode(d.split(",")[1]))).convert("RGB")))
    cols = min(3, len(tiles))
    tw, th = 480, 320
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * (th + 22)), (18, 18, 20))
    dr = ImageDraw.Draw(sheet)
    for i, (lab, im) in enumerate(tiles):
        x = (i % cols) * tw
        y = (i // cols) * (th + 22)
        sheet.paste(im.resize((tw, th)), (x, y))
        dr.text((x + 6, y + th + 4), lab, fill=(235, 235, 235))
    out = f"{OUT}/sweep-{fid}-{param}.png"
    sheet.save(out)
    print(out, "errs", errs)
    b.close()
