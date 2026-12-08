import os
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

import functools
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

ROOT = "/workspace/work/bwcam-repo"
PORT = 8892
BASE = f"http://127.0.0.1:{PORT}/yongwoo-bwcam/"
OUT = "/workspace/artifacts/yw-bwcam"
Y4M = ROOT + "/yongwoo-bwcam/test/scene.y4m"


class Q(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Q, directory=ROOT))
threading.Thread(target=srv.serve_forever, daemon=True).start()

ARGS = [
    "--use-fake-device-for-media-stream",
    "--use-fake-ui-for-media-stream",
    f"--use-file-for-fake-video-capture={Y4M}",
    "--autoplay-policy=no-user-gesture-required",
]

with sync_playwright() as p:
    b = p.chromium.launch(args=ARGS)
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                        permissions=["camera"], service_workers="block", accept_downloads=True)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
    pg.goto(BASE)
    pg.wait_for_timeout(2500)
    print("cam", pg.evaluate("YWBW.ready()"), "stats", pg.evaluate("YWBW.stats()"))

    pg.evaluate("YWBW.selectFilm('trix400')")
    pg.wait_for_timeout(900)
    pg.screenshot(path=OUT + "/01-mobile-viewfinder.png")

    # 프리즘 + 스탬프
    pg.click("#qPrism")
    pg.click("#qStamp")
    pg.wait_for_timeout(900)
    pg.screenshot(path=OUT + "/02-mobile-prism-stamp.png")
    pg.click("#qPrism")

    # 촬영 1 (Tri-X, 스탬프)
    pg.click("#btnShutter")
    pg.wait_for_function("YWBW.getRoll().length >= 1", timeout=25000)
    pg.wait_for_timeout(900)

    # 촬영 2 (Noir, 스탬프 끔)
    pg.click("#qStamp")
    pg.evaluate("YWBW.selectFilm('noir90')")
    pg.wait_for_timeout(900)
    pg.screenshot(path=OUT + "/14-noir-viewfinder.png")
    pg.click("#btnShutter")
    pg.wait_for_function("YWBW.getRoll().length >= 2", timeout=25000)
    pg.wait_for_timeout(900)

    # 인물 필터 선택 화면
    pg.evaluate("YWBW.selectFilm('portraitSoft')")
    pg.wait_for_timeout(700)
    pg.screenshot(path=OUT + "/13-portrait-filter.png")

    # 필름 라이브러리
    pg.evaluate("YWBW.openSheet('sheetFilm')")
    pg.wait_for_timeout(500)
    pg.evaluate("""()=>{const el=document.querySelector('#libSheet .fcard[data-id=\"portraitSoft\"]'); if(el) el.scrollIntoView({block:'center'});}""")
    pg.wait_for_timeout(600)
    pg.screenshot(path=OUT + "/03-film-library.png")
    pg.evaluate("YWBW.closeSheet('sheetFilm')")
    pg.wait_for_timeout(250)

    # 필름 롤
    pg.click("#btnRoll")
    pg.wait_for_timeout(900)
    pg.screenshot(path=OUT + "/05-film-roll.png")
    pg.click("#rollGrid .shot")
    pg.wait_for_timeout(800)
    pg.screenshot(path=OUT + "/06-viewer.png")
    pg.click("#vwCompare")
    pg.wait_for_timeout(500)
    pg.screenshot(path=OUT + "/07-viewer-compare-original.png")
    pg.click("#vwCompare")
    pg.click("#vwClose")
    pg.wait_for_timeout(300)
    pg.evaluate("YWBW.closeSheet('sheetRoll')")
    pg.wait_for_timeout(300)

    # 현상실
    pg.evaluate("YWBW.openSheet('sheetDevelop')")
    pg.wait_for_timeout(300)
    pg.set_input_files("#fileInput", OUT + "/sample-scene.jpg")
    pg.wait_for_timeout(1400)
    pg.evaluate("YWBW.selectFilm('warmsilver')")
    pg.wait_for_timeout(800)
    pg.screenshot(path=OUT + "/08-develop-room.png")
    pg.click("#devApply")
    pg.wait_for_function("YWBW.getRoll().length >= 3", timeout=40000)
    pg.wait_for_timeout(1500)
    pg.screenshot(path=OUT + "/09-developed-result.png")
    pg.click("#vwClose")
    pg.wait_for_timeout(300)

    # 설정
    pg.evaluate("YWBW.openSheet('sheetSettings')")
    pg.wait_for_timeout(500)
    pg.screenshot(path=OUT + "/12-mobile-settings.png")
    pg.evaluate("YWBW.closeSheet('sheetSettings')")
    pg.wait_for_timeout(200)

    print("errors", errs)
    print("roll", [(r["filmName"], r["w"], r["h"], r["bytes"]) for r in pg.evaluate("YWBW.getRoll()")])
    ctx.close()

    # PC
    ctx2 = b.new_context(viewport={"width": 1280, "height": 800}, permissions=["camera"], service_workers="block")
    p2 = ctx2.new_page()
    p2.goto(BASE)
    p2.wait_for_timeout(2500)
    p2.screenshot(path=OUT + "/10-pc.png")
    print("pc overflow", p2.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"))
    ctx2.close()
    b.close()
print("done")
