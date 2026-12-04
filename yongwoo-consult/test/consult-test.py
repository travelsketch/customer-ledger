#!/usr/bin/env python3
"""Playwright 점검: 용우보험상담도우미 (PWA)

- 모바일 390x844 / PC 1280x800 : 렌더링·탭·기능·레이아웃·콘솔 오류
- 고지사항 예/아니오 → 심사 방향, 보장 공백, 연령별 질환, 상담 요약
- '후속 일정 잡기' → 요약 + 요청 문구 클립보드 복사
- 새로고침·오프라인 후에도 localStorage 유지
- manifest·아이콘·service worker 응답과 오프라인 재접속
실행: python3 apps/yongwoo-consult/test/consult-test.py
"""
import functools
import http.server
import json
import os
import threading

from pathlib import Path

# Chromium 실행에 필요한 라이브러리 (이 작업 환경의 준비된 sysroot)
_DEPS = Path("/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu")
if _DEPS.is_dir():
    os.environ["LD_LIBRARY_PATH"] = str(_DEPS) + (
        ":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else ""
    )

from playwright.sync_api import sync_playwright

APP = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.abspath(os.path.dirname(__file__))
PORT = 8941
BASE = f"http://127.0.0.1:{PORT}/"
URL = BASE + "index.html"

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else f"  <<< {detail}"), flush=True)


def txt(page, sel):
    try:
        return page.locator(sel).first.inner_text().strip()
    except Exception as e:  # noqa: BLE001
        return f"<error: {e}>"


