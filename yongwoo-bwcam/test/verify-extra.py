import os
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

import base64
import functools
import io
import json
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from PIL import Image, ImageStat
from playwright.sync_api import sync_playwright

ROOT = "/workspace/work/bwcam-repo"
PORT = 8893
BASE = f"http://127.0.0.1:{PORT}/yongwoo-bwcam/"
OUT = "/workspace/artifacts/yw-bwcam"
REPORT = {"films": [], "checks": {}, "errors": []}


class Q(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Q, directory=ROOT))
threading.Thread(target=srv.serve_forever, daemon=True).start()

with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera"], service_workers="block",
                        accept_downloads=True)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
    pg.goto(BASE)
    pg.wait_for_timeout(1800)
    pg.evaluate("""async () => {
      const img = new Image(); img.src='test/sample-portrait.jpg'; await img.decode();
      const cv=document.createElement('canvas'); cv.width=1200; cv.height=800;
      cv.getContext('2d').drawImage(img,0,0,1200,800);
      window.__small = cv;
    }""")

    ids = pg.evaluate("YWBW.films.map(f=>[f.id,f.name])")
    prev_mean = None
    for fid, name in ids:
        data = pg.evaluate("""([fid])=>{
          const t0=performance.now();
          const out=YWBW.developSource(window.__small, fid, {aspect:null, mirror:false, stamp:false, maxEdge:1200});
          return {url: out.toDataURL('image/jpeg', 0.95), ms: performance.now()-t0, w: out.width, h: out.height};
        }""", [fid])
        raw = base64.b64decode(data["url"].split(",")[1])
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        st = ImageStat.Stat(im)
        # 채도(회색도) — RGB 최대·최소 차이 평균
        px = list(im.resize((160, 107)).getdata())
        dev = sum(max(c) - min(c) for c in px) / len(px)
        mean = sum(sum(c) / 3 for c in px) / len(px)
        REPORT["films"].append({"id": fid, "name": name, "w": data["w"], "h": data["h"], "ms": round(data["ms"], 1),
                                "mean": round(mean, 1), "stddev": round(st.stddev[0], 1), "rgbDeviation": round(dev, 1)})
        if fid == "trix400":
            im.save(OUT + "/filter-trix400.jpg", quality=92)
        if fid == "portraitSoft":
            im.save(OUT + "/filter-portraitsoft.jpg", quality=92)

    # 풀해상도(6000×4000 → 4096 장변) 처리 시간·크기
    big = pg.evaluate("""()=>{
      const img=window.__small;
      const cv=document.createElement('canvas'); cv.width=6000; cv.height=4000;
      const c=cv.getContext('2d'); c.imageSmoothingQuality='high'; c.drawImage(img,0,0,6000,4000);
      const t0=performance.now();
      const out=YWBW.developSource(cv,'trix400',{aspect:1.5, mirror:false, stamp:true, maxEdge:4096});
      const ms=performance.now()-t0;
      const url=out.toDataURL('image/jpeg',0.95);
      return {ms, w:out.width, h:out.height, bytes: Math.round(url.length*0.75)};
    }""")
    REPORT["checks"]["bigDevelop"] = big

    # 타이머 3초
    pg.evaluate("YWBW.setTimer(3)")
    n0 = len(pg.evaluate("YWBW.getRoll()"))
    t0 = time.time()
    pg.click("#btnShutter")
    pg.wait_for_function(f"window.YWBW.getRoll().length >= {n0+1}", timeout=25000)
    REPORT["checks"]["timer3"] = {"elapsed": round(time.time() - t0, 2), "roll": len(pg.evaluate("YWBW.getRoll()"))}
    pg.evaluate("YWBW.setTimer(0)")

    # ImageCapture 미지원 폴백
    pg.evaluate("YWBW.dropImageCapture()")
    n1 = len(pg.evaluate("YWBW.getRoll()"))
    pg.click("#btnShutter")
    pg.wait_for_function(f"window.YWBW.getRoll().length >= {n1+1}", timeout=25000)
    pg.wait_for_timeout(600)
    fb = pg.evaluate("YWBW.getRoll()[0]")
    REPORT["checks"]["fallbackCapture"] = {"from": fb["from"], "w": fb["w"], "h": fb["h"]}

    # 소프트웨어 밝기
    before = pg.evaluate("YWBW.stats().mean")
    pg.eval_on_selector("#rngBright", "el=>{el.value=35; el.dispatchEvent(new Event('input'));}")
    pg.wait_for_timeout(400)
    after = pg.evaluate("YWBW.stats().mean")
    pg.eval_on_selector("#rngBright", "el=>{el.value=0; el.dispatchEvent(new Event('input'));}")
    pg.wait_for_timeout(300)
    REPORT["checks"]["brightness"] = {"before": round(before, 1), "after": round(after, 1)}

    # 토치 미지원 안내
    REPORT["checks"]["torch"] = {"disabled": pg.evaluate("document.getElementById('qFlash').disabled"),
                                 "aria": pg.evaluate("document.getElementById('qFlash').getAttribute('aria-disabled')")}

    # 삭제(2단계 확인)
    pg.evaluate("YWBW.openSheet('sheetRoll')")
    pg.wait_for_timeout(600)
    pg.click("#rollGrid .shot")
    pg.wait_for_timeout(700)
    cnt0 = len(pg.evaluate("YWBW.getRoll()"))
    pg.click("#vwDelete")
    pg.wait_for_timeout(200)
    armed = pg.evaluate("document.getElementById('vwDelete').classList.contains('confirm')")
    pg.click("#vwDelete")
    pg.wait_for_timeout(900)
    cnt1 = len(pg.evaluate("YWBW.getRoll()"))
    REPORT["checks"]["delete"] = {"before": cnt0, "armed": armed, "after": cnt1}

    REPORT["checks"]["shareApi"] = pg.evaluate("!!navigator.share")
    REPORT["errors"] = errs

    # 설정 시트 스크린샷(모바일)
    pg.evaluate("YWBW.closeSheet('sheetRoll')")
    pg.wait_for_timeout(200)
    pg.evaluate("YWBW.openSheet('sheetSettings')")
    pg.wait_for_timeout(400)
    pg.screenshot(path=OUT + "/12-mobile-settings.png")
    pg.evaluate("YWBW.closeSheet('sheetSettings')")
    pg.wait_for_timeout(150)

    # 인물 필터 3종 뷰파인더 스크린샷
    pg.evaluate("YWBW.selectFilm('portraitSoft')")
    pg.wait_for_timeout(700)
    pg.screenshot(path=OUT + "/13-portrait-filter.png")
    b.close()

with open(OUT + "/report-extra.json", "w") as f:
    json.dump(REPORT, f, ensure_ascii=False, indent=2)
print(json.dumps(REPORT["checks"], ensure_ascii=False, indent=2))
print("films:", [(f["id"], f["mean"], f["rgbDeviation"], f["ms"]) for f in REPORT["films"]])
print("errors:", REPORT["errors"])
