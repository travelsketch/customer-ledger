#!/usr/bin/env python3
"""실서버 점검: https://travelsketch.github.io/customer-ledger/yw-minutes/
- 모바일 390x844 / PC 1280x800 실제 접속, 렌더링·기능·콘솔 오류
- 구글 로그인/드라이브 실호출은 하지 않고, 연결 전 화면(미연결)만 확인합니다.
"""
import os

from playwright.sync_api import sync_playwright

URL = "https://travelsketch.github.io/customer-ledger/yw-minutes/"
BASE = URL
OUT = os.path.dirname(os.path.abspath(__file__))
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), "" if cond else str(detail)))
    print(("[PASS] " if cond else "[FAIL] ") + name + ("" if cond else "  :: " + str(detail)), flush=True)


SAMPLE = {
    "host": "한빛향우회 사무국",
    "title": "배포 확인용 회의록",
    "date": "2026-12-04",
    "time": "14:00",
    "attendees": "홍길동, 김철수\n이영희",
    "topic": "배포 점검",
    "content": "1. 실서버 점검\n2. 인쇄 확인",
    "etc": "점검용 자료입니다.",
    "author": "홍길동",
}


def run(b, name, vp, mobile):
    ctx = b.new_context(viewport=vp, locale="ko-KR", accept_downloads=True,
                        permissions=["clipboard-read", "clipboard-write"])
    page = ctx.new_page()
    errors = {"console": [], "page": [], "failed": []}
    page.on("console", lambda m: errors["console"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors["page"].append(str(e)))
    page.on("requestfailed", lambda r: errors["failed"].append(r.url + " :: " + str(r.failure)))
    resp = page.goto(URL, wait_until="domcontentloaded")
    page.wait_for_timeout(1500)

    check(f"[{name}] HTTP 200", resp is not None and resp.status == 200, resp.status if resp else None)
    check(f"[{name}] 제목 YW회의록", page.title() == "YW회의록", page.title())
    check(f"[{name}] 헤더 표시", page.is_visible(".appbar"))
    check(f"[{name}] 알약 메뉴 5개", page.locator(".menubar .pill").count() == 5)
    check(f"[{name}] 입력 항목 9개", all(page.locator("#" + i).count() == 1 for i in
                                       ["f_host", "f_title", "f_date", "f_time", "f_attendees",
                                        "f_count", "f_topic", "f_content", "f_etc", "f_author"]))
    check(f"[{name}] 구글 미연결 표시", page.text_content("#drivePill") == "미연결", page.text_content("#drivePill"))
    overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    check(f"[{name}] 가로 넘침 없음", overflow <= 1, overflow)

    if mobile:
        check(f"[{name}] 1단 배치", page.locator(".col-right").bounding_box()["y"] >
              page.locator(".col-left").bounding_box()["y"])
    else:
        left = page.locator(".col-left").bounding_box()
        right = page.locator(".col-right").bounding_box()
        check(f"[{name}] 2단 배치", right["x"] > left["x"] + left["width"] - 2)

    # 입력 → 저장 → 미리보기
    for k, v in SAMPLE.items():
        page.fill("#f_" + k, v)
    page.wait_for_timeout(300)
    check(f"[{name}] 참석자수 자동 3", page.input_value("#f_count") == "3", page.input_value("#f_count"))
    page.click("#saveBtn")
    page.wait_for_timeout(700)
    check(f"[{name}] 저장 후 목록", page.locator(".mi").count() >= 1, page.locator(".mi").count())
    check(f"[{name}] 미리보기 표", page.locator("#previewWrap .paper table").count() == 1)
    heads = page.evaluate("() => Array.from(document.querySelectorAll('#previewWrap th')).map(t=>t.textContent.trim())")
    check(f"[{name}] 양식 8행", all(h in heads for h in ["주관/주최", "회의명", "일자/시간", "참석자",
                                                        "회의주제", "회의내용", "기타", "작성자"]), heads)
    check(f"[{name}] 미리보기 내용", SAMPLE["title"] in page.text_content("#previewWrap"))

    # 공유(클립보드 대체 경로 확인)
    page.evaluate("() => { try{ delete navigator.share; }catch(e){} }")
    page.click("#shareBtn")
    page.wait_for_timeout(600)
    clip = page.evaluate("() => navigator.clipboard.readText()")
    check(f"[{name}] 공유(클립보드)", "[회의록]" in (clip or "") and SAMPLE["title"] in (clip or ""), (clip or "")[:120])

    # 인쇄
    page.evaluate("() => { window.__printed = 0; window.print = function(){ window.__printed++; }; }")
    page.click("#printPrev")
    page.wait_for_timeout(600)
    check(f"[{name}] 인쇄 호출", page.evaluate("() => window.__printed") == 1)
    check(f"[{name}] 인쇄용 양식", page.locator("#printRoot .paper table").count() == 1)

    # JSON 백업
    with page.expect_download(timeout=15000) as dl:
        page.click("#backupBtn")
    d = dl.value
    check(f"[{name}] JSON 백업 파일", d.suggested_filename.startswith("YW회의록-백업-"), d.suggested_filename)

    # 정적 파일
    for path in ["manifest.webmanifest", "sw.js", "icon.svg", "icon-192.png", "icon-512.png", "icon-512-maskable.png"]:
        r = page.request.get(BASE + path)
        check(f"[{name}] {path} 200", r.status == 200, r.status)
    m = page.evaluate("async () => { const r = await fetch('./manifest.webmanifest'); return await r.json(); }")
    check(f"[{name}] manifest 이름", m.get("name") == "YW회의록" and m.get("short_name") == "YW회의록")
    check(f"[{name}] manifest 아이콘", len(m.get("icons", [])) == 4)
    check(f"[{name}] 서비스워커", page.evaluate(
        "async () => (await navigator.serviceWorker.getRegistrations()).length") >= 1)

    check(f"[{name}] 콘솔 오류 0", not errors["console"] and not errors["page"],
          errors["console"][:3] + errors["page"][:3])
    page.screenshot(path=os.path.join(OUT, f"live-{name}.png"), full_page=mobile)
    ctx.close()


def main():
    with sync_playwright() as p:
        b = p.chromium.launch()
        run(b, "mobile", {"width": 390, "height": 844}, True)
        run(b, "pc", {"width": 1280, "height": 800}, False)
        b.close()
    total = len(RESULTS)
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    print(f"\n=== {passed}/{total} 통과 ===")
    if passed != total:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
