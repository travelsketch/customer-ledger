"""YW도장 실서버 확인 — GitHub Pages.

https://travelsketch.github.io/customer-ledger/yongwoo-stamp/
배포 반영을 기다린 뒤 모바일 390×844 · PC 1280×800에서 열어
형태 전환·글자체·언어·색상·양각/음각·투명 PNG 다운로드·보관함·PWA 응답을 확인하고
스크린샷을 /workspace/artifacts/yw-stamp/에 저장합니다.
실행: python3 yongwoo-stamp/test/live-test.py
"""
import base64
import io
import json
import os
import sys
import time
import urllib.request

from PIL import Image
from playwright.sync_api import sync_playwright

BASE = 'https://travelsketch.github.io/customer-ledger/yongwoo-stamp/'
SHOTS = '/workspace/artifacts/yw-stamp'
results = []


def check(name, cond, detail=''):
    ok = bool(cond)
    results.append((name, ok, detail))
    print(('  ok   ' if ok else '  FAIL ') + name + ((' — ' + str(detail)) if detail and not ok else ''))


def canvas_img(page):
    url = page.evaluate("() => document.getElementById('stampCanvas').toDataURL('image/png')")
    return Image.open(io.BytesIO(base64.b64decode(url.split(',')[1]))).convert('RGBA')


def img_hash(im):
    return hash(im.tobytes())


def stats(im, tr=None, tg=None, tb=None):
    data = im.tobytes()
    zero = opaque = ink = partial = 0
    for i in range(0, len(data), 4):
        r, g, b, a = data[i], data[i + 1], data[i + 2], data[i + 3]
        if a == 0:
            zero += 1
        elif a >= 250:
            opaque += 1
            if tr is not None and abs(r - tr) <= 30 and abs(g - tg) <= 30 and abs(b - tb) <= 30:
                ink += 1
        else:
            partial += 1
    return {'total': im.size[0] * im.size[1], 'zero': zero, 'opaque': opaque, 'partial': partial, 'ink': ink}


def reset(page, patch=None):
    base = {'shape': 'ellipse', 'ellipseDir': 'h', 'ellipseWrite': 'h', 'corner': 18, 'squareLayout': 'h',
            'corpOuter': '주식회사 한국상사', 'corpCenter': '대표이사', 'corpMark': 'line',
            'lang': 'ko', 'text': '홍길동', 'autoIn': True, 'font': 'batang', 'color': '#C81E1E',
            'emboss': 'yang', 'border': 100, 'fontScale': 100, 'spacing': 0, 'texture': 22, 'bg': 'checker'}
    if patch:
        base.update(patch)
    page.evaluate("(s) => window.ywStamp.setState(s)", base)
    page.wait_for_timeout(200)


def full_page_shot(page, path):
    page.evaluate("() => { const h = document.querySelector('.appbar'); h.dataset.pos = h.style.position || ''; h.style.position = 'static'; }")
    page.wait_for_timeout(80)
    page.screenshot(path=path, full_page=True)
    page.evaluate("() => { const h = document.querySelector('.appbar'); h.style.position = h.dataset.pos || ''; }")


def wait_deploy():
    """배포 반영을 기다립니다 — index.html에 ywStamp가 보일 때까지."""
    for i in range(36):
        try:
            with urllib.request.urlopen(BASE + 'index.html?_=' + str(int(time.time())), timeout=15) as r:
                body = r.read().decode('utf-8', 'ignore')
            if r.status == 200 and 'ywStamp' in body and 'YW도장' in body:
                print('배포 반영 확인:', BASE)
                return True
        except Exception as e:
            pass
        time.sleep(5)
    return False


