"""YW오목 화면·동작 검증 (Playwright).

로컬 서버(저장소 루트)를 띄워 모바일 390×844 와 PC 1280×800 에서 확인합니다.

    python3 yongwoo-omok/test/ui-test.py            # 로컬
    python3 yongwoo-omok/test/ui-test.py --keep     # 실패해도 브라우저 닫기 전 멈춤 없음

확인 항목: 콘솔 오류 0건, 판 크기(모바일 가로폭 대비), 13×13 판, 착수·차례,
삼삼 금수 표시·차단, 승리 화면, AI 응수, 무르기·힌트, 설정, 전적, PWA·오프라인.
"""
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from serve import start_server  # noqa: E402

from playwright.sync_api import sync_playwright  # noqa: E402

PORT = 8130
URL = f"http://127.0.0.1:{PORT}/yongwoo-omok/"
SHOTS = Path("/workspace/artifacts/yw-omok")
SHOTS.mkdir(parents=True, exist_ok=True)

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("  ok   " if ok else "  FAIL ") + name + ((" — " + str(detail)) if detail and not ok else ""))


def cell(page, x, y):
    """(x,y) 교차점의 화면 좌표(페이지 기준)."""
    box = page.locator("#board").bounding_box()
    c = page.evaluate("([x,y]) => window.ywOmok.cellCenter(x,y)", [x, y])
    return box["x"] + c["x"], box["y"] + c["y"]


def tap(page, x, y, delay=60):
    cx, cy = cell(page, x, y)
    page.mouse.click(cx, cy)
    page.wait_for_timeout(delay)


def state(page):
    return page.evaluate("() => ({h: window.ywOmok.state.history.length, turn: window.ywOmok.state.turn,"
                         " status: window.ywOmok.state.status, win: window.ywOmok.state.winner,"
                         " wl: (window.ywOmok.state.winLine||[]).length,"
                         " fb: window.ywOmok.state.forbidden.map(p=>p.join(',')),"
                         " hint: window.ywOmok.state.hint})")


def set_mode(page, mode="pp", level=None, color=None):
    page.click("#btnSettings")
    page.wait_for_timeout(120)
    page.click(f'.seg[data-group="mode"] button[data-value="{mode}"]')
    if level:
        page.click(f'.seg[data-group="level"] button[data-value="{level}"]')
    if color:
        page.click(f'.seg[data-group="myColor"] button[data-value="{color}"]')
    page.click("#btnStartGame")
    page.wait_for_timeout(200)


def new_context(browser, w, h, mobile):
    ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2,
                              is_mobile=mobile, has_touch=mobile)
    page = ctx.new_page()
    errors = []
    page.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))
    page.goto(URL, wait_until="networkidle")
    page.wait_for_timeout(500)
    return ctx, page, errors


