"""YW프롬프트카메라 검증 — 모바일 390×844 · PC 1280×800
   페이크 카메라 촬영 / 첨부 그림 불러오기 / 프리셋·프롬프트·태그 /
   모의 Gemini 응답(AI 경로, 모델 폴백) / 로컬 폴백 / 원본 비교 /
   IndexedDB 저장 / 오프라인 서비스 워커 / 콘솔 오류 0 / 가로 넘침 0
"""
import os
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

import base64
import functools
import io
import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT = "/workspace/work/promptcam-repo"
PORT = 8901
BASE = f"http://127.0.0.1:{PORT}/yongwoo-promptcam/"
OUT = "/workspace/artifacts/yw-promptcam"
SCENE = "/workspace/attachments/2026-12-08/29429-94ae420df1134addb5778ce6008d4bba.jpg"
LAND = os.path.join(ROOT, "yongwoo-promptcam/test/sample-landscape.jpg")
os.makedirs(OUT, exist_ok=True)

REPORT = {"checks": [], "console": [], "notes": []}


def check(name, ok, detail=""):
    REPORT["checks"].append({"name": name, "ok": bool(ok), "detail": str(detail)[:400]})
    print(("PASS " if ok else "FAIL ") + name + ((" — " + str(detail)[:180]) if detail else ""))


class Q(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Q, directory=ROOT))
    threading.Thread(target=srv.serve_forever, daemon=True).start()