def main():
    os.makedirs(SHOTS, exist_ok=True)
    if not wait_deploy():
        print('실서버에 아직 배포가 반영되지 않았습니다.')
        sys.exit(1)

    # 정적 파일 응답
    for rel in ['index.html', 'manifest.webmanifest', 'sw.js', 'icon.svg', 'icon-192.png', 'icon-512.png', 'icon-512-maskable.png']:
        try:
            with urllib.request.urlopen(BASE + rel + '?_=' + str(int(time.time())), timeout=15) as r:
                check(f'실서버 200: {rel}', r.status == 200)
        except Exception as e:
            check(f'실서버 200: {rel}', False, e)

    errors, page_errors = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                                  is_mobile=True, has_touch=True, locale='ko-KR', accept_downloads=True)
        pg = ctx.new_page()
        pg.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: page_errors.append(str(e)))
        pg.goto(BASE, wait_until='load')
        pg.wait_for_function('() => window.ywStamp', timeout=20000)
        pg.evaluate('() => localStorage.clear()')
        pg.reload(wait_until='load')
        pg.wait_for_function('() => window.ywStamp', timeout=20000)
        try:
            pg.wait_for_function("""() => document.fonts.check('700 40px "Nanum Myeongjo"') &&
                document.fonts.check('800 40px "Nanum Gothic"') && document.fonts.check('400 40px "Nanum Brush Script"')""", timeout=20000)
        except Exception:
            pass
        pg.wait_for_timeout(1000)

        print('\n[실서버 · 모바일 390×844]')
        check('제목 YW도장', pg.title() == 'YW도장', pg.title())
        d = pg.evaluate('() => ({sw: document.documentElement.scrollWidth, iw: innerWidth})')
        check('가로 넘침 없음', d['sw'] <= d['iw'], d)
        im0 = canvas_img(pg)
        s0 = stats(im0, 200, 30, 30)
        check('첫 화면 기본 도장 렌더링', s0['ink'] > 1500 and s0['zero'] > s0['total'] * 0.2, s0)
        check('웹폰트 로딩', pg.evaluate("""() => document.fonts.check('700 40px "Nanum Myeongjo"') &&
            document.fonts.check('800 40px "Nanum Gothic"') && document.fonts.check('400 40px "Nanum Brush Script"')"""))
        pg.screenshot(path=os.path.join(SHOTS, 'live-mobile-top.png'))
        full_page_shot(pg, os.path.join(SHOTS, 'live-mobile-full.png'))

        h0 = img_hash(im0)
        # 형태 3종
        pg.click('#shapeSeg button[data-shape="square"]'); pg.wait_for_timeout(200)
        pg.click('#squareLayoutSeg button[data-square-layout="grid"]'); pg.wait_for_timeout(200)
        im_sq = canvas_img(pg)
        check('사각형 2×2 낙관', im_sq.size[0] == im_sq.size[1] and img_hash(im_sq) != h0 and stats(im_sq, 200, 30, 30)['ink'] > 1500)
        pg.screenshot(path=os.path.join(SHOTS, 'live-mobile-square.png'))
        im_sq.save(os.path.join(SHOTS, 'live-square-grid.png'))
        pg.click('#shapeSeg button[data-shape="corp"]'); pg.wait_for_timeout(250)
        im_corp = canvas_img(pg)
        check('법인도장', pg.evaluate('() => window.ywStamp.state.shape') == 'corp' and stats(im_corp, 200, 30, 30)['ink'] > 1500)
        im_corp.save(os.path.join(SHOTS, 'live-corp.png'))
        pg.click('#shapeSeg button[data-shape="ellipse"]'); pg.wait_for_timeout(200)

        # 글자체·언어·색상·음각
        hashes = set()
        for font in ['batang', 'inseal', 'gothic', 'brush']:
            pg.click(f'#fontSeg button[data-font="{font}"]'); pg.wait_for_timeout(250)
            hashes.add(img_hash(canvas_img(pg)))
        check('글자체 4종 모두 다르게 렌더링', len(hashes) == 4, len(hashes))
        pg.click('#fontSeg button[data-font="inseal"]')
        pg.click('#langSeg button[data-lang="hanja"]'); pg.wait_for_timeout(600)
        im_h = canvas_img(pg)
        check('한자 인장체 렌더링', pg.evaluate('() => window.ywStamp.displayText()') == '洪吉童印' and stats(im_h, 200, 30, 30)['ink'] > 1200)
        im_h.save(os.path.join(SHOTS, 'live-hanja-inseal.png'))
        pg.click('#langSeg button[data-lang="ko"]'); pg.wait_for_timeout(400)
        pg.click('#langSeg button[data-lang="en"]'); pg.wait_for_timeout(300)
        check('English 전환', pg.evaluate('() => window.ywStamp.displayText()') == 'JOHN DOE')
        pg.click('#langSeg button[data-lang="ko"]'); pg.wait_for_timeout(300)
        pg.click('#fontSeg button[data-font="batang"]'); pg.wait_for_timeout(200)
        pg.click('#colorSeg .swatch[data-color="#1E3A8A"]'); pg.wait_for_timeout(250)
        sb = stats(canvas_img(pg), 30, 58, 138)
        check('남색 프리셋 색상 픽셀', sb['ink'] > 1500, sb)
        pg.click('#embossSeg button[data-emboss="eum"]'); pg.wait_for_timeout(250)
        se = stats(canvas_img(pg))
        check('음각(바탕 잉크) 렌더링', se['opaque'] > 10000 and se['zero'] > 1000, se)

        # PNG 다운로드
        reset(pg)
        with pg.expect_download() as dl_info:
            pg.click('#btnDownload')
        dl = dl_info.value
        check('PNG 파일 이름', dl.suggested_filename == 'YW도장_홍길동인.png', dl.suggested_filename)
        out_png = os.path.join(SHOTS, 'live-export-honggildong.png')
        dl.save_as(out_png)
        im = Image.open(out_png)
        check('PNG RGBA·긴 변 1600px', im.format == 'PNG' and im.mode == 'RGBA' and max(im.size) == 1600, (im.format, im.mode, im.size))
        rgba = im.convert('RGBA')
        px = rgba.load()
        check('투명 모서리(알파=0)', all(px[x, y][3] == 0 for x, y in [(0, 0), (rgba.size[0]-1, 0), (0, rgba.size[1]-1), (rgba.size[0]-1, rgba.size[1]-1)]))
        sp = stats(rgba, 200, 30, 30)
        check('알파=0 픽셀·도장 색 픽셀 공존', sp['zero'] > sp['total'] * 0.3 and sp['ink'] > 4000, sp)
        pg.wait_for_timeout(250)
        check('보관함 자동 저장', pg.locator('#gallery .gal-item').count() == 1)
        pg.reload(wait_until='load')
        pg.wait_for_function('() => window.ywStamp', timeout=20000)
        pg.wait_for_timeout(700)
        check('새로고침 뒤 보관함 유지', pg.locator('#gallery .gal-item').count() == 1)
        pg.locator('#gallery .gal-item').first.locator('button[data-action="del"]').click()
        pg.wait_for_timeout(200)
        check('보관함 삭제', pg.locator('#gallery .gal-item').count() == 0)

        # PWA
        try:
            pg.wait_for_function("() => navigator.serviceWorker && navigator.serviceWorker.controller !== null", timeout=8000)
            sw_ok = True
        except Exception:
            pg.reload(wait_until='load'); pg.wait_for_timeout(1200)
            sw_ok = pg.evaluate("() => !!(navigator.serviceWorker && navigator.serviceWorker.controller)")
        check('service worker 활성', sw_ok)
        check('모바일 콘솔 오류 0건', len(errors) == 0, errors[:4])
        check('모바일 페이지 오류 0건', len(page_errors) == 0, page_errors[:3])
        pg.screenshot(path=os.path.join(SHOTS, 'live-mobile-gallery.png'))
        ctx.close()

        print('\n[실서버 · PC 1280×800]')
        ctx2 = browser.new_context(viewport={'width': 1280, 'height': 800}, locale='ko-KR')
        pg2 = ctx2.new_page()
        e2, pe2 = [], []
        pg2.on('console', lambda m: e2.append(m.text) if m.type == 'error' else None)
        pg2.on('pageerror', lambda e: pe2.append(str(e)))
        pg2.goto(BASE, wait_until='load')
        pg2.wait_for_function('() => window.ywStamp', timeout=20000)
        pg2.wait_for_timeout(1200)
        d2 = pg2.evaluate('() => ({sw: document.documentElement.scrollWidth, iw: innerWidth})')
        check('PC 가로 넘침 없음', d2['sw'] <= d2['iw'], d2)
        pb = pg2.locator('.preview-card').bounding_box()
        cb = pg2.locator('.controls-col').bounding_box()
        check('PC 2단 반응형', pb and cb and pb['x'] < 100 and cb['x'] > pb['x'] + pb['width'] - 5)
        pg2.screenshot(path=os.path.join(SHOTS, 'live-pc-top.png'))
        full_page_shot(pg2, os.path.join(SHOTS, 'live-pc-full.png'))
        check('PC 콘솔 오류 0건', len(e2) == 0, e2[:3])
        check('PC 페이지 오류 0건', len(pe2) == 0, pe2[:2])
        ctx2.close()
        browser.close()

    passed = sum(1 for _, ok, _ in results if ok)
    failed = [(n, d) for n, ok, d in results if not ok]
    print(f'\n결과: {passed}/{len(results)} 통과')
    if failed:
        for n, d in failed:
            print('  -', n, d)
        sys.exit(1)


if __name__ == '__main__':
    main()
