"""실서버(GitHub Pages) 검증 — https://travelsketch.github.io/customer-ledger/yongwoo-landcam/"""
import json
import os
import urllib.request

from playwright.sync_api import sync_playwright

_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ.get("LD_LIBRARY_PATH", "") if os.environ.get("LD_LIBRARY_PATH") else "")

BASE = "https://travelsketch.github.io/customer-ledger/yongwoo-landcam/"
APP = "/workspace/work/landcam-repo/yongwoo-landcam"
OUT = "/workspace/work/landcam-repo/artifacts/yw-landcam"
REPORT = {"http": {}, "checks": {}, "errors": []}

URLS = {
    "index": BASE,
    "app.js": BASE + "landcam-app.js",
    "filters.js": BASE + "landcam-filters.js",
    "css": BASE + "landcam.css",
    "manifest": BASE + "manifest.webmanifest",
    "sw": BASE + "sw.js",
    "icon192": BASE + "icon-192.png",
    "icon512": BASE + "icon-512.png",
    "maskable": BASE + "icon-512-maskable.png",
    "icon.svg": BASE + "icon.svg",
    "korean.js": BASE + "../shared/yw-korean-input.js",
}


def http_checks():
    for name, url in URLS.items():
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
                REPORT["http"][name] = {"status": r.status, "bytes": len(body)}
        except Exception as e:
            REPORT["http"][name] = {"error": str(e)[:120]}


def main():
    http_checks()

    with sync_playwright() as p:
        b = p.chromium.launch(args=[
            "--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream",
            f"--use-file-for-fake-video-capture={APP}/test/scene.y4m",
            "--autoplay-policy=no-user-gesture-required",
        ])
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                            permissions=["camera"], has_touch=True, accept_downloads=True)
        pg = ctx.new_page()
        errs = []
        pg.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
        pg.goto(BASE, wait_until="load", timeout=45000)
        pg.wait_for_timeout(1200)
        REPORT["checks"]["ready"] = pg.evaluate("document.body.dataset.ready")
        REPORT["checks"]["title"] = pg.title()
        REPORT["checks"]["version"] = pg.evaluate("window.YWLC && YWLC.version")
        REPORT["checks"]["filters"] = pg.evaluate("window.YWLC && YWLC.filters.length")
        pg.screenshot(path=OUT + "/live-01-start.png")

        pg.click("#btnStart")
        pg.wait_for_function("window.YWLC && window.YWLC.ready()", timeout=20000)
        pg.wait_for_timeout(900)
        REPORT["checks"]["camera"] = True
        REPORT["checks"]["preview"] = pg.evaluate("() => { const c=document.getElementById('previewCanvas'); return [c.width,c.height]; }")
        pg.screenshot(path=OUT + "/live-02-viewfinder.png")

        pg.click('#filterStrip .fchip[data-id="golden"]')
        pg.wait_for_timeout(500)
        REPORT["checks"]["filterSwitched"] = pg.evaluate("YWLC.state.filterId")
        pg.screenshot(path=OUT + "/live-03-filter-golden.png")

        before = pg.evaluate("YWLC.galleryCount()")
        pg.click("#btnShutter")
        pg.wait_for_function(f"() => window.YWLC.galleryCount() > {before}", timeout=30000)
        pg.wait_for_timeout(600)
        REPORT["checks"]["captured"] = pg.evaluate("() => { const m=window.YWLC.lastMeta; return m && {w:m.w,h:m.h,filter:m.filterName,from:m.from,bytes:m.bytes}; }")
        pg.screenshot(path=OUT + "/live-04-after-capture.png")

        pg.click("#btnGallery")
        pg.wait_for_timeout(800)
        REPORT["checks"]["galleryCells"] = pg.locator("#galGrid .gal-cell").count()
        pg.screenshot(path=OUT + "/live-05-gallery.png")
        pg.click('#scrGallery [data-screen="close"]')

        pg.wait_for_timeout(1500)
        REPORT["checks"]["sw"] = pg.evaluate("async () => { const r = await navigator.serviceWorker.getRegistration(); return r ? r.scope : ''; }")
        REPORT["checks"]["cache"] = pg.evaluate("async () => await caches.keys()")

        # 오프라인 재시작
        ctx.set_offline(True)
        try:
            pg.reload(wait_until="load", timeout=20000)
            pg.wait_for_timeout(1500)
            REPORT["checks"]["offlineReady"] = pg.evaluate("document.body.dataset.ready")
            REPORT["checks"]["offlineTitle"] = pg.title()
            pg.screenshot(path=OUT + "/live-06-offline.png")
            pg.click("#btnStart")
            pg.wait_for_timeout(1500)
            REPORT["checks"]["offlineCamera"] = pg.evaluate("!!(window.YWLC && YWLC.ready())")
        except Exception as e:
            REPORT["checks"]["offlineReady"] = "fail: " + str(e)[:160]
        ctx.set_offline(False)

        REPORT["errors"] = errs
        b.close()

    with open(OUT + "/live-report.json", "w", encoding="utf-8") as f:
        json.dump(REPORT, f, ensure_ascii=False, indent=2)
    print(json.dumps(REPORT, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