def test_mobile(browser):
    print("\n[모바일 390×844]")
    ctx, page, errors = new_context(browser, 390, 844, True)
    page.screenshot(path=str(SHOTS / "mobile-start.png"))

    info = page.evaluate("""() => {
        const c = document.getElementById('board');
        const r = c.getBoundingClientRect();
        const g = window.ywOmok.geometry();
        return {vw: innerWidth, vh: innerHeight, w: r.width, h: r.height,
                gap: g.gap, pad: g.pad, size: g.size,
                scrollW: document.documentElement.scrollWidth,
                scrollH: document.documentElement.scrollHeight,
                top: r.top, bottom: r.bottom};
    }""")
    check("제목이 YW오목", page.title() == "YW오목", page.title())
    check("판이 정사각형", abs(info["w"] - info["h"]) <= 1, info)
    check("모바일 판이 가로폭의 90% 이상", info["w"] / info["vw"] >= 0.9, round(info["w"] / info["vw"], 3))
    check("13줄 격자 기하(12칸)", abs(info["pad"] * 2 + info["gap"] * 12 - info["size"]) < 1.5, info)
    check("가로 스크롤 없음", info["scrollW"] <= info["vw"], info["scrollW"])
    check("판이 화면 안에 들어옴(세로 스크롤 없음)", info["scrollH"] <= info["vh"] + 1, info["scrollH"])
    check("판 위아래가 화면 안", info["top"] > 0 and info["bottom"] <= info["vh"], info)

    # 판이 실제로 그려졌는지(나무색 픽셀)
    px = page.evaluate("""() => {
        const c = document.getElementById('board');
        const x = c.getContext('2d');
        const pts = [[0.5, 0.02], [0.3, 0.3], [0.62, 0.47], [0.8, 0.75], [0.5, 0.98]];
        return pts.map(p => Array.from(x.getImageData(Math.floor(c.width*p[0]), Math.floor(c.height*p[1]), 1, 1).data));
    }""")
    wood = [p for p in px if p[3] == 255 and p[0] > 180 and p[1] > 140]
    check("판이 그려져 있음(나무색)", len(wood) >= 3, px)

    # 2인 대전으로 착수 확인
    set_mode(page, "pp")
    st0 = state(page)
    check("2인 대전 시작: 빈 판", st0["h"] == 0 and st0["turn"] == 1, st0)
    check("차례 표시가 '흑 차례'", "흑 차례" in page.inner_text("#turnTx"), page.inner_text("#turnTx"))
    tap(page, 6, 6)
    st1 = state(page)
    check("6,6 착수 → 1수", st1["h"] == 1, st1)
    check("착수 뒤 백 차례", st1["turn"] == 2 and "백 차례" in page.inner_text("#turnTx"), st1)
    check("수 표시 1", page.inner_text("#moveNo") == "1", page.inner_text("#moveNo"))
    tap(page, 6, 6)
    check("이미 돌 있는 자리 무시", state(page)["h"] == 1, state(page))
    check("안내 문구(이미 돌)", "이미 돌이 있는 자리" in page.inner_text("#toast"), page.inner_text("#toast"))

    # 무르기
    page.click("#btnUndo")
    page.wait_for_timeout(150)
    check("무르기 → 0수", state(page)["h"] == 0, state(page))

    # 삼삼 금수 (흑 (4,6)(5,6) + (6,4)(6,5), 사이 백은 멀리)
    page.click("#btnNew")
    page.wait_for_timeout(150)
    seq = [(4, 6), (12, 0), (5, 6), (0, 12), (6, 4), (12, 12), (6, 5), (0, 0)]
    for (x, y) in seq:
        tap(page, x, y)
    st = state(page)
    check("삼삼 자리(6,6)이 금수로 계산됨", "6,6" in st["fb"], st["fb"])
    page.screenshot(path=str(SHOTS / "mobile-forbidden.png"))
    tap(page, 6, 6)
    st2 = state(page)
    check("금수 자리 클릭 차단(수 그대로)", st2["h"] == 8, st2)
    check("금수 안내 문구", "삼삼 금수 자리입니다" in page.inner_text("#toast"), page.inner_text("#toast"))
    page.wait_for_timeout(1800)

    # 승리 화면
    page.click("#btnNew")
    page.wait_for_timeout(150)
    seq = [(2, 2), (10, 10), (3, 2), (10, 11), (4, 2), (0, 10), (5, 2), (1, 10), (6, 2)]
    for (x, y) in seq:
        tap(page, x, y)
    page.wait_for_timeout(250)
    st = state(page)
    check("5목 승리 판정", st["status"] == "over" and st["win"] == 1 and st["wl"] >= 5, st)
    check("결과 카드 보임", page.is_visible("#resultCard"), "")
    check("결과 문구 '흑 승리'", "흑 승리" in page.inner_text("#resTitle"), page.inner_text("#resTitle"))
    page.screenshot(path=str(SHOTS / "mobile-win.png"))
    check("승리 5돌 표시", st["wl"] == 5, st["wl"])

    # 한 판 더
    page.click("#btnAgain")
    page.wait_for_timeout(200)
    check("한 판 더 → 빈 판", state(page)["h"] == 0, state(page))

    # 설정 시트
    page.click("#btnSettings")
    page.wait_for_timeout(200)
    check("설정 시트 열림", page.is_visible("#sheetModal"), "")
    page.screenshot(path=str(SHOTS / "mobile-settings.png"))
    page.click("#btnCloseSheet")
    page.wait_for_timeout(150)
    check("설정 시트 닫힘", not page.is_visible("#sheetModal"), "")

    # 규칙 창
    page.click("#btnHelp")
    page.wait_for_timeout(200)
    check("규칙 창 열림", page.is_visible("#helpModal"), "")
    check("규칙에 삼삼 설명", "삼삼" in page.inner_text("#helpModal"), "")
    page.click("#btnCloseHelp")
    page.wait_for_timeout(150)

    # 확인 착수
    page.click("#btnSettings")
    page.wait_for_timeout(120)
    page.click('.seg[data-group="confirm"] button[data-value="on"]')
    page.click("#btnStartGame")
    page.wait_for_timeout(200)
    tap(page, 6, 6)
    check("확인 착수: 첫 탭은 미리보기", page.evaluate("() => !!window.ywOmok.state.pending"), "")
    check("확인 착수: 아직 돌 없음", state(page)["h"] == 0, state(page))
    check("확인 바 보임", page.is_visible("#confirmBar"), "")
    page.screenshot(path=str(SHOTS / "mobile-confirm.png"))
    page.click("#btnConfirmPlace")
    page.wait_for_timeout(200)
    check("확인 착수: 착수 단추로 놓임", state(page)["h"] == 1, state(page))
    page.click("#btnSettings")
    page.wait_for_timeout(120)
    page.click('.seg[data-group="confirm"] button[data-value="off"]')
    page.click("#btnCloseSheet")
    page.wait_for_timeout(150)

    # 효과음
    page.click("#btnSound")
    page.wait_for_timeout(150)
    snd = page.evaluate("() => window.ywOmok.settings.sound")
    check("효과음 끄기", snd is False, snd)
    check("효과음 단추 라벨 바뀜", page.get_attribute("#btnSound", "aria-label") == "효과음 켜기",
          page.get_attribute("#btnSound", "aria-label"))
    page.click("#btnSound")
    page.wait_for_timeout(120)

    # 금수 설정: 흑만
    page.click("#btnSettings")
    page.wait_for_timeout(120)
    page.click('.seg[data-group="forbidMode"] button[data-value="black"]')
    page.click("#btnStartGame")
    page.wait_for_timeout(200)
    check("금수 설정 '흑만' 적용", page.evaluate("() => window.ywOmok.settings.forbidMode") == "black",
          page.evaluate("() => window.ywOmok.settings.forbidMode"))
    check("상단 요약이 '흑 삼삼 금수'", "흑 삼삼 금수" in page.inner_text("#barSub"), page.inner_text("#barSub"))
    # 백의 삼삼 자리는 금수가 아니므로 그대로 둘 수 있어야 합니다.
    for (x, y) in [(0, 0), (4, 6), (0, 1), (5, 6), (0, 2), (6, 4), (0, 3), (6, 5), (12, 12)]:
        tap(page, x, y)
    stw = state(page)
    check("'흑만'에서는 백 삼삼이 금수 목록에 없음", stw["fb"] == [], stw["fb"])
    tap(page, 6, 6)
    check("'흑만'에서는 백이 삼삼에 둘 수 있음", state(page)["h"] == 10, state(page))

    check("모바일 콘솔 오류 0건", len(errors) == 0, errors)
    ctx.close()


