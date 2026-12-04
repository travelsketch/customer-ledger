#!/usr/bin/env python3
"""실서버 점검: https://travelsketch.github.io/customer-ledger/yongwoo-consult/

- 모든 파일 HTTP 200 (index.html · manifest · sw.js · 아이콘 4종)
- 모바일 390x844 / PC 1280x800 실제 접속: 화면·기능·콘솔 오류
- 새로고침 후 localStorage 유지, service worker 활성화
- 배포본 HTML 에 `prompt:` 같은 미니앱 전용 링크가 없는지
실행: python3 apps/yongwoo-consult/test/live-test.py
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

URL = "https://travelsketch.github.io/customer-ledger/yongwoo-consult/"
OUT = os.path.abspath(os.path.dirname(__file__))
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
    check(f"[{label}] 제목", page.title() == "보험 상담 도우미", page.title())
    check(f"[{label}] 고지사항 12항목", page.locator("#p1 .item").count() == 12,
          page.locator("#p1 .item").count())
    check(f"[{label}] '후속 일정 잡기' 버튼", page.locator("#followBtn").count() == 1)
    check(f"[{label}] prompt: 링크 없음", page.locator('a[href^="prompt:"]').count() == 0,
          page.locator('a[href^="prompt:"]').count())

    page.locator('#p1 .item[data-id="a1"] .yn-b[data-v="y"]').click()
    page.wait_for_timeout(250)
    check(f"[{label}] 예 → 진행 표시", txt(page, "#noticeProg") == "1 / 12 확인", txt(page, "#noticeProg"))
    check(f"[{label}] 예 → 심사 방향", "청약 보류" in txt(page, "#verdict"), txt(page, "#verdict"))

    page.click('.tab[data-tab="4"]')
    page.wait_for_timeout(300)
    page.fill("#memoInput", "실서버 확인 메모")
    page.wait_for_timeout(500)
    page.click("#followBtn")
    page.wait_for_timeout(400)
    clip = page.evaluate("navigator.clipboard.readText()")
    check(f"[{label}] 후속 일정 복사", "위 상담 내용으로 후속 일정을 잡아줘" in clip, clip[:80])
    check(f"[{label}] 복사 토스트", "복사했습니다" in tcontent(page, "#toast"), tcontent(page, "#toast"))

    page.reload(wait_until="load")
    page.wait_for_timeout(1200)
    page.click('.tab[data-tab="1"]')
    page.wait_for_timeout(250)
    check(f"[{label}] 새로고침 후 유지", txt(page, "#noticeProg") == "1 / 12 확인", txt(page, "#noticeProg"))

    sw = page.evaluate("""async () => {
        const r = await navigator.serviceWorker.getRegistration();
        return r ? {scope: r.scope, active: !!r.active} : null;
    }""")
    check(f"[{label}] service worker 활성", bool(sw and sw["active"]), sw)
    man = page.evaluate("""async () => {
        const r = await fetch('manifest.json');
        return {status: r.status, body: await r.json()};
    }""")
    check(f"[{label}] manifest 정상", man["status"] == 200 and man["body"]["name"] == "YW보험상담도우미",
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
    for f in ("manifest.json", "sw.js", "icon.svg", "icon-192.png", "icon-512.png", "icon-512-maskable.png"):
        s, _ = http(URL + f)
        check(f"{f} 200", s == 200, s)
    check("배포본에 prompt: 링크 없음", "prompt:" not in html.replace(".btn-prompt", "").replace("btn-prompt", ""), "")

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
