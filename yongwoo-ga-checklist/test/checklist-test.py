#!/usr/bin/env python3
"""Playwright 점검: 용우GA업무체크리스트 (PWA)

- 모바일 390x844 / PC 1280x800 : 렌더링·탭·기능·레이아웃·콘솔 오류
- 오늘 루틴 체크, 오늘만 할 일 추가, 월간 고정 업무 체크, 고객·청약 카드
- 공개 배포본에 실명 고객 정보가 없는지 확인 (이름은 실행 시 GAC_PRIVATE_NAMES 로 넘김)
- '오늘 업무 복사' → 체크 현황 + 정리 요청 문구 클립보드 복사
- 새로고침·오프라인 후에도 localStorage 유지
- manifest·아이콘·service worker 응답과 오프라인 재접속
실행: python3 apps/yongwoo-ga-checklist/test/checklist-test.py
"""
import functools
import http.server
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
PORT = 8942
BASE = f"http://127.0.0.1:{PORT}/"
URL = BASE + "index.html"
# 공개 저장소에 실명을 남기지 않도록, 점검할 이름은 실행할 때 환경변수로 넘긴다.
#   GAC_PRIVATE_NAMES="이름1,이름2,이름3" python3 checklist-test.py
NAMES = [n.strip() for n in os.environ.get("GAC_PRIVATE_NAMES", "").split(",") if n.strip()]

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
    errs = {"console": [], "page": [], "failed": [], "failed_offline": [], "aborted": [], "offline": False}
    page.on("console", lambda m: errs["console"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errs["page"].append(str(e)))

    def on_failed(r):
        line = r.url + " :: " + str(r.failure)
        if "ERR_ABORTED" in str(r.failure):
            errs["aborted"].append(line)
        else:
            errs["failed_offline" if errs["offline"] else "failed"].append(line)
    page.on("requestfailed", on_failed)

    resp = page.goto(URL, wait_until="load", timeout=30000)
    page.wait_for_timeout(700)
    check(f"[{label}] 서버 응답 200", resp and resp.status == 200, resp and resp.status)
    check(f"[{label}] 제목", page.title() == "GA 업무 체크리스트", page.title())
    check(f"[{label}] 헤더 이름", txt(page, ".brand h1") == "GA 업무 체크리스트", txt(page, ".brand h1"))
    check(f"[{label}] 오늘 루틴 4개", page.locator("#routineList .row").count() == 4,
          page.locator("#routineList .row").count())
    check(f"[{label}] 루틴 진행 0 / 4", txt(page, "#routineProg") == "0 / 4", txt(page, "#routineProg"))

    # 실명 고객 정보가 화면에도, 저장소에도 없어야 한다
    body = page.evaluate("document.body.innerText")
    for n in NAMES:
        check(f"[{label}] 실명 '{n}' 없음", n not in body)

    # 오늘 루틴 체크
    page.locator("#routineList .row").first.click()
    page.wait_for_timeout(250)
    check(f"[{label}] 루틴 체크 → 1 / 4", txt(page, "#routineProg") == "1 / 4", txt(page, "#routineProg"))
    check(f"[{label}] 체크 표시", page.locator("#routineList .row.done").count() == 1)

    # 오늘만 할 일 추가
    page.fill("#todoInput", "갱신 고객 전화")
    page.click('.addrow[data-act="add-todo"] .addbtn')
    page.wait_for_timeout(300)
    check(f"[{label}] 할 일 추가", "갱신 고객 전화" in txt(page, "#todoList"), txt(page, "#todoList"))

    # 월간 고정 업무
    page.click('[data-act="tab"][data-tab="month"]')
    page.wait_for_timeout(300)
    month_txt = txt(page, "#monthList")
    check(f"[{label}] 월간 20일 항목", "가족·고객 보험료 카드결제 확인 (예시)" in month_txt, month_txt[:120])
    check(f"[{label}] 월간 23일 항목", "고객 보험료 카드결제 확인 (예시)" in month_txt, month_txt[:120])
    page.locator("#monthList .mrow").first.click()
    page.wait_for_timeout(250)
    check(f"[{label}] 월간 체크", txt(page, "#monthProg") == "1 / 4", txt(page, "#monthProg"))

    # 고객·청약
    page.click('[data-act="tab"][data-tab="cust"]')
    page.wait_for_timeout(300)
    cust_txt = txt(page, "#custGrid")
    check(f"[{label}] 고객 예시 카드", "고객 A" in cust_txt and "고객 자동차보험 갱신 예정 (예시)" in cust_txt,
          cust_txt[:160])
    check(f"[{label}] 생보 미입금 이월건", "생보 미입금 이월건" in cust_txt, cust_txt[:160])

    # 오늘 업무 복사
    page.click('[data-act="tab"][data-tab="day"]')
    page.wait_for_timeout(250)
    page.click("#briefBtn")
    page.wait_for_timeout(400)
    clip = page.evaluate("navigator.clipboard.readText()")
    check(f"[{label}] 오늘 업무 복사 내용", "위 체크리스트 기준으로 오늘 챙길 일을 정리해줘" in clip and "GA 업무 체크리스트" in clip,
          clip[:100])
    check(f"[{label}] 복사 안내 토스트", "복사했습니다" in tcontent(page, "#toastMsg"), tcontent(page, "#toastMsg"))

    check(f"[{label}] 가로 스크롤 없음",
          page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"),
          page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]"))

    # PWA
    page.wait_for_timeout(400)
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
    page.wait_for_timeout(700)
    page.click('[data-act="tab"][data-tab="day"]')
    page.wait_for_timeout(250)
    check(f"[{label}] 새로고침 후 루틴 유지", txt(page, "#routineProg") == "1 / 4", txt(page, "#routineProg"))
    check(f"[{label}] 새로고침 후 할 일 유지", "갱신 고객 전화" in txt(page, "#todoList"), txt(page, "#todoList"))
    page.click('[data-act="tab"][data-tab="month"]')
    page.wait_for_timeout(250)
    check(f"[{label}] 새로고침 후 월간 체크 유지", txt(page, "#monthProg") == "1 / 4", txt(page, "#monthProg"))
    check(f"[{label}] 새로고침 후 console 오류 0", not errs["console"], errs["console"][:3])

    # 오프라인
    page.wait_for_timeout(400)
    errs["offline"] = True
    ctx.set_offline(True)
    try:
        page.reload(wait_until="load", timeout=15000)
        page.wait_for_timeout(700)
        check(f"[{label}] 오프라인에서 열림", txt(page, ".brand h1") == "GA 업무 체크리스트", txt(page, ".brand h1"))
        page.click('[data-act="tab"][data-tab="day"]')
        page.wait_for_timeout(250)
        check(f"[{label}] 오프라인에서 자료 유지", txt(page, "#routineProg") == "1 / 4", txt(page, "#routineProg"))
    except Exception as e:  # noqa: BLE001
        check(f"[{label}] 오프라인에서 열림", False, str(e)[:160])
    ctx.set_offline(False)
    errs["offline"] = False
    print(f"[{label}] 오프라인 중 중단된 요청: {errs['failed_offline']}", flush=True)
    print(f"[{label}] 새로고침으로 취소된 요청: {errs['aborted']}", flush=True)

    shot = os.path.join(OUT, f"screenshot-{label.lower()}.png")
    page.screenshot(path=shot, full_page=True)
    print("screenshot:", shot, flush=True)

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