def test_ai(browser):
    print("\n[AI 대전]")
    ctx, page, errors = new_context(browser, 390, 844, True)
    set_mode(page, "ai", "mid", "black")
    check("AI 대전 시작(흑)", state(page)["h"] == 0, state(page))
    tap(page, 6, 6, delay=50)
    page.wait_for_timeout(1200)
    st = state(page)
    check("AI가 응수함(2수)", st["h"] == 2, st)
    check("응수 뒤 다시 내 차례", st["turn"] == 1, st)
    reply = page.evaluate("() => { const h = window.ywOmok.state.history; return [h[1].x, h[1].y]; }")
    check("AI 돌이 빈 자리에 놓임", page.evaluate("([x,y]) => { const b = window.ywOmok.state.board; return b.cells[y*13+x] === 2; }", reply), reply)

    page.click("#btnHint")
    page.wait_for_timeout(400)
    hint = page.evaluate("() => window.ywOmok.state.hint")
    check("힌트 표시", hint is not None, hint)
    if hint:
        check("힌트 자리가 빈 자리", page.evaluate("([x,y]) => { const b = window.ywOmok.state.board; return b.cells[y*13+x] === 0; }", [hint["x"], hint["y"]]), hint)
    page.screenshot(path=str(SHOTS / "mobile-ai.png"))

    page.click("#btnUndo")
    page.wait_for_timeout(400)
    check("AI 대전 무르기(내 수+AI 수)", state(page)["h"] == 0, state(page))

    # 백으로 시작 → AI(흑)가 먼저 둠
    set_mode(page, "ai", "hard", "white")
    page.wait_for_timeout(1500)
    st = state(page)
    check("내 돌 백: AI가 흑으로 먼저 둠", st["h"] == 1 and st["turn"] == 2, st)

    # 전적 저장
    page.evaluate("() => localStorage.setItem('ywOmokRecord.v1', JSON.stringify({win:2,lose:1,draw:0}))")
    page.reload(wait_until="networkidle")
    page.wait_for_timeout(500)
    check("전적이 기기에 저장됨", page.inner_text("#recWin") == "2" and page.inner_text("#recLose") == "1",
          (page.inner_text("#recWin"), page.inner_text("#recLose")))
    page.screenshot(path=str(SHOTS / "mobile-record.png"))

    check("AI 대전 콘솔 오류 0건", len(errors) == 0, errors)
    ctx.close()


