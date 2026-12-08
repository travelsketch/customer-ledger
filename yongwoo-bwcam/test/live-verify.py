import os
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

import json
import time
from playwright.sync_api import sync_playwright

BASE = "https://travelsketch.github.io/customer-ledger/yongwoo-bwcam/"
OUT = "/workspace/artifacts/yw-bwcam"
Y4M = "/workspace/work/bwcam-repo/yongwoo-bwcam/test/scene.y4m"
R = {"checks": {}, "errors": []}

with sync_playwright() as p:
    b = p.chromium.launch(args=[
        "--use-fake-device-for-media-stream",
        "--use-fake-ui-for-media-stream",
        f"--use-file-for-fake-video-capture={Y4M}",
        "--autoplay-policy=no-user-gesture-required",
    ])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                        permissions=["camera"], accept_downloads=True)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    pg.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
    pg.goto(BASE, wait_until="load")
    pg.wait_for_timeout(3000)
    R["checks"]["title"] = pg.title()
    R["checks"]["ready"] = pg.evaluate("document.body.dataset.ready || ''")
    R["checks"]["camera"] = pg.evaluate("YWBW.ready()")
    R["checks"]["filmCount"] = pg.evaluate("YWBW.films.length")
    R["checks"]["manifest"] = pg.evaluate("!!document.querySelector('link[rel=manifest]')")
    R["checks"]["swRegister"] = pg.evaluate("navigator.serviceWorker.getRegistrations().then(r=>r.length)")
    R["checks"]["overflow"] = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    pg.wait_for_timeout(800)
    pg.screenshot(path=OUT + "/live-01-mobile.png")

    # 13종 필터 순환(실서버)
    means = {}
    for fid in pg.evaluate("YWBW.films.map(f=>f.id)"):
        pg.evaluate("id=>YWBW.selectFilm(id)", fid)
        pg.wait_for_timeout(170)
        means[fid] = round(pg.evaluate("YWBW.stats().mean"), 1)
    R["checks"]["filmMeans"] = means

    pg.evaluate("YWBW.selectFilm('portraitSoft')")
    pg.wait_for_timeout(500)
    pg.evaluate("YWBW.openSheet('sheetFilm')")
    pg.wait_for_timeout(400)
    pg.evaluate("""()=>{const el=document.querySelector('#libSheet .fcard[data-id=\"studioClassic\"]'); if(el) el.scrollIntoView({block:'center'});}""")
    pg.wait_for_timeout(600)
    pg.screenshot(path=OUT + "/live-03-library.png")
    pg.evaluate("YWBW.closeSheet('sheetFilm')")
    pg.wait_for_timeout(300)

    # 촬영
    n0 = len(pg.evaluate("YWBW.getRoll()"))
    t0 = time.time()
    pg.click("#btnShutter")
    pg.wait_for_function(f"YWBW.getRoll().length >= {n0+1}", timeout=30000)
    pg.wait_for_timeout(900)
    rec = pg.evaluate("YWBW.getRoll()[0]")
    R["checks"]["capture"] = {"seconds": round(time.time() - t0, 2), "meta": rec}
    pg.screenshot(path=OUT + "/live-04-after-capture.png")

    pg.click("#btnRoll")
    pg.wait_for_timeout(700)
    pg.screenshot(path=OUT + "/live-05-roll.png")
    pg.click("#rollGrid .shot")
    pg.wait_for_timeout(700)
    pg.screenshot(path=OUT + "/live-06-viewer.png")
    pg.click("#vwClose")
    pg.wait_for_timeout(300)
    pg.evaluate("YWBW.closeSheet('sheetRoll')")
    pg.wait_for_timeout(300)

    # 오프라인 재시작
    R["checks"]["swControlled"] = pg.evaluate("!!navigator.serviceWorker.controller")
    ctx.set_offline(True)
    try:
        pg.reload(wait_until="domcontentloaded", timeout=20000)
    except Exception as e:
        errs.append("offline:" + str(e)[:100])
    pg.wait_for_timeout(1500)
    R["checks"]["offlineTitle"] = pg.title()
    R["checks"]["offlineReady"] = pg.evaluate("document.body.dataset.ready || ''")
    pg.screenshot(path=OUT + "/live-07-offline.png")
    ctx.set_offline(False)
    R["errors"] = errs
    ctx.close()

    ctx2 = b.new_context(viewport={"width": 1280, "height": 800}, permissions=["camera"])
    p2 = ctx2.new_page()
    perrs = []
    p2.on("pageerror", lambda e: perrs.append(str(e)))
    p2.goto(BASE)
    p2.wait_for_timeout(2600)
    p2.screenshot(path=OUT + "/live-08-pc.png")
    R["checks"]["pcOverflow"] = p2.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    R["checks"]["pcErrors"] = perrs
    ctx2.close()
    b.close()

with open(OUT + "/live-report.json", "w") as f:
    json.dump(R, f, ensure_ascii=False, indent=2)
print(json.dumps(R, ensure_ascii=False, indent=2)[:3000])
