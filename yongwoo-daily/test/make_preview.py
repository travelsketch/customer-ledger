#!/usr/bin/env python3
"""미리보기 그림 만들기 — 모바일 390x844 / PC 1280x800 화면을 PNG로 남긴다.
(공개 저장소에 올라가므로 개인 정보가 아닌 일반 예시만 넣는다.)
실행: python3 apps/yongwoo-daily/test/make_preview.py
"""
import functools
import http.server
import os
import threading

from playwright.sync_api import sync_playwright

APP = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.abspath(os.path.dirname(__file__))
PORT = 8932
URL = f"http://127.0.0.1:{PORT}/index.html"


def sample(page):
    """일반적인 예시 몇 개를 넣어 화면을 채운다."""
    page.click("#fixedManageBtn")
    page.fill("#fxTime", "07:30")
    page.fill("#fxText", "아침 스트레칭")
    page.click('#fxForm button[type="submit"]')
    page.wait_for_timeout(150)
    page.click("#fixedManageBtn")

    page.fill("#evTime", "14:00")
    page.fill("#evText", "팀 미팅")
    page.click('#evForm button[type="submit"]')
    page.wait_for_timeout(150)

    page.fill("#todoText", "주간 보고 정리")
    page.click('#todoForm button[type="submit"]')
    page.wait_for_timeout(150)

    page.click('#routineList .check-item:has-text("유튜브")')
    page.click('#routineList .check-item:has-text("블로그")')
    page.click('#todoList .check-item:has-text("주간 보고 정리")')
    page.wait_for_timeout(200)

    page.fill("#alwaysText", "정기 점검 항목 확인")
    page.click('#alwaysForm button[type="submit"]')
    page.wait_for_timeout(150)
    page.click('#alwaysList .check-item:has-text("정기 점검 항목 확인")')
    page.wait_for_timeout(200)


def run(p, label, width, height, mobile):
    browser = p.chromium.launch()
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=2 if mobile else 1,
        is_mobile=mobile, has_touch=mobile, locale="ko-KR", timezone_id="Asia/Seoul",
    )
    page = ctx.new_page()
    page.goto(URL, wait_until="load")
    page.wait_for_timeout(300)
    sample(page)
    page.click('[data-act="today"]')
    page.wait_for_timeout(300)
    page.evaluate("window.scrollTo(0,0)")
    page.wait_for_timeout(200)
    path = os.path.join(OUT, f"preview-{'mobile' if mobile else 'pc'}.png")
    page.screenshot(path=path, full_page=True)
    print("saved", path)
    # 동기화 안내 시트
    page.click("#driveBtn")
    page.wait_for_timeout(250)
    page.screenshot(path=os.path.join(OUT, f"preview-{'mobile' if mobile else 'pc'}-drive.png"))
    ctx.close()
    browser.close()


def main():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=APP)
    http.server.SimpleHTTPRequestHandler.log_message = lambda *a, **k: None
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        run(p, "모바일", 390, 844, True)
        run(p, "PC", 1280, 800, False)
    httpd.shutdown()


if __name__ == "__main__":
    main()