def mock_image(w=720, h=1080):
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h):
        t = y / h
        d.line([(0, y), (w, y)], fill=(int(240 - 120 * t), int(200 - 60 * t), int(120 + 90 * t)))
    d.rectangle([w * 0.12, h * 0.1, w * 0.88, h * 0.9], outline=(255, 255, 255), width=8)
    d.text((w * 0.30, h * 0.46), "AI MOCK", fill=(255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


AI_IMG = mock_image()


def mock_body():
    return json.dumps({
        "candidates": [{
            "content": {
                "role": "model",
                "parts": [
                    {"text": "변환했습니다."},
                    {"inlineData": {"mimeType": "image/png", "data": AI_IMG.split(",")[1]}}
                ]
            },
            "finishReason": "STOP"
        }]
    })


def overflow(page):
    return page.evaluate("""() => {
      const de = document.documentElement, b = document.body;
      return {
        doc: [de.scrollWidth, de.clientWidth],
        body: [b.scrollWidth, b.clientWidth],
        wide: Array.from(document.querySelectorAll('*')).filter(el => {
          const r = el.getBoundingClientRect();
          if (!(r.width > 0 && r.right > de.clientWidth + 1.5)) return false;
          if (getComputedStyle(el).position === 'fixed') return false;
          for (let a = el.parentElement; a; a = a.parentElement) {
            const ox = getComputedStyle(a).overflowX;
            if (ox === 'auto' || ox === 'scroll' || ox === 'hidden') return false;
          }
          return true;
        }).slice(0, 4).map(el => el.tagName + '.' + (el.className || '').toString().slice(0, 30))
      };
    }""")


def main():
    serve()
    with sync_playwright() as p:
        browser = p.chromium.launch(args=[
            "--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream",
            "--autoplay-policy=no-user-gesture-required",
        ])

        # ══════════════════ 모바일 ══════════════════
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                  permissions=["camera"], has_touch=True, is_mobile=True,
                                  service_workers="allow")
        page = ctx.new_page()
        errors, console_errors = [], []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else REPORT["console"].append([m.type, m.text[:160]]))
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(BASE)
        page.wait_for_function("window.YWPC_APP && window.YWPC_APP.state", timeout=15000)
        page.wait_for_function("document.getElementById('video').videoWidth > 0", timeout=15000)
        page.wait_for_timeout(400)

        check("모바일: 앱이 열린다", page.title() == "YW프롬프트카메라", page.title())
        check("모바일: 프리셋 8종", page.evaluate("document.querySelectorAll('#presetStrip .chip').length") == 8,
              page.evaluate("document.querySelectorAll('#presetStrip .chip').length"))
        check("모바일: 기본 프리셋 = 상상 스케치북 전환",
              page.evaluate("YWPC_APP.state.preset") == "sketchbook", page.evaluate("YWPC_APP.state.preset"))
        check("모바일: 빠른 태그 8종", page.evaluate("document.querySelectorAll('#tagStrip .chip').length") == 8)
        check("모바일: 페이크 카메라 영상", page.evaluate("document.getElementById('video').videoWidth > 0"),
              page.evaluate("[document.getElementById('video').videoWidth, document.getElementById('video').videoHeight]"))
        check("모바일: AI 키 없음 안내 표시", page.is_visible("#aiNote"))
        o = overflow(page)
        check("모바일: 가로 넘침 0px (시작)", o["doc"][0] <= o["doc"][1] and o["body"][0] <= o["body"][1], o)
        page.screenshot(path=f"{OUT}/01-mobile-start.png")

        # ── 페이크 카메라 촬영 → 로컬 스케치 ──
        page.click("#btnShutter")
        page.wait_for_selector("#viewer:not([hidden])", timeout=30000)
        page.wait_for_timeout(500)
        rec = page.evaluate("YWPC_APP.records().then(l => l[0] ? ({id:l[0].id, mode:l[0].mode, preset:l[0].presetId, w:l[0].w, h:l[0].h, hasOrig: !!l[0].orig, hasResult: !!l[0].result, prompt: l[0].fullPrompt.slice(0, 40)}) : null)")
        check("모바일: 촬영 후 결과 화면", page.is_visible("#viewer"), rec)
        check("모바일: 키 없음 → 로컬 스케치", rec and rec["mode"] == "local", rec and rec["mode"])
        check("모바일: 원본·결과 저장됨", bool(rec and rec["hasOrig"] and rec["hasResult"]))
        page.screenshot(path=f"{OUT}/02-mobile-local-result.png")

        # 원본 비교
        box = page.locator("#vwStage").bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.down()
        page.wait_for_timeout(260)
        shown = page.evaluate("document.getElementById('vwOrig').classList.contains('show')")
        page.screenshot(path=f"{OUT}/03-mobile-compare.png")
        page.mouse.up()
        page.wait_for_timeout(200)
        hidden = not page.evaluate("document.getElementById('vwOrig').classList.contains('show')")
        check("모바일: 누르고 원본 비교", shown and hidden, {"down": shown, "up": hidden})
        page.click("#vwClose")
        page.wait_for_timeout(300)

        # ── 첨부 그림 불러오기 + 프롬프트·태그 ──
        page.click("#presetStrip .chip[data-preset='postcard']")
        page.fill("#promptInput", "바다가 보이는 부산 산책로")
        page.click("#tagStrip .chip[data-tag='phrase']")
        page.fill("#phraseInput", "파도 소리가 종이에 닿는 순간")
        page.click("#tagStrip .chip[data-tag='blossom']")
        page.wait_for_timeout(200)
        comp = page.evaluate("(() => { const r = YWPC_APP.compose(); return {tags:r.tags, phrase:r.phrase, text:r.text}; })()")
        check("모바일: 프리셋 선택 반영", page.evaluate("YWPC_APP.state.preset") == "postcard")
        check("모바일: 태그 2개 선택", comp["tags"] == ["phrase", "blossom"], comp["tags"])
        check("모바일: 문구가 프롬프트에 포함", "파도 소리가 종이에 닿는 순간" in comp["text"], comp["phrase"])
        check("모바일: 직접 입력이 프롬프트에 포함", "바다가 보이는 부산 산책로" in comp["text"])
        page.set_input_files("#fileInput", SCENE)
        page.wait_for_selector("#viewer:not([hidden])", timeout=40000)
        page.wait_for_timeout(600)
        rec2 = page.evaluate("YWPC_APP.records().then(l => ({n:l.length, top:{preset:l[0].presetId, phrase:l[0].phrase, tags:l[0].tags, mode:l[0].mode}}))")
        check("모바일: 첨부 그림 불러오기 → 결과", rec2["n"] == 2, rec2)
        check("모바일: 선택한 프리셋·태그로 생성", rec2["top"]["preset"] == "postcard" and rec2["top"]["phrase"] == "파도 소리가 종이에 닿는 순간", rec2["top"])
        o = overflow(page)
        check("모바일: 가로 넘침 0px (결과 화면)", o["doc"][0] <= o["doc"][1] and o["body"][0] <= o["body"][1], o)
        page.screenshot(path=f"{OUT}/04-mobile-postcard.png")
        page.click("#vwClose")
        page.wait_for_timeout(250)

        # ── 보관함 ──
        page.click("#btnLib")
        page.wait_for_selector("#sheetLib.open", timeout=8000)
        page.wait_for_timeout(400)
        lib_n = page.evaluate("document.querySelectorAll('#libGrid .lib-item').length")
        check("모바일: 보관함에 2장", lib_n == 2, lib_n)
        o = overflow(page)
        check("모바일: 가로 넘침 0px (보관함)", o["doc"][0] <= o["doc"][1], o)
        page.screenshot(path=f"{OUT}/05-mobile-library.png")
        page.click("#sheetLib .x")
        page.wait_for_timeout(350)

        # ── 설정 : 키 저장 UI ──
        page.click("#btnSettings")
        page.wait_for_selector("#sheetSettings.open", timeout=8000)
        page.fill("#keyInput", "AIzaSyTESTKEY1234567890abcdefghijklm")
        page.click("#btnKeySave")
        page.wait_for_timeout(300)
        key_state = page.inner_text("#keyState")
        check("모바일: 설정에서 Gemini 키 저장", "등록됨" in key_state, key_state)
        check("모바일: 키 저장 후 AI 안내 숨김", not page.is_visible("#aiNote"))
        page.screenshot(path=f"{OUT}/06-mobile-settings.png")
        o = overflow(page)
        check("모바일: 가로 넘침 0px (설정)", o["doc"][0] <= o["doc"][1], o)
        page.click("#sheetSettings .x")
        page.wait_for_timeout(350)

        # ── 모의 Gemini : 성공 경로 ──
        reqs = []

        def ai_ok(route):
            reqs.append({"url": route.request.url, "body": route.request.post_data or ""})
            route.fulfill(status=200, content_type="application/json", body=mock_body())

        page.route("**/generativelanguage.googleapis.com/**", ai_ok)
        page.set_input_files("#fileInput", LAND)
        page.wait_for_selector("#viewer:not([hidden])", timeout=60000)
        page.wait_for_timeout(700)
        ai = page.evaluate("YWPC_APP.records().then(l => ({mode:l[0].mode, model:l[0].model, w:l[0].w, h:l[0].h, note:l[0].note}))")
        check("AI: 모의 응답으로 변환", ai["mode"] == "ai" and ai["model"] == "gemini-2.5-flash-image", ai)
        check("AI: 결과 이미지 크기", ai["w"] == 720 and ai["h"] == 1080, [ai["w"], ai["h"]])
        body = reqs[0]["body"] if reqs else ""
        compact = body.replace(" ", "")
        check("AI: 요청에 이미지(inlineData) 포함", "inlineData" in compact and "image/jpeg" in compact and len(body) > 20000,
              {"len": len(body), "head": body[:160]})
        check("AI: 요청에 프롬프트 포함", "상상 스케치북 전환" in body or "프롬프트" in body, "")
        check("AI: responseModalities IMAGE/TEXT", '"IMAGE"' in body and '"TEXT"' in body)
        check("AI: 지정 모델 주소 사용", "gemini-2.5-flash-image:generateContent" in (reqs[0]["url"] if reqs else ""), reqs[0]["url"] if reqs else "")
        page.screenshot(path=f"{OUT}/07-mobile-ai-result.png")

        # ── 다시 변환 (프롬프트 수정) ──
        page.click("#vwAgain")
        page.wait_for_selector("#sheetAgain.open", timeout=8000)
        page.fill("#againPrompt", "수채화 느낌으로 더 부드럽게")
        page.click("#btnAgainGo")
        page.wait_for_timeout(2500)
        again = page.evaluate("YWPC_APP.records().then(l => ({n:l.length, top:{prompt:l[0].prompt, mode:l[0].mode, updated: !!l[0].updatedAt}}))")
        check("모바일: 다시 변환 — 기록 수 그대로", again["n"] == 3, again["n"])
        check("모바일: 다시 변환 — 프롬프트 갱신", again["top"]["prompt"] == "수채화 느낌으로 더 부드럽게", again["top"])
        check("모바일: 다시 변환 — 결과 갱신", again["top"]["updated"] is True)

        # ── 저장(다운로드) ──
        try:
            with page.expect_download(timeout=8000) as dl:
                page.click("#vwSave")
            d = dl.value
            check("모바일: 갤러리 저장(다운로드)", d.suggested_filename.endswith(".jpg"), d.suggested_filename)
        except Exception as e:
            check("모바일: 갤러리 저장(다운로드)", False, repr(e))
        page.click("#vwClose")
        page.wait_for_timeout(250)

        # ── 오프라인 서비스 워커 ──
        page.wait_for_function("navigator.serviceWorker && navigator.serviceWorker.controller !== null", timeout=20000)
        ok_sw = page.evaluate("navigator.serviceWorker.getRegistrations().then(r => r.length > 0)")
        check("오프라인: 서비스 워커 등록", ok_sw)
        mark = len(console_errors)
        ctx.set_offline(True)
        try:
            page.reload(wait_until="domcontentloaded", timeout=15000)
            page.wait_for_function("window.YWPC_APP && document.getElementById('promptInput')", timeout=15000)
            offline_ok = page.evaluate("document.title") == "YW프롬프트카메라"
            page.screenshot(path=f"{OUT}/08-mobile-offline.png")
        except Exception as e:
            offline_ok = False
            REPORT["notes"].append("offline reload: " + repr(e))
        check("오프라인: 인터넷 없이 앱이 열린다", offline_ok)
        ctx.set_offline(False)
        page.wait_for_timeout(400)

        check("모바일: 페이지 오류 0건", len(errors) == 0, errors)
        check("모바일: 콘솔 오류 0건 (온라인 구간)", len(console_errors[:mark]) == 0, console_errors[:mark])
        offline_console = console_errors[mark:]
        check("오프라인: 콘솔 오류는 끊긴 네트워크 알림뿐",
              all("ERR_INTERNET_DISCONNECTED" in e or "ERR_FAILED" in e for e in offline_console), offline_console)
        ctx.close()

        # ── 모델 폴백 (404 → 다음 모델) ──
        ctx2 = browser.new_context(viewport={"width": 390, "height": 844}, permissions=["camera"], service_workers="block")
        pg2 = ctx2.new_page()
        calls = {"n": 0}

        def ai_fallback(route):
            calls["n"] += 1
            if calls["n"] == 1:
                route.fulfill(status=404, content_type="application/json",
                              body=json.dumps({"error": {"code": 404, "message": "model not found"}}))
            else:
                route.fulfill(status=200, content_type="application/json", body=mock_body())

        pg2.route("**/generativelanguage.googleapis.com/**", ai_fallback)
        pg2.goto(BASE)
        pg2.wait_for_function("window.YWPC_APP", timeout=15000)
        pg2.evaluate("localStorage.setItem('ywGeminiApiKey.v1','AIzaSyFALLBACKTESTKEY1234567890')")
        pg2.reload()
        pg2.wait_for_function("window.YWPC_APP", timeout=15000)
        pg2.set_input_files("#fileInput", LAND)
        pg2.wait_for_selector("#viewer:not([hidden])", timeout=60000)
        pg2.wait_for_timeout(400)
        fb = pg2.evaluate("YWPC_APP.records().then(l => ({mode:l[0].mode, model:l[0].model}))")
        check("AI: 첫 모델 404 → 다음 모델로 폴백", fb["mode"] == "ai" and fb["model"] == "gemini-2.0-flash-exp-image-generation", fb)
        ctx2.close()

        # ── AI 실패 → 로컬 폴백 ──
        ctx3 = browser.new_context(viewport={"width": 390, "height": 844}, permissions=["camera"], service_workers="block")
        pg3 = ctx3.new_page()
        pg3.route("**/generativelanguage.googleapis.com/**",
                  lambda r: r.fulfill(status=500, content_type="application/json", body='{"error":{"code":500,"message":"server down"}}'))
        pg3.goto(BASE)
        pg3.wait_for_function("window.YWPC_APP", timeout=15000)
        pg3.evaluate("localStorage.setItem('ywGeminiApiKey.v1','AIzaSyERRORTESTKEY1234567890abcd')")
        pg3.reload()
        pg3.wait_for_function("window.YWPC_APP", timeout=15000)
        pg3.set_input_files("#fileInput", SCENE)
        pg3.wait_for_selector("#viewer:not([hidden])", timeout=60000)
        pg3.wait_for_timeout(500)
        err_rec = pg3.evaluate("YWPC_APP.records().then(l => ({mode:l[0].mode, note:l[0].note}))")
        check("AI 실패 → 로컬 스케치 폴백", err_rec["mode"] == "local" and "500" in err_rec["note"] or "Google" in (err_rec["note"] or ""), err_rec)
        pg3.screenshot(path=f"{OUT}/09-mobile-ai-fallback.png")
        ctx3.close()

        # ══════════════════ PC ══════════════════
        ctxp = browser.new_context(viewport={"width": 1280, "height": 800}, service_workers="allow")
        pp = ctxp.new_page()
        perrors, pconsole = [], []
        pp.on("pageerror", lambda e: perrors.append(str(e)))
        pp.on("console", lambda m: pconsole.append(m.text) if m.type == "error" else None)
        pp.goto(BASE)
        pp.wait_for_function("window.YWPC_APP", timeout=15000)
        pp.wait_for_timeout(900)
        o = overflow(pp)
        check("PC: 가로 넘침 0px (시작)", o["doc"][0] <= o["doc"][1] and o["body"][0] <= o["body"][1], o)
        check("PC: 2단 배치", pp.evaluate("getComputedStyle(document.querySelector('.stage')).display") == "grid")
        pp.screenshot(path=f"{OUT}/10-pc-start.png")

        pp.click("#presetStrip .chip[data-preset='sketchbook']")
        pp.set_input_files("#fileInput", LAND)
        pp.wait_for_selector("#viewer:not([hidden])", timeout=60000)
        pp.wait_for_timeout(700)
        o = overflow(pp)
        check("PC: 가로 넘침 0px (결과)", o["doc"][0] <= o["doc"][1], o)
        pp.screenshot(path=f"{OUT}/11-pc-result.png")
        pp.click("#vwClose")
        pp.wait_for_timeout(250)

        pp.click("#btnLib")
        pp.wait_for_selector("#sheetLib.open", timeout=8000)
        pp.wait_for_timeout(400)
        pp.screenshot(path=f"{OUT}/12-pc-library.png")
        o = overflow(pp)
        check("PC: 가로 넘침 0px (보관함)", o["doc"][0] <= o["doc"][1], o)
        pp.click("#sheetLib .x")
        pp.wait_for_timeout(350)

        pp.click("#btnSettings")
        pp.wait_for_selector("#sheetSettings.open", timeout=8000)
        pp.screenshot(path=f"{OUT}/13-pc-settings.png")
        pp.click("#sheetSettings .x")
        pp.wait_for_timeout(300)

        # 프리셋 전부 그려 보기 (엔진 안정성)
        styles = pp.evaluate("""async () => {
          const img = new Image(); img.src = 'test/sample-landscape.jpg'; await img.decode();
          const c = document.createElement('canvas'); c.width = img.naturalWidth; c.height = img.naturalHeight;
          c.getContext('2d').drawImage(img, 0, 0);
          const out = {};
          for (const p of YWPC.presets) {
            const t0 = performance.now();
            const cv = YWPC_ENGINE.render(c, {style: p.style, flags: {}, phrase: '', seed: 1234, maxEdge: 1200});
            out[p.id] = [cv.width, cv.height, Math.round(performance.now() - t0)];
          }
          return out;
        }""")
        all_ok = all(v[0] > 100 and v[1] > 100 for v in styles.values())
        check("PC: 프리셋 8종 로컬 렌더", all_ok, styles)

        check("PC: 페이지 오류 0건", len(perrors) == 0, perrors)
        check("PC: 콘솔 오류 0건", len(pconsole) == 0, pconsole)
        ctxp.close()
        browser.close()

    REPORT["ok"] = all(c["ok"] for c in REPORT["checks"])
    with open(f"{OUT}/report.json", "w") as f:
        json.dump(REPORT, f, ensure_ascii=False, indent=1)
    passed = sum(1 for c in REPORT["checks"] if c["ok"])
    print(f"\n=== {passed}/{len(REPORT['checks'])} 통과 · screenshots: {OUT}")
    return 0 if REPORT["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
