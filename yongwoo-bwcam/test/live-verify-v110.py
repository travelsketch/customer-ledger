"""실서버(GitHub Pages) 검증 — v1.1.0 기능과 스크린샷."""
import os, json, time
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")
from playwright.sync_api import sync_playwright

BASE = "https://travelsketch.github.io/customer-ledger/yongwoo-bwcam/"
OUT = "/workspace/artifacts/yw-bwcam"
Y4M = "/workspace/work/bwcam-repo/yongwoo-bwcam/test/scene.y4m"
R = {"checks": {}, "errors": []}

with sync_playwright() as p:
    b = p.chromium.launch(args=[
        "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
        f"--use-file-for-fake-video-capture={Y4M}", "--autoplay-policy=no-user-gesture-required"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                        permissions=["camera"], accept_downloads=True, has_touch=True)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    pg.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
    pg.goto(BASE, wait_until="load")
    pg.wait_for_timeout(3500)
    R["checks"]["title"] = pg.title()
    R["checks"]["version"] = pg.evaluate("YWBW.version")
    R["checks"]["filmCount"] = pg.evaluate("YWBW.films.length")
    R["checks"]["kinds"] = pg.evaluate("""()=>({sumi:YWBW.films.filter(f=>f.kind==='sumi').length,
      wc:YWBW.films.filter(f=>f.kind==='watercolor').length})""")
    R["checks"]["camera"] = pg.evaluate("YWBW.ready()")
    R["checks"]["facing"] = pg.evaluate("YWBW.state.facing")
    R["checks"]["hud"] = {"film": pg.inner_text("#hudFilm"), "iso": pg.inner_text("#hudIso"),
                          "wb": pg.inner_text("#hudWb"), "lens": pg.inner_text("#hudLens"),
                          "zoom": pg.inner_text("#hudZoomTx")}
    R["checks"]["overflow"] = pg.evaluate("document.documentElement.scrollWidth-document.documentElement.clientWidth")
    pg.screenshot(path=OUT + "/live-v110-01-back.png")

    pg.click("#btnSwap")
    pg.wait_for_timeout(2000)
    R["checks"]["swap"] = {"facing": pg.evaluate("YWBW.state.facing"), "label": pg.inner_text("#lensLabel"),
                           "hudLens": pg.inner_text("#hudLens"), "mirrorOn": pg.evaluate("YWBW.mirrorOn()")}
    pg.screenshot(path=OUT + "/live-v110-02-front.png")
    pg.click("#btnSwap")
    pg.wait_for_timeout(1500)

    # ISO / WB / ZOOM 실서버 동작
    pg.evaluate("YWBW.setIso(1600)")
    pg.wait_for_timeout(800)
    iso_mean = pg.evaluate("YWBW.stats().mean")
    R["checks"]["iso1600"] = {"mean": round(iso_mean, 1), "hud": pg.inner_text("#hudIso")}
    pg.screenshot(path=OUT + "/live-v110-03-iso1600.png")
    pg.evaluate("YWBW.setIso('auto')")
    pg.evaluate("YWBW.setWb('tungsten')")
    pg.wait_for_timeout(700)
    R["checks"]["wb"] = {"hud": pg.inner_text("#hudWb"), "dk": pg.inner_text("#dkWbTx"),
                         "mean": round(pg.evaluate("YWBW.stats().mean"), 1)}
    pg.evaluate("YWBW.setWb('awb')")
    pg.evaluate("YWBW.setZoom(2)")
    pg.wait_for_timeout(800)
    R["checks"]["zoom2"] = {"state": pg.evaluate("YWBW.state.zoom"), "hud": pg.inner_text("#hudZoomTx")}
    pg.screenshot(path=OUT + "/live-v110-04-zoom2.png")

    # 수묵·수채화 실서버 렌더 + 촬영
    for fid, shot in (("sumiDamo", "live-v110-05-sumi"), ("vividWash", "live-v110-06-wc")):
        pg.evaluate("YWBW.setZoom(1)")
        pg.evaluate("id=>YWBW.selectFilm(id)", fid)
        pg.wait_for_timeout(900)
        pg.screenshot(path=f"{OUT}/{shot}.png")
        st = pg.evaluate("YWBW.stats()")
        R["checks"]["preview_" + fid] = {"mean": round(st["mean"], 1), "paintMs": round(st["paintMs"], 1)}
        n0 = pg.evaluate("YWBW.getRoll().length")
        pg.evaluate("YWBW.capture()")
        pg.wait_for_function(f"YWBW.getRoll().length>{n0}", timeout=60000)
        pg.wait_for_timeout(400)
        rec = pg.evaluate("YWBW.getRoll()[0]")
        R["checks"]["capture_" + fid] = {"film": rec["filmId"], "w": rec["w"], "h": rec["h"], "bytes": rec["bytes"]}

    # 라이브러리 배지
    pg.evaluate("YWBW.openSheet('sheetFilm')")
    pg.wait_for_timeout(600)
    R["checks"]["library"] = pg.evaluate("""()=>({cards:document.querySelectorAll('#libSheet .fcard').length,
      sumi:document.querySelectorAll('#libSheet .badge-p.sumi').length,
      wc:document.querySelectorAll('#libSheet .badge-p.wc').length})""")
    pg.screenshot(path=OUT + "/live-v110-07-library.png")
    pg.evaluate("YWBW.closeSheet('sheetFilm')")

    # 서비스 워커가 새 버전을 받는지
    R["checks"]["sw"] = pg.evaluate("navigator.serviceWorker.getRegistrations().then(r=>r.length)")
    pg.wait_for_timeout(1500)
    R["checks"]["swController"] = pg.evaluate("!!navigator.serviceWorker.controller")
    R["checks"]["errors"] = errs
    ctx.close()

    ctx2 = b.new_context(viewport={"width": 1280, "height": 800}, permissions=["camera"])
    p2 = ctx2.new_page()
    perrs = []
    p2.on("pageerror", lambda e: perrs.append(str(e)))
    p2.on("console", lambda m: perrs.append("console:" + m.text) if m.type == "error" else None)
    p2.goto(BASE)
    p2.wait_for_timeout(2800)
    p2.screenshot(path=OUT + "/live-v110-08-pc.png")
    R["checks"]["pc"] = {"overflow": p2.evaluate("document.documentElement.scrollWidth-document.documentElement.clientWidth"),
                         "errors": perrs}
    ctx2.close()
    b.close()

with open(OUT + "/live-v110-report.json", "w") as f:
    json.dump(R, f, ensure_ascii=False, indent=2)
print(json.dumps(R, ensure_ascii=False, indent=1))
