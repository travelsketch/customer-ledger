import os
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

import functools
import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

ROOT = "/workspace/work/bwcam-repo"
PORT = 8899
BASE = f"http://127.0.0.1:{PORT}/yongwoo-bwcam/"
OUT = "/workspace/artifacts/yw-bwcam"
os.makedirs(OUT, exist_ok=True)

REPORT = {"films": {}, "aspects": [], "checks": {}, "errors": []}


class Q(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Q, directory=ROOT))
    threading.Thread(target=srv.serve_forever, daemon=True).start()


def canvas_pixels(page, x0, y0, x1, y1):
    return page.evaluate("""([x0,y0,x1,y1])=>{
      const cv=document.getElementById('previewCanvas');
      const ctx=cv.getContext('2d');
      const x=Math.floor(cv.width*x0), y=Math.floor(cv.height*y0);
      const w=Math.floor(cv.width*(x1-x0)), h=Math.floor(cv.height*(y1-y0));
      const d=ctx.getImageData(x,y,w,h).data;
      let orange=0, sum=0, n=0;
      for(let i=0;i<d.length;i+=4){
        const r=d[i],g=d[i+1],b=d[i+2];
        sum+=r; n++;
        if(r>150 && g>70 && g<210 && b<110 && r-b>60) orange++;
      }
      return {orange, mean:sum/n, total:n};
    }""", [x0, y0, x1, y1])


