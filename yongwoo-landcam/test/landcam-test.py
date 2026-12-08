"""YW풍경카메라 — 모바일/PC 검증 (Playwright + 페이크 카메라 + 샘플 풍경 현상실)

확인 항목
 1. 후면 고화질 카메라 시작, 렌즈 전환, ImageCapture/비디오 폴백
 2. Pro 수동 제어 6종(ISO·셔터·EV·WB·초점·줌) — 상태·픽셀 변화
 3. 실시간 히스토그램 · 전자 수평계 · 구도 격자 · 포커스 피킹
 4. 풍경 필터 10종 픽셀 차이(현상실)
 5. 촬영 → 보관함 → 크게 보기 · 원본 비교 · 저장
 6. 오프라인 서비스 워커
 7. 모바일 390×844 / PC 1280×800 가로 넘침 0, 콘솔·페이지 오류 0
"""
import functools
import json
import os
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import sync_playwright

_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ.get("LD_LIBRARY_PATH", "") if os.environ.get("LD_LIBRARY_PATH") else "")

ROOT = "/workspace/work/landcam-repo"
PORT = 8903
BASE = f"http://127.0.0.1:{PORT}/yongwoo-landcam/"
APP = "/workspace/work/landcam-repo/yongwoo-landcam"
OUT = os.path.join(ROOT, "artifacts/yw-landcam")
os.makedirs(OUT, exist_ok=True)

REPORT = {"checks": {}, "pro": {}, "filters": {}, "errors": [], "offlineErrors": []}


class Q(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Q, directory=ROOT))
    threading.Thread(target=srv.serve_forever, daemon=True).start()


MEAN_JS = "() => window.YWLC.previewPixels()"
EDGE_JS = """() => {
  const cv = document.getElementById('previewCanvas');
  const d = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data;
  let e = 0, n = 0;
  for (let y = 1; y < cv.height; y += 2) {
    for (let x = 1; x < cv.width; x += 2) {
      const i = (y * cv.width + x) * 4;
      const j = (y * cv.width + x - 1) * 4;
      const k = ((y - 1) * cv.width + x) * 4;
      e += Math.abs(d[i] - d[j]) + Math.abs(d[i + 1] - d[j + 1]) + Math.abs(d[i] - d[k]);
      n++;
    }
  }
  return e / n;
}"""


def wait_cam(page):
    page.wait_for_function("window.YWLC && window.YWLC.ready()", timeout=15000)
    page.wait_for_timeout(500)


def pick(page, sheet_btn, val):
    page.click(sheet_btn)
    page.wait_for_selector("#sheetPro:not([hidden])")
    page.click(f'#sheetPro .opt[data-val="{val}"]')
    page.click("#sheetPro .xbtn")
    page.wait_for_timeout(350)


def close_sheet(page):
    if page.locator("#sheetPro").is_visible():
        page.click("#sheetPro .xbtn")
        page.wait_for_timeout(120)


