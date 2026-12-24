"""YW프롬프트생성기 실서버(GitHub Pages) 확인 — 로컬 서버 없이 배포된 주소를 그대로 엽니다.

확인: 정적 파일 9종 200 응답, 모바일 390×844·PC 1280×800 렌더링,
4개 탭 + 보관함, 카메라 기법 23종, 프롬프트 생성·복사·저장·새로고침 유지,
서비스 워커, 콘솔 오류 0, 가로 넘침 없음, 스크린샷 /workspace/artifacts/yw-promptgen/live-*.png

실행: python3 yongwoo-promptgen/test/live-test.py
(Chromium 공유 라이브러리가 필요하면 LD_LIBRARY_PATH=/workspace/work/libs)
"""
import os
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else 'https://travelsketch.github.io/customer-ledger/yongwoo-promptgen/'
SHOTS = '/workspace/artifacts/yw-promptgen'
os.makedirs(SHOTS, exist_ok=True)
results = []


def check(name, cond, detail=''):
    ok = bool(cond)
    results.append((name, ok, detail))
    print(('  ok   ' if ok else '  FAIL ') + name + ((' — ' + str(detail)) if detail and not ok else ''))
    return ok


def status(url):
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            return r.status, r.read()
    except Exception as e:
        return 0, str(e).encode()


def wait_live(url, timeout=240):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s, body = status(url)
        if s == 200 and b'YW\xed\x94\x84\xeb\xa1\xac\xed\x94\x84\xed\x8a\xb8\xec\x83\x9d\xec\x84\xb1\xea\xb8\xb0' in body:
            return True
        time.sleep(5)
    return False


def tap(page, locator, wait=120):
    locator.scroll_into_view_if_needed()
    locator.evaluate("el => el.scrollIntoView({block:'center', inline:'center'})")
    page.wait_for_timeout(50)
    locator.click()
    page.wait_for_timeout(wait)


def chip(page, group, cid):
    return page.locator(f'#{group} .chip[data-id="{cid}"]')


def overflow_free(page):
    return page.evaluate("() => document.body.scrollWidth <= window.innerWidth + 1 && document.documentElement.scrollWidth <= window.innerWidth + 1")