def main():
    serve()
    with sync_playwright() as p:
        browser = p.chromium.launch(args=[
            "--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream",
            "--autoplay-policy=no-user-gesture-required",
        ])
        ctx = browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=2,
            permissions=["camera"],
            has_touch=True,
            accept_downloads=True,
            service_workers="block",
        )
        page = ctx.new_page()
        errors = []
        page.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))

        page.goto(BASE, wait_until="load")
        page.wait_for_timeout(2200)
        REPORT["checks"]["ready"] = page.evaluate("document.body.dataset.ready") == "1"
        REPORT["checks"]["camera"] = page.evaluate("window.YWBW.ready()")
        REPORT["checks"]["cameraDevices"] = page.evaluate("""()=>{
          const s = YWBW.state;
          return s.deviceId ? 1 : 0;
        }""")
        REPORT["checks"]["initialState"] = page.evaluate("window.YWBW.state")
        page.screenshot(path=OUT + "/01-mobile-viewfinder.png")

        # 13종 필터 — UI 클릭으로 하나, 나머지는 API
        films = page.evaluate("window.YWBW.films.map(f=>f.id)")
        REPORT["checks"]["filmCount"] = len(films)
        page.click('.filmstrip .fchip[data-id="hp5"]')
        page.wait_for_timeout(260)
        REPORT["checks"]["clickSelectFilm"] = page.evaluate("window.YWBW.state.film")
        for i, fid in enumerate(films):
            page.evaluate("id=>window.YWBW.selectFilm(id)", fid)
            page.wait_for_timeout(180)
            st = page.evaluate("window.YWBW.stats()")
            REPORT["films"][fid] = st
        page.evaluate("window.YWBW.selectFilm('trix400')")
        page.wait_for_timeout(200)

        # 화면비 4종
        for ar in [1.5, 1.33333, 1.0, 1.77778]:
            page.evaluate("a=>window.YWBW.setAspect(a)", ar)
            page.wait_for_timeout(220)
            st = page.evaluate("window.YWBW.stats()")
            ov = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            fr = page.evaluate("()=>{const r=document.getElementById('vfFrame').getBoundingClientRect();return [Math.round(r.width),Math.round(r.height)]}")
            REPORT["aspects"].append({"aspect": ar, "canvas": [st["w"], st["h"]], "ratio": round(st["w"] / st["h"], 3), "frame": fr, "overflow": ov})
        page.evaluate("a=>window.YWBW.setAspect(a)", 1.5)
        page.wait_for_timeout(200)

        # 격자·프리즘 토글
        page.click("#qPrism")
        page.wait_for_timeout(120)
        REPORT["checks"]["prismOn"] = page.evaluate("document.getElementById('prism').classList.contains('on')")
        page.screenshot(path=OUT + "/02-mobile-prism-grid.png")
        page.click("#qPrism")
        page.wait_for_timeout(100)

        # 데이트 스탬프 — 우측 하단 주황 픽셀
        before = canvas_pixels(page, 0.55, 0.80, 1.0, 1.0)
        page.click("#qStamp")
        page.wait_for_timeout(260)
        after = canvas_pixels(page, 0.55, 0.80, 1.0, 1.0)
        REPORT["checks"]["stamp"] = {"beforeOrange": before["orange"], "afterOrange": after["orange"], "state": page.evaluate("window.YWBW.state.stamp")}

        # 필름 라이브러리 시트 (인물 필터 보이게 스크롤)
        page.click("#btnSettings")
        page.wait_for_timeout(150)
        page.click("#sheetSettings .x")
        page.wait_for_timeout(100)
        page.evaluate("window.YWBW.openSheet('sheetFilm')")
        page.wait_for_timeout(300)
        page.evaluate("""()=>{const el=document.querySelector('#libSheet .fcard[data-id=\"portraitSoft\"]'); if(el) el.scrollIntoView({block:'center'});}""")
        page.wait_for_timeout(300)
        page.screenshot(path=OUT + "/03-film-library.png")
        page.evaluate("window.YWBW.closeSheet('sheetFilm')")
        page.wait_for_timeout(150)

        # 촬영 → 필름 롤
        page.click("#btnShutter")
        page.wait_for_function("window.YWBW.getRoll().length >= 1", timeout=20000)
        page.wait_for_timeout(900)
        roll = page.evaluate("window.YWBW.getRoll()")
        REPORT["checks"]["capture"] = {"count": len(roll), "meta": roll[0] if roll else None}
        page.screenshot(path=OUT + "/04-mobile-after-capture.png")

        # 필름 롤 시트
        page.click("#btnRoll")
        page.wait_for_timeout(700)
        page.screenshot(path=OUT + "/05-film-roll.png")

        # 큰 보기 + 원본 비교 + 저장(다운로드)
        page.click("#rollGrid .shot")
        page.wait_for_timeout(700)
        page.screenshot(path=OUT + "/06-viewer.png")
        page.click("#vwCompare")
        page.wait_for_timeout(400)
        REPORT["checks"]["compare"] = page.evaluate("!document.getElementById('vwOrig').hidden")
        page.screenshot(path=OUT + "/07-viewer-compare-original.png")
        page.click("#vwCompare")
        page.wait_for_timeout(200)
        with page.expect_download() as dl:
            page.click("#vwSave")
        d = dl.value
        cap_path = OUT + "/capture-developed.jpg"
        d.save_as(cap_path)
        REPORT["checks"]["download"] = {"name": d.suggested_filename, "path": cap_path, "size": os.path.getsize(cap_path)}
        page.click("#vwClose")
        page.wait_for_timeout(200)
        page.evaluate("window.YWBW.closeSheet('sheetRoll')")
        page.wait_for_timeout(150)

        # 현상실 — 샘플 사진 불러오기
        page.evaluate("window.YWBW.openSheet('sheetDevelop')")
        page.wait_for_timeout(200)
        page.set_input_files("#fileInput", OUT + "/sample-portrait.jpg")
        page.wait_for_timeout(1200)
        REPORT["checks"]["devLoaded"] = page.evaluate("!document.getElementById('devEmpty').offsetParent")
        page.evaluate("window.YWBW.selectFilm('portraitSoft')")
        page.wait_for_timeout(500)
        page.screenshot(path=OUT + "/08-develop-room.png")
        page.click("#devApply")
        page.wait_for_function("window.YWBW.getRoll().length >= 2", timeout=30000)
        page.wait_for_timeout(1200)
        REPORT["checks"]["developRollCount"] = len(page.evaluate("window.YWBW.getRoll()"))
        page.screenshot(path=OUT + "/09-developed-result.png")
        with page.expect_download() as dl2:
            page.click("#vwSave")
        d2 = dl2.value
        dev_path = OUT + "/import-developed.jpg"
        d2.save_as(dev_path)
        REPORT["checks"]["developDownload"] = {"name": d2.suggested_filename, "size": os.path.getsize(dev_path)}
        page.click("#vwClose")
        page.wait_for_timeout(200)
        page.evaluate("window.YWBW.closeSheet('sheetDevelop')")

        # 콘솔 오류
        REPORT["errors"] = errors
        REPORT["checks"]["overflowMobile"] = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")

        # PC 화면
        ctx2 = browser.new_context(
            viewport={"width": 1280, "height": 800},
            device_scale_factor=1,
            permissions=["camera"],
            service_workers="block",
        )
        p2 = ctx2.new_page()
        perrs = []
        p2.on("pageerror", lambda e: perrs.append(str(e)))
        p2.on("console", lambda m: perrs.append("console:" + m.text) if m.type == "error" else None)
        p2.goto(BASE, wait_until="load")
        p2.wait_for_timeout(2200)
        p2.screenshot(path=OUT + "/10-pc.png", full_page=False)
        REPORT["checks"]["overflowPC"] = p2.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        REPORT["checks"]["pcFilmsVisible"] = p2.evaluate("document.querySelectorAll('#libDesktop .fcard').length")
        REPORT["checks"]["pcErrors"] = perrs
        ctx2.close()

        # 오프라인 서비스 워커
        ctx3 = browser.new_context(viewport={"width": 390, "height": 844}, permissions=["camera"])
        p3 = ctx3.new_page()
        p3.goto(BASE, wait_until="load")
        p3.wait_for_timeout(2500)
        sw_ok = p3.evaluate("navigator.serviceWorker.controller ? true : false")
        if not sw_ok:
            p3.wait_for_timeout(2000)
            p3.reload(wait_until="load")
            p3.wait_for_timeout(1500)
            sw_ok = p3.evaluate("navigator.serviceWorker.controller ? true : false")
        REPORT["checks"]["swControlled"] = sw_ok
        ctx3.set_offline(True)
        try:
            p3.reload(wait_until="domcontentloaded", timeout=15000)
        except Exception as e:
            REPORT["errors"].append("offline reload: " + str(e)[:120])
        p3.wait_for_timeout(1500)
        REPORT["checks"]["offlineTitle"] = p3.title()
        REPORT["checks"]["offlineReady"] = p3.evaluate("document.body.dataset.ready || ''")
        report = OUT + "/offline-offline.png"
        p3.screenshot(path=report)
        ctx3.close()

        browser.close()

    with open(OUT + "/report.json", "w") as f:
        json.dump(REPORT, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in REPORT.items() if k != "films"}, ensure_ascii=False, indent=2)[:4000])
    print("film means:", {k: round(v["mean"], 1) for k, v in REPORT["films"].items()})


if __name__ == "__main__":
    main()