def mobile(p):
    browser = p.chromium.launch(args=[
        "--use-fake-device-for-media-stream",
        "--use-fake-ui-for-media-stream",
        f"--use-file-for-fake-video-capture={APP}/test/scene.y4m",
        "--autoplay-policy=no-user-gesture-required",
    ])
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                              permissions=["camera"], has_touch=True, accept_downloads=True)
    page = ctx.new_page()
    errors = []

    def on_console(m):
        if m.type == "error":
            errors.append("console:" + m.text)

    page.on("console", on_console)
    page.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))

    page.goto(BASE, wait_until="load")
    page.wait_for_timeout(900)
    REPORT["checks"]["boot"] = page.evaluate("document.body.dataset.ready") == "1"
    REPORT["checks"]["title"] = page.title()
    page.screenshot(path=OUT + "/01-mobile-start.png")

    page.click("#btnStart")
    wait_cam(page)
    page.screenshot(path=OUT + "/02-mobile-viewfinder.png")

    st = page.evaluate("window.YWLC.state")
    REPORT["checks"]["cameraStarted"] = page.evaluate("window.YWLC.ready()")
    REPORT["checks"]["aspectDefault3x2"] = abs(st["aspect"] - 1.5) < 1e-6
    REPORT["checks"]["filterCount"] = page.evaluate("window.YWLC.filters.length")
    REPORT["checks"]["chips"] = page.locator("#filterStrip .fchip").count()
    REPORT["checks"]["deviceCount"] = len(page.evaluate("window.YWLC.devices()"))
    REPORT["checks"]["previewSize"] = page.evaluate(
        "() => { const c = document.getElementById('previewCanvas'); return [c.width, c.height]; }")

    def overflow():
        return page.evaluate("""() => {
          const bad = [];
          document.querySelectorAll('body *').forEach(el => {
            const r = el.getBoundingClientRect();
            if (r.width <= 0) return;
            // 가로 스크롤 컨테이너 안쪽은 화면 밖으로 나가 있어도 정상입니다
            let p = el.parentElement, scroller = false;
            while (p && p !== document.body) {
              const cs = getComputedStyle(p);
              if (cs.overflowX === 'auto' || cs.overflowX === 'scroll' || cs.overflowX === 'hidden') { scroller = true; break; }
              p = p.parentElement;
            }
            if (scroller) return;
            if (r.right > window.innerWidth + 1.5 || r.left < -1.5) {
              bad.push((el.id || el.className || el.tagName) + ':' + Math.round(r.left) + ',' + Math.round(r.right));
            }
          });
          return { scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth, bad: bad.slice(0, 8) };
        }""")

    of = overflow()
    REPORT["checks"]["overflowMobile"] = of

    # ── Pro 제어 6종 ─────────────────────────────────────
    base = page.evaluate(MEAN_JS)
    REPORT["pro"]["base"] = base

    page.click("#pbtnIso")
    page.wait_for_selector("#sheetPro:not([hidden])")
    page.wait_for_timeout(250)
    page.screenshot(path=OUT + "/03-mobile-iso-sheet.png")
    page.click('#sheetPro .opt[data-val="3200"]')
    page.wait_for_timeout(450)
    page.screenshot(path=OUT + "/03b-mobile-iso-3200.png")
    page.click("#sheetPro .xbtn")
    page.wait_for_timeout(300)
    iso = page.evaluate(MEAN_JS)
    REPORT["pro"]["iso3200"] = {"mean": iso, "state": page.evaluate("YWLC.state.iso"),
                                "grade": page.evaluate("YWLC.gradeParams()")}
    pick(page, "#pbtnIso", "0")
    page.wait_for_timeout(250)

    pick(page, "#pbtnShutter", str(1 / 4000))
    sh = page.evaluate(MEAN_JS)
    REPORT["pro"]["shutter4000"] = {"mean": sh, "state": page.evaluate("YWLC.state.shutter"),
                                    "grade": page.evaluate("YWLC.gradeParams()")}
    pick(page, "#pbtnShutter", "0")

    pick(page, "#pbtnEv", "1")
    evp = page.evaluate(MEAN_JS)
    REPORT["pro"]["evPlus1"] = {"mean": evp, "state": page.evaluate("YWLC.state.ev")}
    pick(page, "#pbtnEv", "-1")
    evm = page.evaluate(MEAN_JS)
    REPORT["pro"]["evMinus1"] = {"mean": evm, "state": page.evaluate("YWLC.state.ev")}
    pick(page, "#pbtnEv", "0")

    page.click("#pbtnWb")
    page.wait_for_selector("#sheetPro:not([hidden])")
    page.wait_for_timeout(250)
    page.screenshot(path=OUT + "/03c-mobile-wb-sheet.png")
    page.click("#sheetPro .xbtn")
    page.wait_for_timeout(200)
    pick(page, "#pbtnWb", "7500")
    wbWarm = page.evaluate(MEAN_JS)
    pick(page, "#pbtnWb", "3400")
    wbCool = page.evaluate(MEAN_JS)
    REPORT["pro"]["wb"] = {"7500": wbWarm, "3400": wbCool, "state": page.evaluate("YWLC.state.wb")}
    pick(page, "#pbtnWb", "0")

    # 초점 (MF) — 소프트 포커스 흐림으로 윤곽 에너지 감소
    pick(page, "#pbtnFocus", "mf")
    page.evaluate("() => { const r = document.getElementById('fcRange'); r.value = '100'; r.dispatchEvent(new Event('input', {bubbles:true})); }")
    page.wait_for_timeout(400)
    edgeInf = page.evaluate(EDGE_JS)
    page.evaluate("() => { const r = document.getElementById('fcRange'); r.value = '0'; r.dispatchEvent(new Event('input', {bubbles:true})); }")
    page.wait_for_timeout(400)
    edgeNear = page.evaluate(EDGE_JS)
    REPORT["pro"]["focus"] = {"edgeInfinity": edgeInf, "edgeNear0": edgeNear,
                              "state": page.evaluate("({m:YWLC.state.focusMode, f:YWLC.state.focus})")}
    close_sheet(page)

    # 포커스 피킹 토글
    page.click("#pbtnPeak")
    page.wait_for_timeout(500)
    REPORT["checks"]["peakingOn"] = page.evaluate(
        "() => { const c = document.getElementById('peakCanvas'); if (c.hidden) return 0; const d = c.getContext('2d').getImageData(0,0,c.width,c.height).data; let n=0; for (let i=3;i<d.length;i+=4) if (d[i]>0) n++; return n; }")
    page.screenshot(path=OUT + "/04-mobile-focus-peaking.png")
    page.click("#pbtnPeak")

    # 줌 3× — 화각이 좁아져 화면 구성이 바뀜
    page.click('#zoomQuick button[data-z="3"]')
    page.wait_for_timeout(500)
    z3 = page.evaluate(MEAN_JS)
    REPORT["pro"]["zoom3"] = {"mean": z3, "state": page.evaluate("YWLC.state.zoom")}
    page.screenshot(path=OUT + "/05-mobile-zoom3.png")
    page.click('#zoomQuick button[data-z="1"]')
    page.wait_for_timeout(300)

    # ── HUD ──────────────────────────────────────────────
    hist = page.evaluate("() => { const c=document.getElementById('hist'); const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data; let n=0,s=0; for(let i=0;i<d.length;i+=4){ if(d[i+3]>0){ n++; s+=d[i]; } } return {nonEmpty:n, sum:s, w:c.width, h:c.height}; }")
    REPORT["checks"]["histogram"] = hist
    page.screenshot(path=OUT + "/06-mobile-hud-histogram.png")

    level = page.evaluate("() => { const el=document.getElementById('level'); return {shown: el.classList.contains('show'), tx: document.getElementById('lvTx').textContent}; }")
    REPORT["checks"]["level"] = level

    # 구도 격자 4종
    grids = {}
    page.click("#pbtnGrid")
    page.wait_for_timeout(150)
    for name in ("golden", "diag", "off", "third"):
        page.click(f'#sheetPro .opt[data-val="{name}"]')
        page.wait_for_timeout(120)
        grids[name] = page.evaluate("() => ({third: document.getElementById('grid').classList.contains('show'), golden: document.getElementById('golden').classList.contains('show'), diag: document.getElementById('diag').classList.contains('show')})")
    close_sheet(page)
    REPORT["checks"]["grids"] = grids

    # 화면비 5종
    aspects = {}
    page.click("#pbtnAspect")
    page.wait_for_timeout(150)
    for name in ("16:9", "4:3", "21:9", "1:1", "3:2"):
        page.click(f'#sheetPro .opt[data-val="{name}"]')
        page.wait_for_timeout(220)
        aspects[name] = page.evaluate("() => { const f=document.getElementById('vfFrame').getBoundingClientRect(); return {w:Math.round(f.width), h:Math.round(f.height), ar: +(f.width/f.height).toFixed(3)}; }")
    close_sheet(page)
    REPORT["checks"]["aspects"] = aspects
    REPORT["checks"]["overflowAfterSheets"] = overflow()

    # 필터 스트립에서 바로 적용 (라이브)
    page.click('#filterStrip .fchip[data-id="velvia"]')
    page.wait_for_timeout(450)
    liveV = page.evaluate(MEAN_JS)
    page.click('#filterStrip .fchip[data-id="natural"]')
    page.wait_for_timeout(350)
    REPORT["checks"]["liveFilter"] = {"velvia": liveV, "back": page.evaluate(MEAN_JS)}
    page.screenshot(path=OUT + "/07-mobile-filter-strip.png")

    # ── 현상실 (샘플 풍경) ───────────────────────────────
    page.click("#btnDevelop")
    page.wait_for_selector("#scrDevelop:not([hidden])")
    page.set_input_files("#devFile", APP + "/test/sample-landscape.jpg")
    page.wait_for_timeout(2800)
    page.evaluate("document.getElementById('toast').classList.remove('show')")
    page.wait_for_timeout(300)
    REPORT["checks"]["devLoaded"] = page.evaluate("() => !document.getElementById('devApply').disabled && document.getElementById('devStage').classList.contains('has-photo')")
    page.screenshot(path=OUT + "/08-darkroom.png")

    sigs = {}
    shots = []
    for f in page.evaluate("window.YWLC.filters.map(f=>f.id)"):
        page.evaluate("id => window.YWLC.setFilter(id)", f)
        page.wait_for_timeout(160)
        sig = page.evaluate("""() => {
          const cv = document.getElementById('devCanvas');
          const ctx = cv.getContext('2d');
          const pts = [[.2,.2],[.5,.35],[.75,.2],[.3,.7],[.6,.75],[.85,.6]];
          const out = [];
          for (const [x,y] of pts) {
            const d = ctx.getImageData(Math.floor(cv.width*x), Math.floor(cv.height*y), 1, 1).data;
            out.push([d[0], d[1], d[2]]);
          }
          return {pts: out, w: cv.width, h: cv.height};
        }""")
        sigs[f] = sig
        if f in ("natural", "velvia", "golden", "bluehour", "alpine", "forest", "coastal", "autumn", "misty", "storm"):
            shots.append((f, OUT + f"/_dev-{f}.png"))
            page.locator("#devStage").screenshot(path=OUT + f"/_dev-{f}.png")

    # 10종 서로 다른지 (평균 픽셀 거리)
    dists = {}
    ids = list(sigs.keys())
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = sigs[ids[i]]["pts"], sigs[ids[j]]["pts"]
            d = sum(abs(a[k][c] - b[k][c]) for k in range(len(a)) for c in range(3)) / (len(a) * 3)
            dists[ids[i] + "|" + ids[j]] = round(d, 2)
    REPORT["filters"] = {"dims": sigs[ids[0]]["w"], "distances": dists,
                         "minDistance": min(dists.values()) if dists else 0,
                         "maxDistance": max(dists.values()) if dists else 0,
                         "samples": {k: v["pts"][1] for k, v in sigs.items()}}

    # 원본 비교
    page.click("#devOrig")
    page.wait_for_timeout(250)
    REPORT["checks"]["devCompare"] = page.evaluate("document.getElementById('devOrig').getAttribute('aria-pressed')")
    page.screenshot(path=OUT + "/09-darkroom-original.png")
    page.click("#devOrig")

    # 보관함에 담기
    before = page.evaluate("YWLC.galleryCount()")
    page.evaluate("id => window.YWLC.setFilter(id)", "golden")
    page.click("#devApply")
    page.wait_for_function(f"() => window.YWLC.galleryCount() > {before}", timeout=25000)
    page.wait_for_timeout(600)
    dm = page.evaluate("window.YWLC.lastMeta")
    REPORT["checks"]["darkroomSaved"] = dm
    page.click('#scrDevelop [data-screen="close"]')
    page.wait_for_timeout(300)

    # ── 촬영 ─────────────────────────────────────────────
    page.evaluate("id => window.YWLC.setFilter(id)", "alpine")
    page.wait_for_timeout(300)
    before = page.evaluate("YWLC.galleryCount()")
    page.click("#btnShutter")
    page.wait_for_function(f"() => window.YWLC.galleryCount() > {before}", timeout=30000)
    page.wait_for_timeout(500)
    cm = page.evaluate("window.YWLC.lastMeta")
    REPORT["checks"]["capture"] = cm
    page.screenshot(path=OUT + "/10-mobile-after-shot.png")

    # ── 보관함 · 크게 보기 ───────────────────────────────
    page.click("#btnGallery")
    page.wait_for_timeout(700)
    REPORT["checks"]["galleryCells"] = page.locator("#galGrid .gal-cell").count()
    page.screenshot(path=OUT + "/11-mobile-gallery.png")
    page.click("#galGrid .gal-cell")
    page.wait_for_selector("#viewer:not([hidden])")
    page.wait_for_timeout(700)
    page.screenshot(path=OUT + "/12-mobile-viewer.png")
    page.click("#vwCompare")
    page.wait_for_timeout(400)
    REPORT["checks"]["viewerCompare"] = page.evaluate("!document.getElementById('vwOrig').hidden")
    page.screenshot(path=OUT + "/13-mobile-viewer-original.png")
    page.click("#vwCompare")
    page.wait_for_timeout(300)
    try:
        with page.expect_download(timeout=8000) as dl:
            page.click("#vwSave")
        REPORT["checks"]["download"] = dl.value.suggested_filename
    except Exception as e:
        REPORT["checks"]["download"] = "fail: " + str(e)[:120]
    page.click("#vwCompare")
    page.click("#vwClose")
    page.wait_for_timeout(300)

    # 삭제(두 번 눌러 확인)
    before_del = page.evaluate("YWLC.galleryCount()")
    page.click("#galGrid .gal-cell")
    page.wait_for_selector("#viewer:not([hidden])")
    page.wait_for_timeout(300)
    page.click("#vwDelete")
    page.wait_for_timeout(200)
    page.click("#vwDelete")
    page.wait_for_function(f"() => window.YWLC.galleryCount() < {before_del}", timeout=8000)
    REPORT["checks"]["delete"] = {"before": before_del, "after": page.evaluate("YWLC.galleryCount()")}
    page.wait_for_selector("#viewer", state="hidden")
    page.click('#scrGallery [data-screen="close"]')
    page.wait_for_timeout(300)

    # 타이머 설정 상태
    page.click("#pbtnTimer")
    page.wait_for_timeout(150)
    page.click('#sheetPro .opt[data-val="3"]')
    page.wait_for_timeout(150)
    REPORT["checks"]["timer"] = page.evaluate("YWLC.state.timer")
    page.click("#sheetPro .xbtn")
    page.wait_for_timeout(150)
    page.evaluate("() => { window.YWLC.state.timer = 0; }")

    # ── 설정 ─────────────────────────────────────────────
    page.click("#btnSettings")
    page.wait_for_timeout(500)
    REPORT["checks"]["settings"] = page.evaluate("() => ({storage: document.getElementById('setStorageVal').textContent, cameras: document.getElementById('setCameras').textContent})")
    page.screenshot(path=OUT + "/14-mobile-settings.png")
    page.click("#sheetSettings .xbtn")

    # ── 서비스 워커 · 오프라인 ───────────────────────────
    page.wait_for_timeout(1200)
    reg = page.evaluate("async () => { const r = await navigator.serviceWorker.getRegistration(); return r ? r.scope : ''; }")
    caches = page.evaluate("async () => await caches.keys()")
    REPORT["checks"]["swScope"] = reg
    REPORT["checks"]["caches"] = caches

    ctx.set_offline(True)
    off_err = []
    page.on("pageerror", lambda e: off_err.append(str(e)))
    try:
        page.reload(wait_until="load", timeout=15000)
        page.wait_for_timeout(1500)
        REPORT["checks"]["offlineReady"] = page.evaluate("document.body.dataset.ready")
        REPORT["checks"]["offlineTitle"] = page.title()
        REPORT["checks"]["offlineHasUI"] = page.locator("#btnStart").count() == 1
        page.screenshot(path=OUT + "/15-mobile-offline.png")
    except Exception as e:
        REPORT["checks"]["offlineReady"] = "reload failed: " + str(e)[:200]
    REPORT["offlineErrors"] = off_err
    ctx.set_offline(False)

    REPORT["errors"] = errors
    browser.close()


