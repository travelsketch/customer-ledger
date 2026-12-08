"""오프라인 재시작 확인 (실서버) — 서비스 워커가 새 버전을 캐시하는지."""
import os
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")
from playwright.sync_api import sync_playwright
BASE = "https://travelsketch.github.io/customer-ledger/yongwoo-bwcam/"
OUT = "/workspace/artifacts/yw-bwcam"
with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
                                "--autoplay-policy=no-user-gesture-required"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera"])
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE); pg.wait_for_timeout(4000)
    print("controlled", pg.evaluate("!!navigator.serviceWorker.controller"))
    pg.wait_for_timeout(1200)
    ctx.set_offline(True)
    pg.reload(wait_until="domcontentloaded", timeout=25000)
    pg.wait_for_timeout(2000)
    print("offline title", pg.title(), "ready", pg.evaluate("document.body.dataset.ready||''"),
          "films", pg.evaluate("window.YWBW?YWBW.films.length:0"))
    pg.screenshot(path=OUT + "/live-v110-09-offline.png")
    print("errors", errs)
    ctx.set_offline(False)
    ctx.close(); b.close()