def main():
    print('live url:', BASE)
    if not wait_live(BASE):
        print('live page not ready (200 with app title not seen)')
        return 1
    for f in ['index.html', 'manifest.webmanifest', 'sw.js', 'icon.svg', 'icon-192.png', 'icon-512.png', 'icon-512-maskable.png',
              '../shared/yw-korean-input.js', '../shared/yw-korean-input.css']:
        s, b = status(BASE + f)
        check(f'200 {f}', s == 200 and len(b) > 100, (s, len(b)))

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2)
        page = ctx.new_page()
        errors = []
        ext = []
        page.on('console', lambda m: errors.append('console: ' + m.text) if m.type == 'error' else None)
        page.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))
        page.on('request', lambda r: ext.append(r.url) if not r.url.startswith('https://travelsketch.github.io/') and not r.url.startswith('data:') else None)

        page.goto(BASE, wait_until='networkidle')
        page.wait_for_timeout(600)
        check('title', page.title() == 'YW프롬프트생성기', page.title())
        check('외부 CDN 요청 0건', len(ext) == 0, ext[:5])
        check('탭 5개', page.locator('#tabnav [role="tab"]').count() == 5)
        check('기법 칩 23개', page.locator('#techChips .chip').count() == 23)
        check('모바일 가로 넘침 없음', overflow_free(page))
        check('첫 프롬프트 생성됨', 'orbit shot' in page.inner_text('#resEn'))
        page.screenshot(path=os.path.join(SHOTS, 'live-mobile-tech.png'))

        tap(page, chip(page, 'techChips', 'dollyzoom'))
        tap(page, chip(page, 'moodChips', 'dreamy'))
        tap(page, chip(page, 'moodChips', 'nostalgic'))
        check('돌리줌 + 감정 태그 → 영문/한글', 'dolly zoom' in page.inner_text('#resEn') and 'dreamy' in page.inner_text('#resEn') and '돌리줌' in page.inner_text('#resKo'))
        page.click('#btnCopy')
        page.wait_for_timeout(300)
        check('복사 → 토스트·버튼 피드백', '복사했어요' in page.inner_text('#toast') and '복사됨' in page.inner_text('#btnCopy'), page.inner_text('#toast'))

        page.click('#tabnav [data-tab="nec"]')
        page.wait_for_timeout(250)
        tap(page, chip(page, 'necLayouts', 'grid2x2'))
        tap(page, chip(page, 'necFrames', 'pink'))
        tap(page, chip(page, 'necPeople', 'family'))
        check('인생네컷 2×2 · 핑크 · 가족', page.locator('#necSlots .slot').count() == 4 and '2x2 grid' in page.inner_text('#resEn') and 'soft pastel pink' in page.inner_text('#resEn') and 'three-generation family' in page.inner_text('#resEn'))
        page.screenshot(path=os.path.join(SHOTS, 'live-mobile-necut.png'))

        page.click('#tabnav [data-tab="jp"]')
        page.wait_for_timeout(250)
        tap(page, chip(page, 'jpBg', 'enoden'))
        tap(page, chip(page, 'jpSeason', 'snow'))
        tap(page, chip(page, 'jpTime', 'magic'))
        tap(page, chip(page, 'jpFilm', 'portra'))
        check('일본 감성 조합', 'Enoden train' in page.inner_text('#resEn') and 'snowflakes' in page.inner_text('#resEn') and 'magic hour' in page.inner_text('#resEn') and 'Kodak Portra' in page.inner_text('#resEn'))
        page.screenshot(path=os.path.join(SHOTS, 'live-mobile-jp.png'))

        page.click('#tabnav [data-tab="dance"]')
        page.wait_for_timeout(250)
        page.click('#danceRandom')
        page.wait_for_timeout(150)
        spinning = page.evaluate("() => document.querySelector('#danceRandom').disabled")
        page.wait_for_timeout(1300)
        check('댄스 자판기 랜덤 뽑기', spinning and '[Genre]' in page.inner_text('#resEn') and '[Look]' in page.inner_text('#resEn') and not page.evaluate("() => document.querySelector('#danceRandom').disabled"))
        page.screenshot(path=os.path.join(SHOTS, 'live-mobile-dance.png'))

        page.click('#btnSave')
        page.wait_for_timeout(250)
        arch = page.evaluate("() => JSON.parse(localStorage.getItem('ywPromptGen.archive.v1') || '[]')")
        check('보관함 저장', len(arch) == 1 and page.inner_text('#archCount') == '1', len(arch))
        page.click('#tabnav [data-tab="archive"]')
        page.wait_for_timeout(250)
        check('보관함 목록 표시', page.locator('#archList .arch-item').count() == 1)
        page.screenshot(path=os.path.join(SHOTS, 'live-mobile-archive.png'))

        page.reload(wait_until='networkidle')
        page.wait_for_timeout(600)
        check('새로고침 후 보관함 유지', page.inner_text('#archCount') == '1' and page.locator('#archList .arch-item').count() == 1)

        sw = page.evaluate("""async () => { try { const reg = await navigator.serviceWorker.ready; const keys = await caches.keys(); const c = await caches.open('yongwoo-promptgen-v1.0.0'); const ks = await c.keys(); return {ok: !!reg.active, keys, n: ks.length}; } catch(e) { return {ok: false, err: String(e)}; } }""")
        check('서비스 워커 활성 · 캐시 저장', sw.get('ok') and any('yongwoo-promptgen-v1.0.0' in k for k in sw.get('keys', [])) and sw.get('n', 0) >= 6, sw)
        check('모바일 콘솔 오류 0', len(errors) == 0, errors[:5])
        ctx.close()

        ctx2 = browser.new_context(viewport={'width': 1280, 'height': 800})
        p2 = ctx2.new_page()
        errors2 = []
        p2.on('console', lambda m: errors2.append(m.text) if m.type == 'error' else None)
        p2.on('pageerror', lambda e: errors2.append(str(e)))
        p2.goto(BASE, wait_until='networkidle')
        p2.wait_for_timeout(600)
        check('PC 가로 넘침 없음', overflow_free(p2))
        check('PC 결과 카드 sticky', p2.evaluate("() => getComputedStyle(document.querySelector('#resultCard')).position") == 'sticky')
        check('PC 콘솔 오류 0', len(errors2) == 0, errors2[:3])
        p2.screenshot(path=os.path.join(SHOTS, 'live-pc-tech.png'))
        p2.click('#tabnav [data-tab="dance"]')
        p2.wait_for_timeout(250)
        p2.screenshot(path=os.path.join(SHOTS, 'live-pc-dance.png'))
        ctx2.close()
        browser.close()

    passed = sum(1 for _, ok, _ in results if ok)
    print(f'\n=== {passed}/{len(results)} 통과 ===')
    if passed != len(results):
        for name, ok, detail in results:
            if not ok:
                print('FAIL:', name, detail)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
