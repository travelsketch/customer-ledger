"""YW도장 화면·기능 검증 (로컬 정적 서버 + Playwright).

모바일 390×844 · PC 1280×800에서 화면을 열어
- 타원형·사각형·법인도장 전환과 세부 옵션
- 글자체(바탕체·인장체·고딕체·궁서·붓글씨체), 언어(한글·한자·영어), 색상, 양각·음각, 질감 슬라이더
- 투명 배경 고해상도 PNG 다운로드(알파=0 픽셀·도장 색 픽셀 검증)
- localStorage 보관함 저장·불러오기·삭제·새로고침 유지
- 오프라인(웹폰트 차단) 폴백, PWA manifest·service worker
- 스크린샷 /workspace/artifacts/yw-stamp/ 저장
을 확인합니다.

실행: python3 yongwoo-stamp/test/ui-test.py
(이 환경에서 Chromium 공유 라이브러리가 필요하면 LD_LIBRARY_PATH=/workspace/work/libs 를 붙입니다.)
"""
import base64
import io
import json
import os
import subprocess
import sys
import time
import urllib.request

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PORT = 8766
BASE = f'http://127.0.0.1:{PORT}/yongwoo-stamp/'
SHOTS = '/workspace/artifacts/yw-stamp'
results = []


def check(name, cond, detail=''):
    ok = bool(cond)
    results.append((name, ok, detail))
    print(('  ok   ' if ok else '  FAIL ') + name + ((' — ' + str(detail)) if detail and not ok else ''))
    return ok


def canvas_img(page, sel='#stampCanvas'):
    url = page.evaluate("(s) => document.querySelector(s).toDataURL('image/png')", sel)
    return Image.open(io.BytesIO(base64.b64decode(url.split(',')[1]))).convert('RGBA')


def img_hash(im):
    return hash(im.tobytes())


def stats(im, tr=None, tg=None, tb=None):
    """알파=0 픽셀, 불투명 픽셀, 부분 알파 픽셀, (색 지정 시) 그 색 픽셀 수."""
    w, h = im.size
    data = im.tobytes()
    zero = partial = opaque = ink = 0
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
    return {'w': w, 'h': h, 'total': w * h, 'zero': zero, 'partial': partial, 'opaque': opaque, 'ink': ink}


def set_range(page, rid, val):
    page.evaluate("([id, v]) => { const r = document.getElementById(id); r.value = v; r.dispatchEvent(new Event('input', {bubbles:true})); }", [rid, str(val)])
    page.wait_for_timeout(140)


def reset_state(page, patch=None):
    base = {
        'shape': 'ellipse', 'ellipseDir': 'h', 'ellipseWrite': 'h', 'corner': 18, 'squareLayout': 'h',
        'corpOuter': '주식회사 한국상사', 'corpCenter': '대표이사', 'corpMark': 'line',
        'lang': 'ko', 'text': '홍길동', 'autoIn': True, 'font': 'batang', 'color': '#C81E1E',
        'emboss': 'yang', 'border': 100, 'fontScale': 100, 'spacing': 0, 'texture': 22, 'bg': 'checker'
    }
    if patch:
        base.update(patch)
    page.evaluate("(s) => window.ywStamp.setState(s)", base)
    page.wait_for_timeout(160)


def full_page_shot(page, path):
    """sticky 상단바가 전체 페이지 캡처에 겹쳐 찍히지 않도록 잠깐 static으로 바꿔 찍습니다."""
    page.evaluate("() => { const h = document.querySelector('.appbar'); h.dataset.pos = h.style.position || ''; h.style.position = 'static'; }")
    page.wait_for_timeout(80)
    page.screenshot(path=path, full_page=True)
    page.evaluate("() => { const h = document.querySelector('.appbar'); h.style.position = h.dataset.pos || ''; }")


