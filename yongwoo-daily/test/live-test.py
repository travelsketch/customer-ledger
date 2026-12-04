#!/usr/bin/env python3
"""실서버 점검: https://travelsketch.github.io/customer-ledger/yongwoo-daily/
- 모바일 390x844 / PC 1280x800 실제 접속, 렌더링·기능·콘솔 오류
- 구글 로그인/드라이브 실호출은 하지 않고, 연결 전 화면(미연결)만 확인한다.
"""
import os
import time

from playwright.sync_api import sync_playwright

URL = "https://travelsketch.github.io/customer-ledger/yongwoo-daily/"
OUT = os.path.abspath(os.path.dirname(__file__))
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else f"  <<< {detail}"), flush=True)


def txt(page, sel):
    try:
        return page.locator(sel).inner_text().strip()
    except Exception as e:  # noqa: BLE001
        return f"<error: {e}>"


def run(p, label, width, height, mobile):
    print(f"\n===== {label} ({width}x{height}) =====", flush=True)
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={"width": width, "height": height},
                              device_scale_factor=2 if mobile else 1,
                              is_mobile=mobile, has_touch=mobile, locale="ko-KR",
                              timezone_id="Asia/Seoul")
    page = ctx.new_page()
    errors = {"console": [], "page": [], "failed": []}
    page.on("console", lambda m: errors["console"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors["page"].append(str(e)))
    page.on("requestfailed", lambda r: errors["failed"].append(r.url + " :: " + str(r.failure)))
    resp = page.goto(URL, wait_until="load", timeout=60000)
    page.wait_for_timeout(1200)

    check(f"[{label}] 서버 응답 200", resp.status == 200, resp.status)
    check(f"[{label}] 제목", page.title() == "용우매일일정표", page.title())
    check(f"[{label}] 헤더 이름", "용우매일일정표" in txt(page, ".brand-tx h1"), txt(page, ".brand-tx h1"))
    check(f"[{label}] 연동 버튼 문구", "구글 연동" in txt(page, "#driveTitle") and "캘린더" in txt(page, "#driveTitle"), txt(page, "#driveTitle"))
    check(f"[{label}] 달력 제목", "2026년 12월" in txt(page, "#calTitle"), txt(page, "#calTitle"))
    check(f"[{label}] 오늘 셀", page.locator(".cell.today").count() == 1)
    check(f"[{label}] 기본 루틴 3개", page.locator("#routineList .check-item").count() == 3,
          txt(page, "#routineList"))
    check(f"[{label}] 동기화 바 미연결", txt(page, "#drivePill") == "미연결", txt(page, "#drivePill"))
    check(f"[{label}] 백업 버튼", txt(page, "#backupBtn") == "📤 JSON 백업")
    check(f"[{label}] 가로 스크롤 없음",
          page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))
    sync_box = page.locator(".sync-card").bounding_box()
    cal_box = page.locator(".cal-card").bounding_box()
    check(f"[{label}] 동기화 바 달력 위", sync_box["y"] + sync_box["height"] <= cal_box["y"] + 2)

    # 기능 한 번씩
    page.click('[data-act="prev"]')
    check(f"[{label}] 이전 달", "2026년 11월" in txt(page, "#calTitle"), txt(page, "#calTitle"))
    page.click('[data-act="today"]')
    page.fill("#evText", "실서버 확인")
    page.click('#evForm button[type="submit"]')
    page.wait_for_timeout(250)
    check(f"[{label}] 일정 추가", "실서버 확인" in txt(page, "#eventList"), txt(page, "#eventList"))
    page.click('#eventList .ev:has-text("실서버 확인") .edit')
    page.wait_for_timeout(300)
    check(f"[{label}] 수정 시트", page.locator("#editSheet").is_visible() and page.input_value("#editText") == "실서버 확인")
    page.fill("#editText", "실서버 확인(수정)")
    page.fill("#editMemo", "메모 확인")
    page.click("#editSave")
    page.wait_for_timeout(300)
    check(f"[{label}] 일정 수정 저장", "실서버 확인(수정)" in txt(page, "#eventList")
          and "메모 확인" in txt(page, "#eventList"), txt(page, "#eventList"))
    check(f"[{label}] 사진·파일 버튼", page.locator('[data-act="pick-media"]').count() == 1
          and page.locator('[data-act="pick-file"]').count() == 1)
    page.click('[data-act="print-open"]')
    page.wait_for_timeout(500)
    check(f"[{label}] 인쇄 미리보기", page.locator("#printModal").is_visible()
          and page.locator("#printPreview .paper").count() == 1)
    check(f"[{label}] 인쇄 내용", "실서버 확인(수정)" in txt(page, "#printPreview"))
    page.click('[data-act="print-scope"][data-scope="month"]')
    page.wait_for_timeout(450)
    check(f"[{label}] 이번 달 인쇄 표", page.locator("#printPreview .pp-cal").count() == 1)
    page.click('[data-act="print-close"]')
    page.wait_for_timeout(200)
    page.click('#eventList .ev:has-text("실서버 확인") .del')
    page.wait_for_timeout(250)
    page.click("#toastUndo")
    page.wait_for_timeout(200)
    check(f"[{label}] 삭제 되돌리기", "실서버 확인" in txt(page, "#eventList"))
    page.click("#driveBtn")
    page.wait_for_timeout(250)
    check(f"[{label}] 연결 안내 시트", page.locator("#driveSheet").is_visible())
    page.click('[data-act="drive-close"]')
    page.wait_for_timeout(200)

    man = page.evaluate("""async () => {
        const r = await fetch('./manifest.json'); const j = await r.json();
        return [r.status, j.short_name, j.display];
      }""")
    check(f"[{label}] manifest", man[0] == 200 and man[1] == "용우매일일정표" and man[2] == "standalone", man)
    reg = page.evaluate("() => navigator.serviceWorker.getRegistration().then(r => !!r)")
    check(f"[{label}] 서비스 워커", bool(reg))
    page.wait_for_timeout(400)
    shot = os.path.join(OUT, f"live-{'mobile' if mobile else 'pc'}.png")
    page.screenshot(path=shot, full_page=True)
    print("  screenshot:", shot)

    check(f"[{label}] 콘솔 에러 0건", len(errors["console"]) == 0, errors["console"])
    check(f"[{label}] 페이지 오류 0건", len(errors["page"]) == 0, errors["page"])
    check(f"[{label}] 네트워크 실패 0건", len(errors["failed"]) == 0, errors["failed"])
    ctx.close()
    browser.close()


def main():
    with sync_playwright() as p:
        run(p, "모바일", 390, 844, True)
        run(p, "PC", 1280, 800, False)
    total = len(RESULTS)
    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"\n실서버 결과: {passed}/{total} 통과")
    if passed != total:
        print("실패: " + ", ".join(n for n, ok in RESULTS if not ok))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
