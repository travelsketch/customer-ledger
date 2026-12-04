#!/usr/bin/env python3
"""실서버 점검: https://travelsketch.github.io/customer-ledger/yongwoo-ga-checklist/

- 모든 파일 HTTP 200 (index.html · manifest · sw.js · 아이콘 4종)
- 모바일 390x844 / PC 1280x800 실제 접속: 화면·기능·콘솔 오류
- 새로고침 후 localStorage 유지, service worker 활성화
- 공개 배포본에 실명 고객 정보가 없는지 — HTML 원문·화면·localStorage (이름은 GAC_PRIVATE_NAMES 로 넘김)
실행: python3 apps/yongwoo-ga-checklist/test/live-test.py
"""
import os
import urllib.request
from pathlib import Path

_DEPS = Path("/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu")
if _DEPS.is_dir():
    os.environ["LD_LIBRARY_PATH"] = str(_DEPS) + (
        ":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else ""
    )

from playwright.sync_api import sync_playwright

URL = "https://travelsketch.github.io/customer-ledger/yongwoo-ga-checklist/"
OUT = os.path.abspath(os.path.dirname(__file__))
# 공개 저장소에 실명을 남기지 않도록, 점검할 이름은 실행할 때 환경변수로 넘긴다.
#   GAC_PRIVATE_NAMES="이름1,이름2,이름3" python3 live-test.py
NAMES = [n.strip() for n in os.environ.get("GAC_PRIVATE_NAMES", "").split(",") if n.strip()]
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else f"  <<< {detail}"), flush=True)


def http(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (yongwoo-verify)"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.status, r.read()


def txt(page, sel):
    try:
        return page.locator(sel).first.inner_text().strip()
    except Exception as e:  # noqa: BLE001
        return f"<error: {e}>"


def tcontent(page, sel):
    return page.eval_on_selector(sel, "el => (el.textContent || '').trim()")


def run(p, label, width, height, mobile):
    print(f"\n===== {label} ({width}x{height}) =====", flush=True)
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={"width": width, "height": height},
                              device_scale_factor=2 if mobile else 1,
                              is_mobile=mobile, has_touch=mobile, locale="ko-KR",
                              timezone_id="Asia/Seoul")
    ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin="https://travelsketch.github.io")
    page = ctx.new_page()
    errs = {"console": [], "page": [], "failed": []}
    page.on("console", lambda m: errs["console"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errs["page"].append(str(e)))
    page.on("requestfailed", lambda r: errs["failed"].append(r.url + " :: " + str(r.failure))
            if "ERR_ABORTED" not in str(r.failure) else None)

    resp = page.goto(URL, wait_until="load", timeout=60000)
    page.wait_for_timeout(1500)
    check(f"[{label}] 서버 응답 200", resp and resp.status == 200, resp and resp.status)
    check(f"[{label}] 제목", page.title() == "GA 업무 체크리스트", page.title())
    check(f"[{label}] 오늘 루틴 4개", page.locator("#routineList .row").count() == 4,
          page.locator("#routineList .row").count())

    if NAMES:
        body = page.evaluate("document.body.innerText")
        for i, n in enumerate(NAMES, 1):
            check(f"[{label}] 실명 {i}번 화면에 없음", n not in body)
    else:
        print(f"[{label}] SKIP 실명 확인 (GAC_PRIVATE_NAMES 미지정)", flush=True)
    if NAMES:
        store = page.evaluate("JSON.stringify(localStorage)")
        for i, n in enumerate(NAMES, 1):
            check(f"[{label}] 실명 {i}번 저장소에 없음", n not in store)

    page.locator("#routineList .row").first.click()
    page.wait_for_timeout(250)
    check(f"[{label}] 루틴 체크", txt(page, "#routineProg") == "1 / 4", txt(page, "#routineProg"))

    page.click('[data-act="tab"][data-tab="month"]')
    page.wait_for_timeout(300)
    m = txt(page, "#monthList")
    check(f"[{label}] 20일 예시 항목", "가족·고객 보험료 카드결제 확인 (예시)" in m, m[:100])
    check(f"[{label}] 23일 예시 항목", "고객 보험료 카드결제 확인 (예시)" in m, m[:100])

    page.click('[data-act="tab"][data-tab="cust"]')
    page.wait_for_timeout(300)
    check(f"[{label}] 고객 A 예시 카드", "고객 A" in txt(page, "#custGrid"), txt(page, "#custGrid")[:100])

    page.click('[data-act="tab"][data-tab="day"]')
    page.wait_for_timeout(250)
    page.click("#briefBtn")
    page.wait_for_timeout(400)
    clip = page.evaluate("navigator.clipboard.readText()")
    check(f"[{label}] 오늘 업무 복사", "위 체크리스트 기준으로 오늘 챙길 일을 정리해줘" in clip, clip[:100])
    check(f"[{label}] 복사 토스트", "복사했습니다" in tcontent(page, "#toastMsg"), tcontent(page, "#toastMsg"))

    page.reload(wait_until="load")
    page.wait_for_timeout(1200)
    page.click('[data-act="tab"][data-tab="day"]')
    page.wait_for_timeout(250)
    check(f"[{label}] 새로고침 후 유지", txt(page, "#routineProg") == "1 / 4", txt(page, "#routineProg"))

    sw = page.evaluate("""async () => {
        const r = await navigator.serviceWorker.getRegistration();
        return r ? {scope: r.scope, active: !!r.active} : null;
    }""")
    check(f"[{label}] service worker 활성", bool(sw and sw["active"]), sw)
    man = page.evaluate("""async () => {
        const r = await fetch('manifest.json');
        return {status: r.status, body: await r.json()};
    }""")
    check(f"[{label}] manifest 정상", man["status"] == 200 and man["body"]["name"] == "용우GA업무체크리스트",
          man["body"].get("name"))
    check(f"[{label}] 가로 스크롤 없음",
          page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))
    check(f"[{label}] console 오류 0", not errs["console"], errs["console"][:3])
    check(f"[{label}] 요청 실패 0", not errs["failed"], errs["failed"][:3])

    page.screenshot(path=os.path.join(OUT, f"live-{label.lower()}.png"))
    browser.close()


def main():
    st, body = http(URL)
    check("index.html 200", st == 200, st)
    html = body.decode("utf-8", "replace")
    if NAMES:
        for i, n in enumerate(NAMES, 1):
            check(f"배포본 HTML 에 실명 {i}번 없음", n not in html)
    else:
        print("SKIP 배포본 HTML 실명 확인 (GAC_PRIVATE_NAMES 미지정)", flush=True)
    for f in ("manifest.json", "sw.js", "icon.svg", "icon-192.png", "icon-512.png", "icon-512-maskable.png"):
        s, _ = http(URL + f)
        check(f"{f} 200", s == 200, s)

    with sync_playwright() as p:
        run(p, "Mobile", 390, 844, True)
        run(p, "PC", 1280, 800, False)
    ok = sum(1 for _, c in RESULTS if c)
    print(f"\n결과: {ok}/{len(RESULTS)} 통과", flush=True)
    if ok != len(RESULTS):
        print("실패:", [n for n, c in RESULTS if not c], flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
