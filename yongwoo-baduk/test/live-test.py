"""YW바둑 실서버 확인 — GitHub Pages.

https://travelsketch.github.io/customer-ledger/yongwoo-baduk/
모바일 390×844 · PC 1280×800에서 열고, 착수·AI 응수·계가·오류 0·넘침 0을 확인합니다.
실행: python3 yongwoo-baduk/test/live-test.py
"""
import os
import sys

from playwright.sync_api import sync_playwright

BASE = 'https://travelsketch.github.io/customer-ledger/yongwoo-baduk/'
SHOTS = '/workspace/artifacts/yw-baduk'
results = []


def check(name, cond, detail=''):
    ok = bool(cond)
    results.append((name, ok, detail))
    print(('PASS ' if ok else 'FAIL ') + name + (('  [' + str(detail) + ']') if detail else ''))


def tap(page, idx):
    pt = page.evaluate("""(i)=>{
        const B = window.__YWBaduk, g = B.geo, s = B.S.size;
        const r = document.getElementById('board').getBoundingClientRect();
        return {x: r.left + g.pad + (i % s) * g.cell, y: r.top + g.pad + Math.floor(i / s) * g.cell};
    }""", idx)
    page.mouse.click(pt['x'], pt['y'])
    page.wait_for_timeout(90)
    page.mouse.click(pt['x'], pt['y'])


def main():
    os.makedirs(SHOTS, exist_ok=True)
    errors, page_errors, failed = [], [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()

        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=3,
                                  is_mobile=True, has_touch=True, locale='ko-KR')
        pg = ctx.new_page()
        pg.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: page_errors.append(str(e)))
        pg.on('requestfailed', lambda r: failed.append(r.url))
        pg.goto(BASE, wait_until='load')
        pg.wait_for_function('()=>window.__YWBaduk && window.__YWBaduk.S.board', timeout=30000)

        title = pg.title()
        check('실서버 접속 · 제목', title == 'YW바둑', title)
        st = pg.evaluate("""()=>{const S=window.__YWBaduk.S;return{size:S.size,komi:S.komi,turn:S.turn}}""")
        check('기본 19×19 호선(덤 6.5집)', st['size'] == 19 and st['komi'] == 6.5, st)

        d = pg.evaluate("""()=>({w:document.getElementById('board').getBoundingClientRect().width,
            sw:document.documentElement.scrollWidth, iw:window.innerWidth})""")
        check('모바일 보드 표시·넘침 0px', d['w'] > 330 and d['sw'] <= d['iw'], d)

        tap(pg, 15 * 19 + 3)
        pg.wait_for_function('()=>window.__YWBaduk.S.moves.length>=1', timeout=15000)
        pg.wait_for_function('()=>!window.__YWBaduk.S.thinking && window.__YWBaduk.S.moves.length>=2', timeout=20000)
        st = pg.evaluate("""()=>{const S=window.__YWBaduk.S;return{moves:S.moves.length,stones:Array.from(S.board).filter(v=>v).length,turn:S.turn,ai:S.lastAI}}""")
        check('실서버 착수 + AI(중급) 응수', st['stones'] == 2 and st['turn'] == 1, st)

        pg.click('#btnHint')
        pg.wait_for_function('()=>window.__YWBaduk.S.hint>=0', timeout=20000)
        check('실서버 힌트', pg.evaluate('()=>window.__YWBaduk.S.hint') >= 0)
        pg.wait_for_timeout(300)
        pg.screenshot(path=os.path.join(SHOTS, 'live-mobile.png'))

        # 계가 모드까지 (계가 단추 → 확인)
        pg.click('#btnScore')
        pg.wait_for_timeout(250)
        pg.click('#btnConfirmYes')
        pg.wait_for_timeout(500)
        st = pg.evaluate("()=>({scoring:window.__YWBaduk.S.scoring, dead:window.__YWBaduk.S.dead.size})")
        check('실서버 계가 모드 진입', st['scoring'], st)
        pg.screenshot(path=os.path.join(SHOTS, 'live-scoring.png'))

        # 오프라인(서비스 워커)
        pg.wait_for_timeout(1200)
        sw = pg.evaluate("()=>navigator.serviceWorker ? !!navigator.serviceWorker.controller : false")
        check('서비스 워커(오프라인) 등록', sw, sw)
        ctx.set_offline(True)
        pg.reload(wait_until='load')
        pg.wait_for_timeout(800)
        check('오프라인에서도 열림', pg.evaluate('()=>!!(window.__YWBaduk && window.__YWBaduk.S.board)'))
        ctx.set_offline(False)

        # PC
        ctx2 = browser.new_context(viewport={'width': 1280, 'height': 800}, device_scale_factor=2, locale='ko-KR')
        pg2 = ctx2.new_page()
        pg2.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
        pg2.on('pageerror', lambda e: page_errors.append(str(e)))
        pg2.on('requestfailed', lambda r: failed.append(r.url))
        pg2.goto(BASE, wait_until='load')
        pg2.wait_for_function('()=>window.__YWBaduk && window.__YWBaduk.S.board', timeout=30000)
        pg2.evaluate("()=>{try{localStorage.clear();}catch(e){}}")
        pg2.reload()
        pg2.wait_for_function('()=>window.__YWBaduk && window.__YWBaduk.S.board', timeout=30000)
        for idx in (3 * 19 + 15, 15 * 19 + 3, 9 * 19 + 9):
            tap(pg2, idx)
            pg2.wait_for_function('()=>!window.__YWBaduk.S.thinking', timeout=20000)
            pg2.wait_for_timeout(150)
        d2 = pg2.evaluate("""()=>{const c=document.getElementById('board').getBoundingClientRect();
            return {w:c.width, bbottom:c.bottom, vh:window.innerHeight,
                    sw:document.documentElement.scrollWidth, iw:window.innerWidth,
                    stones:Array.from(window.__YWBaduk.S.board).filter(v=>v).length}}""")
        check('PC 보드 한 화면에 표시', d2['w'] > 380 and d2['bbottom'] <= d2['vh'] and d2['stones'] >= 3, d2)
        check('PC 넘침 0px', d2['sw'] <= d2['iw'], d2)
        pg2.screenshot(path=os.path.join(SHOTS, 'live-pc.png'))
        browser.close()

    check('콘솔 오류 0건', len(errors) == 0, errors[:4])
    check('페이지 오류 0건', len(page_errors) == 0, page_errors[:4])
    check('네트워크 실패 0건(구글 제외)', len([u for u in failed if 'google' not in u]) == 0, failed[:4])
    ok = sum(1 for r in results if r[1])
    print('\n=== 실서버 %d/%d 통과 ===' % (ok, len(results)))
    return 0 if ok == len(results) else 1


if __name__ == '__main__':
    sys.exit(main())
