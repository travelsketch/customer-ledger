"""YW오목 실서버 확인 — GitHub Pages.

https://travelsketch.github.io/customer-ledger/yongwoo-omok/
모바일 390×844 · PC 1280×800 에서 열고, 판 크기·삼삼 금수·AI 응수·승리 화면·오류 0건을 확인합니다.
실행: python3 yongwoo-omok/test/live-test.py
"""
import os
import sys

from playwright.sync_api import sync_playwright

BASE = 'https://travelsketch.github.io/customer-ledger/yongwoo-omok/'
SHOTS = '/workspace/artifacts/yw-omok'
results = []


def check(name, cond, detail=''):
    ok = bool(cond)
    results.append((name, ok, detail))
    print(('  ok   ' if ok else '  FAIL ') + name + ((' — ' + str(detail)) if detail and not ok else ''))


def cell(page, x, y):
    box = page.locator('#board').bounding_box()
    c = page.evaluate('([x,y]) => window.ywOmok.cellCenter(x,y)', [x, y])
    return box['x'] + c['x'], box['y'] + c['y']


def tap(page, x, y, delay=70):
    cx, cy = cell(page, x, y)
    page.mouse.click(cx, cy)
    page.wait_for_timeout(delay)


def state(page):
    return page.evaluate("""() => ({h: window.ywOmok.state.history.length,
        turn: window.ywOmok.state.turn, status: window.ywOmok.state.status,
        win: window.ywOmok.state.winner, wl: (window.ywOmok.state.winLine||[]).length,
        fb: window.ywOmok.state.forbidden.map(p=>p.join(','))})""")


def set_mode(page, mode='pp', level=None, color=None):
    page.click('#btnSettings')
    page.wait_for_timeout(150)
    page.click(f'.seg[data-group="mode"] button[data-value="{mode}"]')
    if level:
        page.click(f'.seg[data-group="level"] button[data-value="{level}"]')
    if color:
        page.click(f'.seg[data-group="myColor"] button[data-value="{color}"]')
    page.click('#btnStartGame')
    page.wait_for_timeout(220)


def main():
    os.makedirs(SHOTS, exist_ok=True)
    errors, page_errors, failed = [], [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()

        # ── 모바일 ──────────────────────────────────────
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=3,
                                  is_mobile=True, has_touch=True, locale='ko-KR')
        pg = ctx.new_page()
        pg.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: page_errors.append(str(e)))
        pg.on('requestfailed', lambda r: failed.append(r.url))
        pg.goto(BASE, wait_until='load')
        pg.wait_for_function('() => window.ywOmok && window.ywOmok.state', timeout=30000)
        pg.wait_for_timeout(600)

        check('실서버 접속 · 제목', pg.title() == 'YW오목', pg.title())
        d = pg.evaluate("""() => {
            const c = document.getElementById('board'), r = c.getBoundingClientRect();
            return {w: r.width, h: r.height, sw: document.documentElement.scrollWidth,
                    iw: innerWidth, ih: innerHeight, sh: document.documentElement.scrollHeight,
                    gap: window.ywOmok.geometry().gap};
        }""")
        check('모바일 판이 정사각', abs(d['w'] - d['h']) <= 1, d)
        check('모바일 판이 가로폭 90% 이상', d['w'] / d['iw'] >= 0.9, round(d['w'] / d['iw'], 3))
        check('가로 넘침 없음', d['sw'] <= d['iw'], d['sw'])
        check('세로 스크롤 없음', d['sh'] <= d['ih'] + 1, d['sh'])
        pg.screenshot(path=f'{SHOTS}/live-mobile.png')

        # 2인 대전: 착수 → 금수 → 승리
        set_mode(pg, 'pp')
        tap(pg, 0, 6)
        check('2인 대전 착수', state(pg)['h'] == 1, state(pg))
        pg.click('#btnNew')
        pg.wait_for_timeout(200)
        for (x, y) in [(4, 6), (12, 0), (5, 6), (0, 12), (6, 4), (12, 12), (6, 5), (0, 0)]:
            tap(pg, x, y)
        check('삼삼 금수 계산', '6,6' in state(pg)['fb'], state(pg)['fb'])
        tap(pg, 6, 6)
        check('금수 자리 차단', state(pg)['h'] == 8, state(pg))
        pg.screenshot(path=f'{SHOTS}/live-forbidden.png')

        pg.click('#btnNew')
        pg.wait_for_timeout(200)
        for (x, y) in [(2, 2), (10, 10), (3, 2), (10, 11), (4, 2), (0, 10), (5, 2), (1, 10), (6, 2)]:
            tap(pg, x, y)
        pg.wait_for_timeout(300)
        st = state(pg)
        check('5목 승리 판정', st['status'] == 'over' and st['win'] == 1 and st['wl'] == 5, st)
        check('결과 카드 표시', pg.is_visible('#resultCard'), '')
        pg.screenshot(path=f'{SHOTS}/live-win.png')

        # AI 대전
        set_mode(pg, 'ai', 'mid', 'black')
        tap(pg, 6, 6, delay=60)
        pg.wait_for_function('() => window.ywOmok.state.history.length >= 2', timeout=15000)
        st = state(pg)
        check('AI가 응수함', st['h'] == 2 and st['turn'] == 1, st)
        pg.click('#btnUndo')
        pg.wait_for_timeout(400)
        check('AI 대전 무르기', state(pg)['h'] == 0, state(pg))
        pg.screenshot(path=f'{SHOTS}/live-ai.png')

        check('모바일 콘솔 오류 0건', len(errors) == 0, errors)
        check('페이지 오류 0건', len(page_errors) == 0, page_errors)
        check('요청 실패 0건', len(failed) == 0, failed)
        ctx.close()

        # ── PC ──────────────────────────────────────────
        ctx2 = browser.new_context(viewport={'width': 1280, 'height': 800}, device_scale_factor=2,
                                   locale='ko-KR')
        pg2 = ctx2.new_page()
        errs2 = []
        pg2.on('console', lambda m: errs2.append(m.text) if m.type == 'error' else None)
        pg2.on('pageerror', lambda e: errs2.append(str(e)))
        pg2.goto(BASE, wait_until='load')
        pg2.wait_for_function('() => window.ywOmok && window.ywOmok.state', timeout=30000)
        pg2.wait_for_timeout(600)
        d2 = pg2.evaluate("""() => {
            const r = document.getElementById('board').getBoundingClientRect();
            return {w: r.width, h: r.height, iw: innerWidth, sh: document.documentElement.scrollHeight};
        }""")
        check('PC 판이 큼(560px 이상)', d2['w'] >= 560, d2)
        check('PC 판 정사각·화면 안', abs(d2['w'] - d2['h']) <= 1 and d2['sh'] <= 801, d2)
        set_mode(pg2, 'pp')
        tap(pg2, 6, 6)
        check('PC 착수', state(pg2)['h'] == 1, state(pg2))
        pg2.screenshot(path=f'{SHOTS}/live-pc.png')
        check('PC 콘솔 오류 0건', len(errs2) == 0, errs2)
        ctx2.close()
        browser.close()

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print(f'\n결과: {passed}/{total} 통과')
    if passed != total:
        for name, ok, detail in results:
            if not ok:
                print('  실패:', name, detail)
    sys.exit(0 if passed == total else 1)


if __name__ == '__main__':
    main()