def desktop(p):
    browser = p.chromium.launch(args=[
        "--use-fake-device-for-media-stream",
        "--use-fake-ui-for-media-stream",
        f"--use-file-for-fake-video-capture={APP}/test/scene.y4m",
        "--autoplay-policy=no-user-gesture-required",
    ])
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=1,
                              permissions=["camera"])
    page = ctx.new_page()
    errors = []
    page.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))
    page.goto(BASE, wait_until="load")
    page.wait_for_timeout(900)
    page.click("#btnStart")
    wait_cam(page)
    page.wait_for_timeout(600)
    page.screenshot(path=OUT + "/20-pc-viewfinder.png")
    REPORT["checks"]["pcAside"] = page.locator(".aside").is_visible()
    REPORT["checks"]["pcAsideList"] = page.locator("#asFilterList button").count()
    REPORT["checks"]["pcOverflow"] = page.evaluate("({sw:document.documentElement.scrollWidth, iw:window.innerWidth})")
    REPORT["checks"]["pcProbarVisible"] = page.locator("#probar").is_visible()
    page.locator(".aside").screenshot(path=OUT + "/21-pc-aside.png")
    page.click('#filterStrip .fchip[data-id="storm"]')
    page.wait_for_timeout(600)
    page.screenshot(path=OUT + "/22-pc-filter-storm.png")
    REPORT["pcErrors"] = errors
    browser.close()