def tcontent(page, sel):
    return page.eval_on_selector(sel, "el => (el.textContent || '').trim()")


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=APP)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def run(p, label, width, height, mobile):
    print(f"\n===== {label} ({width}x{height}) =====", flush=True)
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={"width": width, "height": height},
                              device_scale_factor=2 if mobile else 1,
                              is_mobile=mobile, has_touch=mobile, locale="ko-KR",
                              timezone_id="Asia/Seoul")
    ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=BASE.rstrip("/"))
    page = ctx.new_page()
    errs = {"console": [], "page": [], "failed": [], "failed_offline": [], "aborted": []}
    page.on("console", lambda m: errs["console"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errs["page"].append(str(e)))
    def on_failed(r):
        # 새로고침으로 취소된 아이콘 요청(ERR_ABORTED)은 오류가 아니다 — 아래에서 200응답을 따로 확인한다
        line = r.url + " :: " + str(r.failure)
        if "ERR_ABORTED" in str(r.failure):
            errs["aborted"].append(line)
        else:
            errs["failed_offline" if errs["offline"] else "failed"].append(line)
    page.on("requestfailed", on_failed)
    errs["offline"] = False

    resp = page.goto(URL, wait_until="load", timeout=30000)
    page.wait_for_timeout(700)
    check(f"[{label}] 서버 응답 200", resp and resp.status == 200, resp and resp.status)
    check(f"[{label}] 제목", page.title() == "보험 상담 도우미", page.title())
    check(f"[{label}] 헤더 이름", txt(page, ".brand h1") == "보험 상담 도우미", txt(page, ".brand h1"))
    check(f"[{label}] 고지사항 12항목", page.locator("#p1 .item").count() == 12,
          page.locator("#p1 .item").count())
    check(f"[{label}] 진행 표시", txt(page, "#noticeProg") == "0 / 12 확인", txt(page, "#noticeProg"))
    check(f"[{label}] 심사 방향 확인 중", "확인 중" in txt(page, "#verdict"), txt(page, "#verdict"))

    # ① 고지사항
    page.locator('#p1 .item[data-id="a1"] .yn-b[data-v="y"]').click()
    page.wait_for_timeout(200)
    check(f"[{label}] 예 → 진행 표시", txt(page, "#noticeProg") == "1 / 12 확인", txt(page, "#noticeProg"))
    check(f"[{label}] 예 → 청약 보류 안내", "청약 보류" in txt(page, "#verdict"), txt(page, "#verdict"))
    check(f"[{label}] 예 버튼 눌림 표시",
          page.locator('#p1 .item[data-id="a1"] .yn-b[data-v="y"]').get_attribute("aria-pressed") == "true")

    # ② 보장 공백
    page.click('.tab[data-tab="2"]')
    page.wait_for_timeout(250)
    page.locator("#ageChips .chip").nth(3).click()
    page.locator('#silChips .chip[data-sil="4"]').click()
    page.locator('#covList .mb[data-cov="cancer"][data-v="80"]').click()
    page.locator('#covList .mb[data-cov="care"][data-v="none"]').click()
    page.wait_for_timeout(250)
    check(f"[{label}] 연령대 선택", page.locator("#ageChips .chip[aria-pressed='true']").count() == 1)
    check(f"[{label}] 핵심 상담 포인트", "신의료기술" in txt(page, "#covPoints"), txt(page, "#covPoints")[:80])

    # ③ 연령별 질환
    page.click('.tab[data-tab="3"]')
    page.wait_for_timeout(250)
    check(f"[{label}] 연령별 질환 10위", page.locator("#rankList > *").count() >= 10,
          page.locator("#rankList > *").count())
    check(f"[{label}] 사망원인 출처 표기", "국가데이터처" in txt(page, "#p3"), txt(page, "#p3")[:80])

    # ④ 상담 요약
    page.click('.tab[data-tab="4"]')
    page.wait_for_timeout(250)
    page.fill("#memoInput", "다음 상담 때 진단서 확인")
    page.wait_for_timeout(600)
    summary = txt(page, "#sumPreview")
    check(f"[{label}] 요약에 메모 반영", "다음 상담 때 진단서 확인" in summary, summary[:120])
    check(f"[{label}] 요약에 심사 방향", "청약 보류" in summary, summary[:120])
    check(f"[{label}] 후속 일정 버튼 있음", page.locator("#followBtn").count() == 1)
    page.click("#followBtn")
    page.wait_for_timeout(400)
    clip = page.evaluate("navigator.clipboard.readText()")
    check(f"[{label}] 후속 일정 복사 내용", "위 상담 내용으로 후속 일정을 잡아줘" in clip and "보험 상담 요약" in clip,
          clip[:80])
    check(f"[{label}] 복사 안내 토스트", "복사했습니다" in tcontent(page, "#toast"), tcontent(page, "#toast"))

    check(f"[{label}] 가로 스크롤 없음",
          page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"),
          page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]"))

    # PWA
    page.wait_for_timeout(500)
    sw = page.evaluate("""async () => {
        const r = await navigator.serviceWorker.getRegistration();
        return r ? {scope: r.scope, active: !!r.active} : null;
    }""")
    check(f"[{label}] service worker 등록", bool(sw and sw["active"]), sw)
    man = page.evaluate("""async () => {
        const r = await fetch('manifest.json');
        return {status: r.status, body: await r.json()};
    }""")
    check(f"[{label}] manifest 200", man["status"] == 200, man["status"])
    check(f"[{label}] manifest 아이콘 4종", len(man["body"].get("icons", [])) == 4, man["body"].get("icons"))
    for f in ("icon.svg", "icon-192.png", "icon-512.png", "icon-512-maskable.png"):
        st = page.evaluate(f"async () => (await fetch('{f}')).status")
        check(f"[{label}] {f} 200", st == 200, st)

    # 새로고침 유지
    page.reload(wait_until="load")
    page.wait_for_timeout(600)
    page.click('.tab[data-tab="1"]')
    page.wait_for_timeout(250)
    check(f"[{label}] 새로고침 후 고지 진행 유지", txt(page, "#noticeProg") == "1 / 12 확인", txt(page, "#noticeProg"))
    page.click('.tab[data-tab="4"]')
    page.wait_for_timeout(250)
    check(f"[{label}] 새로고침 후 메모 유지", "다음 상담 때 진단서 확인" in page.input_value("#memoInput"),
          page.input_value("#memoInput"))
    check(f"[{label}] 새로고침 후 console 오류 0", not errs["console"], errs["console"][:3])

    # 오프라인
    page.wait_for_timeout(400)
    errs["offline"] = True
    ctx.set_offline(True)
    try:
        page.reload(wait_until="load", timeout=15000)
        page.wait_for_timeout(600)
        check(f"[{label}] 오프라인에서 열림", txt(page, ".brand h1") == "보험 상담 도우미", txt(page, ".brand h1"))
        page.click('.tab[data-tab="1"]')
        page.wait_for_timeout(250)
        check(f"[{label}] 오프라인에서 자료 유지", txt(page, "#noticeProg") == "1 / 12 확인", txt(page, "#noticeProg"))
    except Exception as e:  # noqa: BLE001
        check(f"[{label}] 오프라인에서 열림", False, str(e)[:160])
    ctx.set_offline(False)
    errs["offline"] = False
    print(f"[{label}] 오프라인 중 중단된 요청: {errs['failed_offline']}", flush=True)
    print(f"[{label}] 새로고침으로 취소된 요청: {errs['aborted']}", flush=True)

    shot = os.path.join(OUT, f"screenshot-{label.lower()}.png")
    page.screenshot(path=shot, full_page=True)
    print("screenshot:", shot, flush=True)

    # 오프라인 요청 실패는 정상이므로 그 전에 모은 것만 본다
    check(f"[{label}] 온라인 요청 실패 0", not errs["failed"], errs["failed"][:3])
    browser.close()


def main():
    srv = serve()
    try:
        with sync_playwright() as p:
            run(p, "Mobile", 390, 844, True)
            run(p, "PC", 1280, 800, False)
    finally:
        srv.shutdown()
    ok = sum(1 for _, c in RESULTS if c)
    print(f"\n결과: {ok}/{len(RESULTS)} 통과", flush=True)
    if ok != len(RESULTS):
        print("실패:", [n for n, c in RESULTS if not c], flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
