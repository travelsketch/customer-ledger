"""실서버 검증 — https://travelsketch.github.io/customer-ledger/yongwoo-promptcam/"""
import os
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

import json
import urllib.request
from playwright.sync_api import sync_playwright

URL = "https://travelsketch.github.io/customer-ledger/yongwoo-promptcam/"
OUT = "/workspace/artifacts/yw-promptcam"
SCENE = "/workspace/attachments/2026-12-08/29429-94ae420df1134addb5778ce6008d4bba.jpg"
os.makedirs(OUT, exist_ok=True)
res = {"url": URL, "checks": []}


def check(name, ok, detail=""):
    res["checks"].append({"name": name, "ok": bool(ok), "detail": str(detail)[:300]})
    print(("PASS " if ok else "FAIL ") + name + (" — " + str(detail)[:200] if detail else ""))


# HTTP 확인
for path in ["", "manifest.webmanifest", "sw.js", "icon-512.png", "promptcam-app.js"]:
    code = urllib.request.urlopen(URL + path, timeout=20).getcode()
    check("HTTP 200 " + (path or "index"), code == 200, code)

with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                        permissions=["camera"], is_mobile=True, has_touch=True, service_workers="allow")
    pg = ctx.new_page()
    errs, cerrs = [], []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: cerrs.append(m.text) if m.type == "error" else None)
    pg.goto(URL, wait_until="networkidle")
    pg.wait_for_function("window.YWPC_APP", timeout=20000)
    pg.wait_for_timeout(1200)
    check("실서버: 제목", pg.title() == "YW프롬프트카메라", pg.title())
    check("실서버: 프리셋 8종", pg.evaluate("document.querySelectorAll('#presetStrip .chip').length") == 8)
    check("실서버: 기본 프리셋", pg.evaluate("YWPC_APP.state.preset") == "sketchbook")
    man = pg.evaluate("fetch('manifest.webmanifest').then(r=>r.json())")
    check("실서버: 매니페스트", man["name"] == "YW프롬프트카메라" and man["scope"] == "./", man)

    sw = pg.evaluate("navigator.serviceWorker.ready.then(r => ({scope: r.scope, active: !!r.active}))")
    check("실서버: 서비스 워커", sw["scope"].endswith("/yongwoo-promptcam/") and sw["active"], sw)
    pg.screenshot(path=f"{OUT}/live-01-mobile.png")

    pg.set_input_files("#fileInput", SCENE)
    pg.wait_for_selector("#viewer:not([hidden])", timeout=60000)
    pg.wait_for_timeout(900)
    rec = pg.evaluate("YWPC_APP.records().then(l => ({n:l.length, mode:l[0].mode, w:l[0].w, h:l[0].h}))")
    check("실서버: 사진 불러오기 → 로컬 변환", rec["n"] == 1 and rec["mode"] == "local", rec)
    pg.screenshot(path=f"{OUT}/live-02-mobile-result.png")
    overflow = pg.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    check("실서버: 가로 넘침 0px", overflow[0] <= overflow[1], overflow)
    pg.click("#vwClose")
    pg.wait_for_timeout(300)
    pg.click("#btnLib")
    pg.wait_for_selector("#sheetLib.open", timeout=8000)
    pg.wait_for_timeout(400)
    pg.screenshot(path=f"{OUT}/live-03-mobile-library.png")
    pg.click("#sheetLib .x")
    pg.wait_for_timeout(300)
    check("실서버: 페이지 오류 0건", len(errs) == 0, errs)
    check("실서버: 콘솔 오류 0건", len(cerrs) == 0, cerrs)
    ctx.close()

    ctxp = b.new_context(viewport={"width": 1280, "height": 800})
    pp = ctxp.new_page()
    perrs = []
    pp.on("pageerror", lambda e: perrs.append(str(e)))
    pp.goto(URL, wait_until="networkidle")
    pp.wait_for_function("window.YWPC_APP", timeout=20000)
    pp.wait_for_timeout(1000)
    pp.screenshot(path=f"{OUT}/live-04-pc.png")
    pp.set_input_files("#fileInput", SCENE)
    pp.wait_for_selector("#viewer:not([hidden])", timeout=60000)
    pp.wait_for_timeout(800)
    pp.screenshot(path=f"{OUT}/live-05-pc-result.png")
    check("실서버 PC: 오류 0건", len(perrs) == 0, perrs)
    ctxp.close()
    b.close()

res["ok"] = all(c["ok"] for c in res["checks"])
open(f"{OUT}/live-report.json", "w").write(json.dumps(res, ensure_ascii=False, indent=1))
print(f"\n=== {sum(1 for c in res['checks'] if c['ok'])}/{len(res['checks'])} 통과")
raise SystemExit(0 if res["ok"] else 1)