def make_sheet():
    """현상실 10종 필터 미리보기를 한 장의 비교 시트로 묶습니다."""
    from PIL import Image, ImageDraw, ImageFont
    FONT = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.otf"
    f_title = ImageFont.truetype(FONT, 15)
    f_cap = ImageFont.truetype(FONT, 13)
    ids = ["natural", "velvia", "golden", "bluehour", "alpine", "forest", "coastal", "autumn", "misty", "storm"]
    names = ["원본 내추럴", "벨비아 생동감", "골든아워", "블루아워", "청명한 산악",
             "숲 에메랄드", "바다 브리즈", "가을 단풍", "안개 새벽", "드라마틱 구름"]
    tiles = []
    for i in ids:
        p = OUT + f"/_dev-{i}.png"
        if os.path.exists(p):
            tiles.append(Image.open(p).convert("RGB"))
    if not tiles:
        return
    tw = 360
    th = int(tiles[0].height * tw / tiles[0].width)
    cols, rows = 5, 2
    pad, cap = 10, 30
    W = cols * tw + pad * (cols + 1)
    H = rows * (th + cap) + pad * (rows + 1) + 40
    sheet = Image.new("RGB", (W, H), (8, 13, 24))
    d = ImageDraw.Draw(sheet)
    d.text((pad + 2, 10), "YW풍경카메라 — 풍경 필터 10종 (현상실 · 같은 원본)", font=f_title, fill=(245, 165, 36))
    for idx, im in enumerate(tiles[:10]):
        c, r = idx % cols, idx // cols
        x = pad + c * (tw + pad)
        y = 34 + pad + r * (th + cap + pad)
        sheet.paste(im.resize((tw, th), Image.LANCZOS), (x, y))
        d.text((x + 2, y + th + 4), f"{idx+1:02d}  {names[idx]}", font=f_cap, fill=(220, 232, 248))
    sheet.save(OUT + "/30-filters-contact-sheet.png")
    REPORT["checks"]["contactSheet"] = "ok"


def main():
    serve()
    with sync_playwright() as p:
        mobile(p)
        desktop(p)
    try:
        make_sheet()
    except Exception as e:
        REPORT["checks"]["contactSheet"] = "fail: " + str(e)
    with open(OUT + "/report.json", "w", encoding="utf-8") as f:
        json.dump(REPORT, f, ensure_ascii=False, indent=2)
    print(json.dumps(REPORT, ensure_ascii=False, indent=2)[:6000])


if __name__ == "__main__":
    main()