def main():
    os.makedirs(SHOTS, exist_ok=True)
    srv = subprocess.Popen([sys.executable, os.path.join(ROOT, 'yongwoo-stamp', 'test', 'serve.py'), str(PORT)],
                           cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(0.8)
    errors, page_errors = [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            # ══════════ 모바일 390×844 ══════════
            ctx = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                                      is_mobile=True, has_touch=True, locale='ko-KR', accept_downloads=True)
            pg = ctx.new_page()
            pg.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
            pg.on('pageerror', lambda e: page_errors.append(str(e)))
            pg.goto(BASE, wait_until='load')
            pg.wait_for_function('() => window.ywStamp', timeout=15000)
            pg.evaluate('() => localStorage.clear()')
            pg.reload(wait_until='load')
            pg.wait_for_function('() => window.ywStamp', timeout=15000)
            try:
                pg.wait_for_function("""() => document.fonts.check('700 40px "Nanum Myeongjo"') &&
                    document.fonts.check('800 40px "Nanum Gothic"') && document.fonts.check('400 40px "Nanum Brush Script"')""", timeout=20000)
            except Exception:
                pass
            pg.wait_for_timeout(900)

            print('\n[1] 첫 화면·기본 설정')
            check('제목 YW도장', pg.title() == 'YW도장', pg.title())
            check('콘솔 오류 0건', len(errors) == 0, errors[:3])
            check('페이지 오류 0건', len(page_errors) == 0, page_errors[:2])
            sw = pg.evaluate('() => ({sw: document.documentElement.scrollWidth, iw: innerWidth})')
            check('모바일 가로 넘침 없음', sw['sw'] <= sw['iw'], sw)
            box = pg.locator('#stampCanvas').bounding_box()
            check('미리보기 도장이 보임', box and box['width'] > 280 and box['height'] > 150, box)
            st = pg.evaluate('() => window.ywStamp.state')
            check('기본 형태 타원형', st['shape'] == 'ellipse')
            check('기본 색상 인주색 #C81E1E', st['color'] == '#C81E1E', st['color'])
            check('기본 글자 홍길동 + 인 자동', pg.evaluate('() => window.ywStamp.displayText()') == '홍길동인', pg.evaluate('() => window.ywStamp.displayText()'))
            check('기본 파일 이름 YW도장_홍길동인.png', pg.evaluate('() => window.ywStamp.pngFilename()') == 'YW도장_홍길동인.png', pg.evaluate('() => window.ywStamp.pngFilename()'))
            fonts = pg.evaluate("""() => ({
                myeongjo: document.fonts.check('700 40px "Nanum Myeongjo"'),
                gothic: document.fonts.check('800 40px "Nanum Gothic"'),
                brush: document.fonts.check('400 40px "Nanum Brush Script"'),
                notoSerif: document.fonts.check('700 40px "Noto Serif KR"'),
                notoSans: document.fonts.check('900 40px "Noto Sans KR"')
            })""")
            check('웹폰트 바탕체 로딩', fonts['myeongjo'], fonts)
            check('웹폰트 고딕체 로딩', fonts['gothic'], fonts)
            check('웹폰트 붓글씨체 로딩', fonts['brush'], fonts)
            check('웹폰트 한자(Noto Serif KR) 로딩', fonts['notoSerif'], fonts)
            im0 = canvas_img(pg)
            s0 = stats(im0, 200, 30, 30)
            check('미리보기 투명 배경(알파=0 픽셀 존재)', s0['zero'] > s0['total'] * 0.2, s0)
            check('미리보기 인주색 픽셀 존재', s0['ink'] > 1500, s0)
            pg.screenshot(path=os.path.join(SHOTS, 'mobile-top.png'))
            full_page_shot(pg, os.path.join(SHOTS, 'mobile-full.png'))

            print('\n[2] 도장 형태 3종')
            h_ellipse = img_hash(im0)
            pg.click('#shapeSeg button[data-shape="square"]')
            pg.wait_for_timeout(200)
            check('사각형 전환', pg.evaluate('() => window.ywStamp.state.shape') == 'square')
            check('사각형 옵션 표시', pg.locator('#optSquare').is_visible() and not pg.locator('#optCorp').is_visible())
            im_sq = canvas_img(pg)
            check('사각형 캔버스 정사각', im_sq.size[0] == im_sq.size[1], im_sq.size)
            h_sq_h = img_hash(im_sq)
            check('타원형과 사각형 그림이 다름', h_sq_h != h_ellipse)
            pg.click('#squareLayoutSeg button[data-square-layout="v"]')
            pg.wait_for_timeout(160)
            h_sq_v = img_hash(canvas_img(pg))
            check('사각형 세로쓰기 전환', pg.evaluate('() => window.ywStamp.state.squareLayout') == 'v' and h_sq_v != h_sq_h)
            pg.click('#squareLayoutSeg button[data-square-layout="grid"]')
            pg.wait_for_timeout(160)
            im_grid = canvas_img(pg)
            h_grid = img_hash(im_grid)
            check('2×2 낙관 배치 전환', pg.evaluate('() => window.ywStamp.state.squareLayout') == 'grid' and h_grid != h_sq_v)
            gs = stats(im_grid, 200, 30, 30)
            check('2×2 낙관에도 잉크와 투명 배경 공존', gs['ink'] > 1500 and gs['zero'] > gs['total'] * 0.2, gs)
            set_range(pg, 'rCorner', 110)
            check('모서리 둥글기 조절', pg.evaluate('() => window.ywStamp.state.corner') == 110 and img_hash(canvas_img(pg)) != h_grid)
            set_range(pg, 'rCorner', 18)

            pg.click('#shapeSeg button[data-shape="corp"]')
            pg.wait_for_timeout(220)
            check('법인도장 전환', pg.evaluate('() => window.ywStamp.state.shape') == 'corp')
            check('법인도장 옵션 표시', pg.locator('#optCorp').is_visible() and not pg.locator('#textRow').is_visible())
            h_corp_line = img_hash(canvas_img(pg))
            check('법인도장 기본 법인명 사용', '주식회사' in pg.evaluate('() => window.ywStamp.state.corpOuter'))
            check('법인도장 파일 이름', pg.evaluate('() => window.ywStamp.pngFilename()').startswith('YW도장_주식회사'), pg.evaluate('() => window.ywStamp.pngFilename()'))
            pg.click('#corpMarkSeg button[data-corp-mark="star"]')
            pg.wait_for_timeout(160)
            h_corp_star = img_hash(canvas_img(pg))
            check('법인도장 별 마크 전환', h_corp_star != h_corp_line)
            pg.click('#corpMarkSeg button[data-corp-mark="none"]')
            pg.wait_for_timeout(160)
            h_corp_none = img_hash(canvas_img(pg))
            check('법인도장 마크 없음 전환', h_corp_none != h_corp_star and h_corp_none != h_corp_line)
            pg.fill('#inpCorpOuter', '주식회사 별빛')
            pg.fill('#inpCorpCenter', '대표이사 직인')
            pg.wait_for_timeout(200)
            check('법인명·중앙 문구 자유 입력', pg.evaluate("() => window.ywStamp.state.corpOuter === '주식회사 별빛' && window.ywStamp.state.corpCenter === '대표이사 직인'") and img_hash(canvas_img(pg)) != h_corp_none)
            pg.screenshot(path=os.path.join(SHOTS, 'mobile-corp.png'))

            pg.click('#shapeSeg button[data-shape="ellipse"]')
            pg.wait_for_timeout(200)
            pg.click('#ellipseDirSeg button[data-ellipse-dir="v"]')
            pg.wait_for_timeout(180)
            im_v = canvas_img(pg)
            check('세로 타원 비율', im_v.size[1] > im_v.size[0]*1.3, im_v.size)
            h_vv_h = img_hash(im_v)
            pg.click('#ellipseWriteSeg button[data-ellipse-write="v"]')
            pg.wait_for_timeout(180)
            h_vv_v = img_hash(canvas_img(pg))
            check('타원형 세로쓰기 전환', pg.evaluate('() => window.ywStamp.state.ellipseWrite') == 'v' and h_vv_v != h_vv_h)
            check('세로쓰기에도 잉크 존재', stats(canvas_img(pg), 200, 30, 30)['ink'] > 1200)
            reset_state(pg)

            print('\n[3] 글자체 4종')
            hashes = {}
            for font, label in [('batang', '바탕체'), ('inseal', '인장체'), ('gothic', '고딕체'), ('brush', '궁서·붓글씨체')]:
                pg.click(f'#fontSeg button[data-font="{font}"]')
                pg.wait_for_timeout(220)
                ok = check(f'{label} 선택', pg.evaluate('() => window.ywStamp.state.font') == font and pg.locator(f'#fontSeg button[data-font="{font}"]').get_attribute('class').find('on') >= 0)
                im = canvas_img(pg)
                hashes[font] = img_hash(im)
                if ok:
                    check(f'{label} 그림 렌더링', stats(im, 200, 30, 30)['ink'] > 1200)
                # 저장용 샘플
                im.save(os.path.join(SHOTS, f'sample-font-{font}.png'))
            check('4종 글자체 그림이 모두 다름', len(set(hashes.values())) == 4, hashes)
            pg.click('#fontSeg button[data-font="batang"]')
            pg.wait_for_timeout(180)

            print('\n[4] 언어·글자 입력')
            pg.click('#langSeg button[data-lang="hanja"]')
            pg.wait_for_timeout(350)
            try:
                pg.wait_for_function("() => document.fonts.check('700 40px \"Noto Serif KR\"')", timeout=10000)
            except Exception:
                pass
            pg.wait_for_timeout(400)
            check('한자 탭 기본 글자 洪吉童印', pg.evaluate('() => window.ywStamp.displayText()') == '洪吉童印', pg.evaluate('() => window.ywStamp.displayText()'))
            check('한자 빠른 예시 제공', '金民秀' in pg.locator('#samples').inner_text())
            im_hanja = canvas_img(pg)
            check('한자 그림이 한글과 다름', img_hash(im_hanja) != hashes['batang'])
            check('한자에도 잉크 존재', stats(im_hanja, 200, 30, 30)['ink'] > 1200)
            pg.click('#langSeg button[data-lang="en"]')
            pg.wait_for_timeout(260)
            check('English 탭 기본 글자', pg.evaluate('() => window.ywStamp.displayText()') == 'JOHN DOE', pg.evaluate('() => window.ywStamp.displayText()'))
            check('English 빠른 예시 제공', 'APPROVED' in pg.locator('#samples').inner_text())
            check('English에서 인 붙이기 숨김', not pg.locator('#autoInRow').is_visible())
            pg.click('#langSeg button[data-lang="ko"]')
            pg.wait_for_timeout(220)
            pg.fill('#inpText', '김민수')
            pg.wait_for_timeout(180)
            check('자유 입력 + 인 자동 붙이기', pg.evaluate('() => window.ywStamp.displayText()') == '김민수인')
            h_with = img_hash(canvas_img(pg))
            pg.click('#autoIn')
            pg.wait_for_timeout(180)
            check('인 자동 붙이기 끄기', pg.evaluate('() => window.ywStamp.displayText()') == '김민수')
            check('자동 인 유무로 그림 변화', img_hash(canvas_img(pg)) != h_with)
            pg.click('#autoIn')
            pg.wait_for_timeout(150)
            pg.click('#samples .chip:has-text("박영희")')
            pg.wait_for_timeout(180)
            check('빠른 예시 버튼', pg.input_value('#inpText') == '박영희' and pg.evaluate('() => window.ywStamp.displayText()') == '박영희인')
            reset_state(pg)

            print('\n[5] 색상·양각/음각·질감')
            base_im = canvas_img(pg)
            h_base = img_hash(base_im)
            pg.click('#colorSeg .swatch[data-color="#1E3A8A"]')
            pg.wait_for_timeout(180)
            check('남색 프리셋 선택', pg.evaluate('() => window.ywStamp.state.color') == '#1E3A8A' and pg.locator('#colorHex').inner_text() == '#1E3A8A')
            im_blue = canvas_img(pg)
            blue = stats(im_blue, 30, 58, 138)
            check('남색 도장 픽셀 존재', blue['ink'] > 1500 and img_hash(im_blue) != h_base, blue)
            pg.evaluate("() => { const c = document.getElementById('inpColor'); c.value = '#123456'; c.dispatchEvent(new Event('input', {bubbles:true})); }")
            pg.wait_for_timeout(180)
            check('자유 색상 선택기', pg.evaluate('() => window.ywStamp.state.color') == '#123456')
            cus = stats(canvas_img(pg), 18, 52, 86)
            check('자유 색상 도장 픽셀 존재', cus['ink'] > 1500, cus)
            for col in ['#C81E1E', '#9B1B1B', '#E04A2F', '#222222', '#1E3A8A', '#6B21A8']:
                n = pg.locator(f'#colorSeg .swatch[data-color="{col}"]').count()
                check(f'색상 프리셋 {col} 있음', n == 1)
            reset_state(pg)

            im_yang = canvas_img(pg)
            sy = stats(im_yang, 200, 30, 30)
            pg.click('#embossSeg button[data-emboss="eum"]')
            pg.wait_for_timeout(200)
            check('음각 전환', pg.evaluate('() => window.ywStamp.state.emboss') == 'eum' and img_hash(canvas_img(pg)) != img_hash(im_yang))
            im_eum = canvas_img(pg)
            se = stats(im_eum, 200, 30, 30)
            check('음각은 바탕이 잉크로 채워짐(불투명 픽셀 증가)', se['opaque'] > sy['opaque'] * 2.5, (sy['opaque'], se['opaque']))
            check('음각은 글자 비움(투명 픽셀 존재)', se['zero'] > 1000, se)
            im_eum.save(os.path.join(SHOTS, 'sample-eum.png'))
            pg.click('#embossSeg button[data-emboss="yang"]')
            pg.wait_for_timeout(180)

            set_range(pg, 'rTexture', 0)
            s_clean = stats(canvas_img(pg), 200, 30, 30)
            h_clean = img_hash(canvas_img(pg))
            set_range(pg, 'rTexture', 85)
            im_tex = canvas_img(pg)
            s_rough = stats(im_tex, 200, 30, 30)
            check('질감 슬라이더로 그림 변화', h_clean != img_hash(im_tex))
            check('질감 높이면 부분 알파(번짐) 픽셀 증가', s_rough['partial'] > s_clean['partial'], (s_clean['partial'], s_rough['partial']))
            check('질감 높여도 도장 픽셀 유지', s_rough['ink'] > 800, s_rough)
            set_range(pg, 'rTexture', 22)
            for rid, key in [('rBorder', 'border'), ('rFontSize', 'fontScale'), ('rSpacing', 'spacing')]:
                before = img_hash(canvas_img(pg))
                old = pg.evaluate(f"() => window.ywStamp.state.{key}")
                set_range(pg, rid, 150 if key != 'spacing' else 20)
                check(f'{key} 슬라이더 변화', pg.evaluate(f"() => window.ywStamp.state.{key}") != old and img_hash(canvas_img(pg)) != before)
                set_range(pg, rid, old)

            pg.click('#bgSeg button[data-bg="paper"]')
            pg.wait_for_timeout(120)
            check('미리보기 배경 흰 종이', 'paper' in pg.locator('#stage').get_attribute('class'))
            pg.click('#bgSeg button[data-bg="checker"]')
            pg.wait_for_timeout(120)
            check('미리보기 배경 투명 체크무늬', 'checker' in pg.locator('#stage').get_attribute('class'))

            print('\n[6] 고해상도 투명 PNG 다운로드')
            reset_state(pg)
            with pg.expect_download() as dl_info:
                pg.click('#btnDownload')
            dl = dl_info.value
            check('다운로드 파일 이름 YW도장_홍길동인.png', dl.suggested_filename == 'YW도장_홍길동인.png', dl.suggested_filename)
            path_png = os.path.join(SHOTS, 'sample-ellipse-honggildong.png')
            dl.save_as(path_png)
            im_png = Image.open(path_png)
            check('PNG 형식·RGBA(알파 채널)', im_png.format == 'PNG' and im_png.mode == 'RGBA', (im_png.format, im_png.mode))
            check('고해상도(긴 변 1600px)', max(im_png.size) == 1600, im_png.size)
            rgba = im_png.convert('RGBA')
            px = rgba.load()
            corners = [px[0, 0][3], px[rgba.size[0]-1, 0][3], px[0, rgba.size[1]-1][3], px[rgba.size[0]-1, rgba.size[1]-1][3]]
            check('네 모서리 알파=0 (투명)', all(a == 0 for a in corners), corners)
            sp = stats(rgba, 200, 30, 30)
            check('알파=0 픽셀 존재(투명 배경)', sp['zero'] > sp['total'] * 0.3, round(sp['zero'] / sp['total'], 3))
            check('도장 색(#C81E1E) 픽셀 존재', sp['ink'] > 4000, sp['ink'])
            check('PNG 파일 크기 정상', 30000 < os.path.getsize(path_png) < 3000000, os.path.getsize(path_png))
            pg.wait_for_timeout(250)
            check('다운로드 후 보관함에 자동 저장', pg.locator('#gallery .gal-item').count() == 1 and pg.locator('#galCount').inner_text() == '1')

            reset_state(pg, {'shape': 'square', 'squareLayout': 'grid'})
            with pg.expect_download() as dl2_info:
                pg.click('#btnDownload')
            dl2 = dl2_info.value
            p_sq = os.path.join(SHOTS, 'sample-square-grid.png')
            dl2.save_as(p_sq)
            im_sq2 = Image.open(p_sq).convert('RGBA')
            ssq = stats(im_sq2, 200, 30, 30)
            check('사각형 낙관 PNG도 투명 배경·잉크 존재', ssq['zero'] > ssq['total'] * 0.25 and ssq['ink'] > 4000, ssq)
            pg.wait_for_timeout(200)
            check('보관함 2번째 항목', pg.locator('#gallery .gal-item').count() == 2)

            reset_state(pg, {'shape': 'corp', 'corpOuter': '주식회사 한국상사', 'corpCenter': '대표이사', 'corpMark': 'line'})
            with pg.expect_download() as dl3_info:
                pg.click('#btnDownload')
            dl3 = dl3_info.value
            check('법인도장 PNG 파일 이름', dl3.suggested_filename.startswith('YW도장_주식회사'), dl3.suggested_filename)
            p_corp = os.path.join(SHOTS, 'sample-corp.png')
            dl3.save_as(p_corp)
            im_c3 = Image.open(p_corp).convert('RGBA')
            sc = stats(im_c3, 200, 30, 30)
            check('법인도장 PNG 투명 배경·잉크 존재', sc['zero'] > sc['total'] * 0.25 and sc['ink'] > 4000, sc)
            pg.wait_for_timeout(200)
            check('보관함 3번째 항목', pg.locator('#gallery .gal-item').count() == 3)

            print('\n[7] 보관함 저장·불러오기·삭제·유지')
            reset_state(pg, {'text': '김철수'})
            pg.click('#btnSave')
            pg.wait_for_timeout(200)
            check('보관함에 저장 버튼', pg.locator('#gallery .gal-item').count() == 4)
            saved = pg.evaluate("() => JSON.parse(localStorage.getItem('ywStamp.gallery.v1') || '[]')")
            check('localStorage에 보관함 저장', len(saved) == 4 and all(str(g.get('thumb', '')).startswith('data:image/png') for g in saved))
            cur = pg.evaluate("() => JSON.parse(localStorage.getItem('ywStamp.state.v1') || '{}')")
            check('localStorage에 현재 설정 저장', cur.get('text') == '김철수')
            pg.reload(wait_until='load')
            pg.wait_for_function('() => window.ywStamp', timeout=15000)
            pg.wait_for_timeout(700)
            check('새로고침 뒤 보관함 유지', pg.locator('#gallery .gal-item').count() == 4)
            check('새로고침 뒤 현재 설정 유지', pg.evaluate('() => window.ywStamp.state.text') == '김철수')
            # 법인도장 항목 불러오기
            corp_row = pg.locator('#gallery .gal-item', has_text='주식회사 한국상사')
            check('보관함에 법인도장 항목 있음', corp_row.count() >= 1)
            corp_row.first.locator('button[data-action="load"]').click()
            pg.wait_for_timeout(300)
            st2 = pg.evaluate('() => window.ywStamp.state')
            check('보관함 불러오기로 설정 복원', st2['shape'] == 'corp' and st2['corpCenter'] == '대표이사', st2['shape'])
            check('불러온 법인도장 그림 렌더링', stats(canvas_img(pg), 200, 30, 30)['ink'] > 1200)
            # 삭제
            before_n = pg.locator('#gallery .gal-item').count()
            pg.locator('#gallery .gal-item').first.locator('button[data-action="del"]').click()
            pg.wait_for_timeout(200)
            check('보관함 항목 삭제', pg.locator('#gallery .gal-item').count() == before_n - 1)
            gal2 = pg.evaluate("() => JSON.parse(localStorage.getItem('ywStamp.gallery.v1') || '[]')")
            check('삭제 결과 localStorage 반영', len(gal2) == before_n - 1)
            pg.screenshot(path=os.path.join(SHOTS, 'mobile-gallery.png'), full_page=False)

            print('\n[8] PWA·파일 확인')
            man_link = pg.locator('link[rel="manifest"]').get_attribute('href')
            man_url = urllib.request.urljoin(BASE, man_link)
            with urllib.request.urlopen(man_url, timeout=10) as r:
                man = json.loads(r.read().decode('utf-8'))
            check('manifest name YW도장', man.get('name') == 'YW도장' and man.get('short_name') == 'YW도장', man.get('name'))
            check('manifest theme_color 보라', man.get('theme_color') == '#7C3AED')
            icons = {i['src'].lstrip('./'): i for i in man.get('icons', [])}
            check('manifest 아이콘 192·512·maskable·svg', all(k in icons for k in ['icon-192.png', 'icon-512.png', 'icon-512-maskable.png', 'icon.svg']), list(icons))
            for fn, size in [('icon-192.png', (192, 192)), ('icon-512.png', (512, 512)), ('icon-512-maskable.png', (512, 512))]:
                ic = Image.open(os.path.join(ROOT, 'yongwoo-stamp', fn))
                check(f'{fn} 크기 {size[0]}', ic.size == size, ic.size)
            with urllib.request.urlopen(urllib.request.urljoin(BASE, 'sw.js'), timeout=10) as r:
                swtx = r.read().decode('utf-8')
            check('service worker 캐시 이름 v1.0.0', "yongwoo-stamp-v1.0.0" in swtx)
            try:
                pg.wait_for_function("() => navigator.serviceWorker && navigator.serviceWorker.controller !== null", timeout=8000)
                sw_ok = True
            except Exception:
                pg.reload(wait_until='load')
                pg.wait_for_timeout(1200)
                sw_ok = pg.evaluate("() => !!(navigator.serviceWorker && navigator.serviceWorker.controller)")
            check('service worker 등록·활성', sw_ok)
            caches_ok = False
            try:
                caches_ok = pg.evaluate("async () => { const ks = await caches.keys(); return ks.includes('yongwoo-stamp-v1.0.0'); }")
            except Exception:
                pass
            check('오프라인 캐시 생성', caches_ok)

            check('모바일 전체 콘솔 오류 0건', len(errors) == 0, errors[:4])
            check('모바일 전체 페이지 오류 0건', len(page_errors) == 0, page_errors[:3])
            ctx.close()

            # ══════════ PC 1280×800 ══════════
            print('\n[9] PC 1280×800 반응형')
            ctx2 = browser.new_context(viewport={'width': 1280, 'height': 800}, locale='ko-KR', accept_downloads=True)
            pg2 = ctx2.new_page()
            err2, perr2 = [], []
            pg2.on('console', lambda m: err2.append(m.text) if m.type == 'error' else None)
            pg2.on('pageerror', lambda e: perr2.append(str(e)))
            pg2.goto(BASE, wait_until='load')
            pg2.wait_for_function('() => window.ywStamp', timeout=15000)
            try:
                pg2.wait_for_function("() => document.fonts.check('700 40px \"Nanum Myeongjo\"')", timeout=15000)
            except Exception:
                pass
            pg2.wait_for_timeout(1200)
            check('PC 제목', pg2.title() == 'YW도장')
            d2 = pg2.evaluate('() => ({sw: document.documentElement.scrollWidth, iw: innerWidth})')
            check('PC 가로 넘침 없음', d2['sw'] <= d2['iw'], d2)
            pb = pg2.locator('.preview-card').bounding_box()
            cb = pg2.locator('.controls-col').bounding_box()
            check('PC 2단 배치(미리보기 왼쪽·설정 오른쪽)', pb and cb and pb['x'] < 100 and cb['x'] > pb['x'] + pb['width'] - 5, (pb, cb))
            cv = pg2.locator('#stampCanvas').bounding_box()
            check('PC 미리보기 크기 적절', cv and cv['width'] >= 240 and cv['height'] <= 340, cv)
            pg2.screenshot(path=os.path.join(SHOTS, 'pc-top.png'))
            full_page_shot(pg2, os.path.join(SHOTS, 'pc-full.png'))
            # PC에서도 핵심 동작 한 번씩
            pg2.click('#shapeSeg button[data-shape="corp"]')
            pg2.wait_for_timeout(250)
            pg2.click('#fontSeg button[data-font="inseal"]')
            pg2.wait_for_timeout(250)
            check('PC 법인도장·인장체 렌더링', stats(canvas_img(pg2), 200, 30, 30)['ink'] > 1200)
            pg2.screenshot(path=os.path.join(SHOTS, 'pc-corp.png'))
            reset_state(pg2)
            with pg2.expect_download() as dlpc_info:
                pg2.click('#btnDownload')
            dlpc = dlpc_info.value
            check('PC PNG 다운로드', dlpc.suggested_filename == 'YW도장_홍길동인.png', dlpc.suggested_filename)
            dlpc.save_as(os.path.join(SHOTS, 'sample-pc-ellipse.png'))
            check('PC 콘솔 오류 0건', len(err2) == 0, err2[:4])
            check('PC 페이지 오류 0건', len(perr2) == 0, perr2[:2])
            ctx2.close()

            # ══════════ 오프라인 웹폰트 폴백 ══════════
            print('\n[10] 오프라인(웹폰트 차단) 폴백')
            ctx3 = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, locale='ko-KR')
            pg3 = ctx3.new_page()
            off_err = []
            pg3.on('pageerror', lambda e: off_err.append(str(e)))

            def block_fonts(route):
                u = route.request.url
                if 'fonts.googleapis.com' in u or 'fonts.gstatic.com' in u:
                    route.abort()
                else:
                    route.continue_()
            pg3.route('**/*', block_fonts)
            pg3.goto(BASE, wait_until='load')
            pg3.wait_for_function('() => window.ywStamp', timeout=15000)
            pg3.wait_for_timeout(1000)
            check('웹폰트 차단 시에도 페이지 오류 없음', len(off_err) == 0, off_err[:2])
            im_off = canvas_img(pg3)
            so = stats(im_off, 200, 30, 30)
            check('폴백 글자체로 도장 렌더링', so['ink'] > 1200 and so['zero'] > so['total'] * 0.2, so)
            pg3.click('#langSeg button[data-lang="hanja"]')
            pg3.wait_for_timeout(300)
            so2 = stats(canvas_img(pg3), 200, 30, 30)
            check('오프라인 한자도 렌더링', so2['ink'] > 1000, so2)
            ctx3.close()
            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=3)
        except Exception:
            srv.kill()

    passed = sum(1 for _, ok, _ in results if ok)
    failed = [(n, d) for n, ok, d in results if not ok]
    print(f'\n결과: {passed}/{len(results)} 통과')
    if failed:
        print('실패 항목:')
        for n, d in failed:
            print('  -', n, d)
        sys.exit(1)


if __name__ == '__main__':
    main()