def test_pc(browser):
    print("\n[PC 1280×800]")
    ctx, page, errors = new_context(browser, 1280, 800, False)
    info = page.evaluate("""() => {
        const c = document.getElementById('board');
        const r = c.getBoundingClientRect();
        return {vw: innerWidth, vh: innerHeight, w: r.width, h: r.height,
                scrollW: document.documentElement.scrollWidth,
                scrollH: document.documentElement.scrollHeight,
                left: r.left, right: r.right, bottom: r.bottom};
    }""")
    check("PC 판이 큼(560px 이상)", info["w"] >= 560, info)
    check("PC 판 정사각형", abs(info["w"] - info["h"]) <= 1, info)
    check("PC 세로 스크롤 없음", info["scrollH"] <= info["vh"] + 1, info["scrollH"])
    check("PC 판이 화면 가운데 영역", info["left"] >= 20 and info["right"] <= info["vw"] - 20, info)
    check("PC 판이 화면 높이의 70% 이상", info["h"] / info["vh"] >= 0.7, round(info["h"] / info["vh"], 3))
    page.screenshot(path=str(SHOTS / "pc-start.png"))

    set_mode(page, "pp")
    for (x, y) in [(4, 6), (10, 10), (5, 6), (10, 11), (6, 4), (12, 12), (6, 5), (0, 0)]:
        tap(page, x, y)
    page.wait_for_timeout(300)
    check("PC: 금수 표시 계산", "6,6" in state(page)["fb"], state(page)["fb"])
    page.screenshot(path=str(SHOTS / "pc-forbidden.png"))

    page.click("#btnNew")
    page.wait_for_timeout(150)
    for (x, y) in [(2, 2), (10, 10), (3, 2), (10, 11), (4, 2), (0, 10), (5, 2), (1, 10), (6, 2)]:
        tap(page, x, y)
    page.wait_for_timeout(250)
    check("PC: 승리 화면", page.is_visible("#resultCard") and state(page)["win"] == 1, state(page))
    page.screenshot(path=str(SHOTS / "pc-win.png"))
    check("PC 콘솔 오류 0건", len(errors) == 0, errors)
    ctx.close()


def test_pwa(browser):
    print("\n[PWA·오프라인]")
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(URL, wait_until="networkidle")
    mf = page.request.get(URL + "manifest.webmanifest")
    check("manifest 200", mf.status == 200, mf.status)
    data = json.loads(mf.text())
    check("manifest 이름 YW오목", data.get("name") == "YW오목", data.get("name"))
    check("manifest 아이콘 4종", len(data.get("icons", [])) >= 4, len(data.get("icons", [])))
    for icon in ("icon-192.png", "icon-512.png", "icon-512-maskable.png", "icon.svg", "sw.js",
                 "omok-rules.js", "omok-ai.js", "omok-app.js"):
        r = page.request.get(URL + icon)
        check(f"{icon} 200", r.status == 200, r.status)
    page.evaluate("() => navigator.serviceWorker.ready")
    page.wait_for_timeout(800)
    reg = page.evaluate("() => navigator.serviceWorker.getRegistrations().then(r => r.length)")
    check("서비스 워커 등록됨", reg >= 1, reg)

    page.reload(wait_until="networkidle")
    page.wait_for_timeout(600)
    ctx.set_offline(True)
    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(800)
    ok_offline = page.title() == "YW오목" and page.is_visible("#board")
    check("오프라인에서도 열림", ok_offline, page.title())
    ctx.set_offline(False)
    ctx.close()


def main():
    server = start_server(PORT)
    t0 = time.time()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            test_mobile(browser)
            test_ai(browser)
            test_pc(browser)
            test_pwa(browser)
            browser.close()
    finally:
        server.shutdown()

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print(f"\n결과: {passed}/{total} 통과  ({time.time()-t0:.1f}s)")
    if passed != total:
        for name, ok, detail in results:
            if not ok:
                print("  실패:", name, detail)
    print("스크린샷:", SHOTS)
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
