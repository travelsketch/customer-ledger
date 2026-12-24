"""YW프롬프트생성기 화면·기능 검증 (로컬 정적 서버 + Playwright).

모바일 390×844 · PC 1280×800에서 화면을 열어
- 4개 탭(카메라 기법 23종·인생네컷·일본 감성·댄스 자판기) + 보관함
- 카메라 기법 23종 전환·쉬운 설명·실전 요령 3가지·감정 태그 다중 선택·피사체 입력
- 인생네컷 레이아웃 4종·프레임 6종·인물 5종·컷별 포즈(슬롯)·커스텀 포즈·미리보기
- 일본 감성 배경·계절·시간·필름 조합, 랜덤 조합
- 댄스 자판기 4그룹 + 랜덤 뽑기(스핀 애니메이션)
- 영문 프롬프트·한글 요약 생성, 복사(클립보드·토스트), 보관함 저장·불러오기·삭제·JSON 내보내기/가져오기
- localStorage 유지(새로고침), PWA manifest·서비스 워커·오프라인 열기
- 콘솔 오류 0, 가로 넘침 없음, 터치 버튼 높이 44px 이상
- 스크린샷 /workspace/artifacts/yw-promptgen/ 저장
을 확인합니다.

실행: python3 yongwoo-promptgen/test/ui-test.py
(이 환경에서 Chromium 공유 라이브러리가 필요하면 LD_LIBRARY_PATH=/workspace/work/libs 를 붙입니다.)
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 8772
BASE = f'http://127.0.0.1:{PORT}/yongwoo-promptgen/'
ORIGIN = f'http://127.0.0.1:{PORT}'
SHOTS = '/workspace/artifacts/yw-promptgen'
TMP = '/workspace/work/promptgen-work/tmp'
os.makedirs(SHOTS, exist_ok=True)
os.makedirs(TMP, exist_ok=True)

results = []


def check(name, cond, detail=''):
    ok = bool(cond)
    results.append((name, ok, detail))
    print(('  ok   ' if ok else '  FAIL ') + name + ((' — ' + str(detail)) if detail and not ok else ''))
    return ok


def wait_server(url, timeout=15):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.25)
    return False


def http_status(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, r.read()
    except Exception as e:
        return 0, str(e).encode()


def tap(page, locator, wait=90):
    locator.scroll_into_view_if_needed()
    locator.evaluate("el => el.scrollIntoView({block:'center', inline:'center'})")
    page.wait_for_timeout(40)
    locator.click()
    page.wait_for_timeout(wait)


def chip(page, group, cid):
    return page.locator(f'#{group} .chip[data-id="{cid}"]')


def res_en(page):
    return page.inner_text('#resEn')


def res_ko(page):
    return page.inner_text('#resKo')


def overflow_free(page):
    return page.evaluate("() => document.body.scrollWidth <= window.innerWidth + 1 && document.documentElement.scrollWidth <= window.innerWidth + 1")


def too_small_buttons(page):
    els = page.evaluate("""() => {
      const out = [];
      document.querySelectorAll('#tabnav button, #resultCard button, .tab-panel:not([hidden]) button').forEach(e => {
        const r = e.getBoundingClientRect();
        if (r.width > 0 && r.height > 0 && e.getClientRects().length > 0) {
          out.push({t: (e.textContent || e.getAttribute('aria-label') || '').trim().slice(0, 16), h: Math.round(r.height * 10) / 10, w: Math.round(r.width)});
        }
      });
      return out;
    }""")
    return [e for e in els if e['h'] < 43.5]


def run():
    proc = subprocess.Popen([sys.executable, os.path.join(HERE, 'serve.py'), str(PORT)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not wait_server(BASE):
            print('server did not start')
            return 1
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                                      accept_downloads=True)
            try:
                ctx.grant_permissions(['clipboard-read', 'clipboard-write'], origin=ORIGIN)
            except Exception:
                pass
            page = ctx.new_page()
            errors = []
            ext_requests = []
            page.on('console', lambda m: errors.append('console: ' + m.text) if m.type == 'error' else None)
            page.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))
            page.on('request', lambda r: ext_requests.append(r.url) if not r.url.startswith(ORIGIN) and not r.url.startswith('data:') and not r.url.startswith('blob:') else None)

            page.goto(BASE, wait_until='networkidle')
            page.wait_for_timeout(500)

            print('\n[기본 구조 · PWA]')
            check('제목 YW프롬프트생성기', page.title() == 'YW프롬프트생성기', page.title())
            check('외부 CDN 요청 0건', len(ext_requests) == 0, ext_requests[:5])
            check('탭 5개(4개 기능 + 보관함)', page.locator('#tabnav [role="tab"]').count() == 5)
            for t in ['tech', 'nec', 'jp', 'dance', 'archive']:
                check(f'탭 버튼 data-tab={t}', page.locator(f'#tabnav [data-tab="{t}"]').count() == 1)
            st, man = http_status(BASE + 'manifest.webmanifest')
            mj = json.loads(man.decode('utf-8'))
            check('manifest 200 · 이름/standalone/아이콘', st == 200 and mj.get('name') == 'YW프롬프트생성기' and mj.get('display') == 'standalone' and len(mj.get('icons', [])) >= 3, mj)
            for f, size in [('icon-192.png', 192), ('icon-512.png', 512), ('icon-512-maskable.png', 512), ('icon.svg', None)]:
                s, body = http_status(BASE + f)
                check(f'{f} 200', s == 200 and len(body) > 300, (s, len(body)))
            page.wait_for_timeout(300)
            khint = page.evaluate("() => { const i = document.querySelector('#techSubject'); return {lang: i.getAttribute('lang'), im: i.getAttribute('inputmode')}; }")
            check('한글 기본 입력 힌트(공통 모듈) 적용', khint.get('lang') == 'ko' and khint.get('im') == 'text', khint)
            sw_ok = page.evaluate("""async () => { try { const reg = await navigator.serviceWorker.ready; return !!reg.active && reg.scope.indexOf('yongwoo-promptgen') >= 0; } catch(e) { return false; } }""")
            check('서비스 워커 등록·활성', sw_ok)
            cache_info = page.evaluate("""async () => { try { const keys = await caches.keys(); const c = await caches.open('yongwoo-promptgen-v1.0.0'); const ks = await c.keys(); return {keys, urls: ks.map(r => r.url)}; } catch(e) { return {keys: [], urls: [], err: String(e)}; } }""")
            check('오프라인 캐시에 앱·공통 모듈 저장', any('yongwoo-promptgen-v1.0.0' in k for k in cache_info.get('keys', [])) and any('index.html' in u for u in cache_info.get('urls', [])) and any('yw-korean-input.js' in u for u in cache_info.get('urls', [])), cache_info)

            print('\n[① 카메라 기법 23종]')
            check('기법 칩 23개', page.locator('#techChips .chip').count() == 23, page.locator('#techChips .chip').count())
            check('기법 배지 "23종"', '23' in page.inner_text('#techCount'), page.inner_text('#techCount'))
            check('분류 필터 5개', page.locator('#techFilter .chip').count() == 5)
            for cat, n in [('move', 7), ('angle', 7), ('time', 5), ('trans', 4)]:
                tap(page, chip(page, 'techFilter', cat))
                check(f'필터 {cat} → {n}종', page.locator('#techChips .chip').count() == n, page.locator('#techChips .chip').count())
            tap(page, chip(page, 'techFilter', 'all'))
            check('전체 필터 → 23종', page.locator('#techChips .chip').count() == 23)

            techs = ['오빗', '돌리줌', '트래킹샷', '크레인샷', '핸드헬드', '스테디캠', '팬·틸트',
                     '아이레벨', '로우앵글', '하이앵글', '버즈아이', '웜즈아이', 'POV', '오버더숄더',
                     '불릿타임', '타임랩스', '슬로우모션', '하이퍼랩스', '스톱모션',
                     '매치컷', '휩팬', '줌트랜지션', '디졸브']
            tech_ids = ['orbit', 'dollyzoom', 'tracking', 'crane', 'handheld', 'steadicam', 'pantilt',
                        'eyelevel', 'lowangle', 'highangle', 'birdseye', 'wormseye', 'pov', 'ots',
                        'bullettime', 'timelapse', 'slowmo', 'hyperlapse', 'stopmotion',
                        'matchcut', 'whipan', 'zoomtrans', 'dissolve']
            all_ok = True
            missing = []
            for tid, tko in zip(tech_ids, techs):
                loc = chip(page, 'techChips', tid)
                if loc.count() != 1:
                    all_ok = False; missing.append(tid); continue
                tap(page, loc, 40)
                ko = res_ko(page)
                en = res_en(page)
                if not (ko.startswith(tko) and len(en) > 80):
                    all_ok = False; missing.append(tid + ':' + ko[:12])
            check('23종 모두 선택 시 한글 요약·영문 프롬프트 갱신', all_ok, missing)

            tap(page, chip(page, 'techChips', 'orbit'))
            check('오빗 선택 → 영문 프롬프트에 orbit', 'orbit shot' in res_en(page) and res_ko(page).startswith('오빗'), res_en(page)[:80])
            info = page.inner_text('#techInfo')
            check('기법 설명 상자(쉬운 설명 + 실전 요령 3개)', '카메라가 피사체를 중심으로' in info and page.locator('#techInfo .ti-tips li').count() == 3 and '“' in info, info[:80])
            check('기법 정보에 분류 태그', page.locator('#techInfo .tag').inner_text() == '움직임', page.locator('#techInfo .tag').inner_text())

            tap(page, chip(page, 'moodChips', 'dreamy'))
            tap(page, chip(page, 'moodChips', 'lyrical'))
            check('감정 태그 다중 선택 → 영문 반영', 'dreamy, ethereal atmosphere' in res_en(page) and 'lyrical, poetic mood' in res_en(page), res_en(page)[:160])
            check('감정 태그 한글 요약 반영', '몽환적' in res_ko(page) and '서정적' in res_ko(page), res_ko(page))
            tap(page, chip(page, 'moodChips', 'epic'))
            tap(page, chip(page, 'moodChips', 'warm'))
            tap(page, chip(page, 'moodChips', 'tense'))
            check('감정 태그 4개 제한', '4개까지' in page.inner_text('#toast') and page.locator('#moodChips .chip.on').count() == 4, (page.inner_text('#toast'), page.locator('#moodChips .chip.on').count()))
            tap(page, chip(page, 'moodChips', 'epic'))
            tap(page, chip(page, 'moodChips', 'warm'))
            tap(page, chip(page, 'moodChips', 'tense'))

            page.click('#techTarget [data-val="image"]')
            page.wait_for_timeout(90)
            check('이미지 프롬프트 전환', 'still frame' in res_en(page) and '이미지 프롬프트' in res_ko(page), res_en(page)[:100])
            page.click('#techTarget [data-val="video"]')
            page.wait_for_timeout(90)
            check('영상 프롬프트 전환', 'Cinematic footage' in res_en(page) and '영상 프롬프트' in res_ko(page))
            check('프롬프트 종류 2개 버튼', page.locator('#techTarget button').count() == 2)

            tap(page, page.locator('#techSubjects .chip[data-ko="여행자"]'))
            check('피사체 빠른 선택 → 영문 표현 자동', 'a young traveler with a backpack' in res_en(page) and page.input_value('#techSubject') == '여행자', res_en(page)[:120])
            page.fill('#techSubject', 'a cat on a roof')
            page.wait_for_timeout(90)
            check('피사체 직접 입력 → 프롬프트 반영', 'a cat on a roof' in res_en(page) and 'a cat on a roof' in res_ko(page), res_ko(page))
            page.fill('#techSubject', '')
            page.wait_for_timeout(90)
            check('피사체 비움 → 기본 예시', 'a young traveler in a simple jacket' in res_en(page) and '기본 예시' in res_ko(page))

            page.screenshot(path=os.path.join(SHOTS, 'mobile-tech.png'))

            print('\n[복사 · 펼치기]')
            page.click('#btnCopy')
            page.wait_for_timeout(250)
            toast_txt = page.inner_text('#toast')
            btn_txt = page.inner_text('#btnCopy')
            check('복사 → 토스트 + 버튼 피드백', '복사했어요' in toast_txt and '복사됨' in btn_txt, (toast_txt, btn_txt))
            try:
                clip = page.evaluate("() => navigator.clipboard.readText()")
            except Exception as e:
                clip = 'ERR ' + str(e)
            check('클립보드에 영문 프롬프트가 들어감', clip.strip() == res_en(page).strip(), clip[:80])
            page.click('#btnExpand')
            page.wait_for_timeout(120)
            check('크게 보기 펼침', page.evaluate("() => document.querySelector('#resultCard').classList.contains('expanded') && document.querySelector('#btnExpand').getAttribute('aria-expanded') === 'true'"))
            page.screenshot(path=os.path.join(SHOTS, 'mobile-expanded.png'))
            page.click('#btnExpand')
            page.wait_for_timeout(120)
            check('크게 보기 접힘', page.evaluate("() => !document.querySelector('#resultCard').classList.contains('expanded')"))

            print('\n[② 인생네컷 · 포토부스]')
            page.click('#tabnav [data-tab="nec"]')
            page.wait_for_timeout(200)
            check('인생네컷 탭 전환 · 배지', page.inner_text('#resBadge') == '인생네컷' and not page.locator('#panel-nec').is_hidden())
            check('기본 4컷 스트립: 슬롯 4 · 미리보기 컷 4', page.locator('#necSlots .slot').count() == 4 and page.locator('#necPreview .cut').count() == 4)
            check('기본 미리보기 클래스 strip4 fr-classic', page.evaluate("() => document.querySelector('#necPreview').className") == 'booth strip4 fr-classic', page.evaluate("() => document.querySelector('#necPreview').className"))
            check('레이아웃 4종 · 프레임 6종 · 인물 5종 · 포즈 12종',
                  page.locator('#necLayouts .chip').count() == 4 and page.locator('#necFrames .chip').count() == 6 and
                  page.locator('#necPeople .chip').count() == 5 and page.locator('#necPoses .chip').count() == 12)
            tap(page, chip(page, 'necLayouts', 'grid3x3'))
            check('3×3 화보 → 슬롯 9 · 컷 9', page.locator('#necSlots .slot').count() == 9 and page.locator('#necPreview .cut').count() == 9, page.locator('#necSlots .slot').count())
            check('3×3 기본 포즈 순서(5번째 뒤돌아보기)', '뒤돌아보기' in page.locator('#necSlots .slot[data-slot="4"]').inner_text())
            check('3×3 영문 프롬프트', '3x3 photo studio editorial contact sheet of nine frames' in res_en(page), res_en(page)[:100])
            page.screenshot(path=os.path.join(SHOTS, 'mobile-necut-grid3x3.png'))
            tap(page, chip(page, 'necLayouts', 'strip3'))
            check('3컷 스트립 → 슬롯 3 · 기본 포즈', page.locator('#necSlots .slot').count() == 3 and '환한 웃음' in page.locator('#necSlots .slot[data-slot="2"]').inner_text())
            check('3컷 영문 프롬프트', 'vertical three-cut photo booth strip' in res_en(page))
            tap(page, chip(page, 'necLayouts', 'strip4'))
            tap(page, chip(page, 'necLayouts', 'grid2x2'))
            check('2×2 4컷 → 슬롯 4 · grid2x2', page.locator('#necSlots .slot').count() == 4 and 'grid2x2' in page.evaluate("() => document.querySelector('#necPreview').className") and '2x2 grid' in res_en(page))
            tap(page, chip(page, 'necLayouts', 'strip4'))

            tap(page, chip(page, 'necFrames', 'pink'))
            check('프레임 파스텔 핑크 → 미리보기·프롬프트 반영', 'fr-pink' in page.evaluate("() => document.querySelector('#necPreview').className") and 'soft pastel pink photo booth frame' in res_en(page) and '파스텔 핑크' in res_ko(page), res_ko(page))
            tap(page, chip(page, 'necFrames', 'vintage'))
            check('프레임 빈티지 필름 반영', 'vintage film frame' in res_en(page))
            tap(page, chip(page, 'necFrames', 'classic'))
            tap(page, chip(page, 'necPeople', 'couple'))
            check('인물 구성 커플 → 프롬프트·요약 반영', 'a loving couple' in res_en(page) and '커플' in res_ko(page), res_ko(page))
            tap(page, chip(page, 'necPeople', 'friends'))

            tap(page, page.locator('#necSlots .slot[data-slot="1"]'))
            check('슬롯 2 선택 상태', page.locator('#necSlots .slot[data-slot="1"]').get_attribute('class').find('on') >= 0)
            tap(page, chip(page, 'necPoses', 'glasses'))
            check('슬롯 2에 포즈 적용', '안경 고쳐 쓰기' in page.locator('#necSlots .slot[data-slot="1"]').inner_text() and 'adjusting glasses' in res_en(page) and '컷2 안경 고쳐 쓰기' in res_ko(page), res_ko(page))
            check('적용 뒤 다음 컷(3)으로 이동', 'on' in page.locator('#necSlots .slot[data-slot="2"]').get_attribute('class'))

            tap(page, page.locator('#necSlots .slot[data-slot="0"]'))
            page.fill('#necCustom', '손 흔들기')
            tap(page, page.locator('#necCustomApply'))
            check('커스텀 포즈 적용', '손 흔들기' in page.locator('#necSlots .slot[data-slot="0"]').inner_text() and 'a custom pose: 손 흔들기' in res_en(page) and '컷1 손 흔들기' in res_ko(page), res_ko(page))
            check('커스텀 입력칸 비워짐', page.input_value('#necCustom') == '')
            page.screenshot(path=os.path.join(SHOTS, 'mobile-necut.png'))
            tap(page, page.locator('#necReset'))
            check('기본 포즈 순서 복원', '시크' in page.locator('#necSlots .slot[data-slot="0"]').inner_text() and '브이' in page.locator('#necSlots .slot[data-slot="1"]').inner_text() and '볼하트' in page.locator('#necSlots .slot[data-slot="2"]').inner_text())

            print('\n[③ 일본 감성 · 계절 · 날씨]')
            page.click('#tabnav [data-tab="jp"]')
            page.wait_for_timeout(200)
            check('일본 감성 탭: 그룹 7·6·6·5', page.locator('#jpBg .chip').count() == 7 and page.locator('#jpSeason .chip').count() == 6 and page.locator('#jpTime .chip').count() == 6 and page.locator('#jpFilm .chip').count() == 5)
            tap(page, chip(page, 'jpBg', 'enoden'))
            tap(page, chip(page, 'jpSeason', 'snow'))
            tap(page, chip(page, 'jpTime', 'golden'))
            tap(page, chip(page, 'jpFilm', 'ilford'))
            en = res_en(page); ko = res_ko(page)
            check('배경·계절·시간·필름 조합 → 영문 프롬프트', 'Enoden train' in en and 'snowflakes' in en and 'golden hour' in en and 'black and white film' in en, en[:160])
            check('일본 감성 한글 요약', '에노덴 건널목' in ko and '함박눈' in ko and '노을 골든아워' in ko and '일포드 흑백' in ko, ko)
            page.fill('#jpSubject', '고양이')
            page.wait_for_timeout(90)
            check('주인공·장면 입력 반영', '고양이' in res_en(page) and '피사체: 고양이' in res_ko(page), res_ko(page))
            page.fill('#jpSubject', '')
            page.wait_for_timeout(90)
            before = res_ko(page)
            changed = False
            for _ in range(5):
                page.click('#jpRandom')
                page.wait_for_timeout(150)
                if res_ko(page) != before:
                    changed = True
                    break
            check('랜덤 조합 뽑기 → 조합 변경', changed and '새로운 일본 감성 조합' in page.inner_text('#toast'), (res_ko(page), page.inner_text('#toast')))
            page.screenshot(path=os.path.join(SHOTS, 'mobile-japan.png'))

            print('\n[④ 댄스 프롬프트 자판기]')
            page.click('#tabnav [data-tab="dance"]')
            page.wait_for_timeout(200)
            check('댄스 탭: 그룹 8·7·6·6', page.locator('#danceGenre .chip').count() == 8 and page.locator('#danceMotion .chip').count() == 7 and page.locator('#danceStage .chip').count() == 6 and page.locator('#danceLook .chip').count() == 6)
            outs = set()
            for i in range(3):
                page.click('#danceRandom')
                page.wait_for_timeout(120)
                spinning = page.evaluate("() => document.querySelector('#danceRandom').disabled && document.querySelector('#danceRandom').classList.contains('spinning')")
                page.wait_for_timeout(1300)
                done = page.evaluate("() => !document.querySelector('#danceRandom').disabled")
                outs.add(res_en(page))
                if i == 0:
                    check('랜덤 뽑기: 스핀 중 비활성 → 끝나면 복귀', spinning and done, (spinning, done))
                    check('랜덤 뽑기 결과: [Genre]/[Motion]/[Stage]/[Look]', all(k in res_en(page) for k in ['[Genre]', '[Motion]', '[Stage]', '[Look]']) and '댄스 프롬프트가 나왔어요' in page.inner_text('#toast'), res_en(page)[:120])
                    check('랜덤 뽑기: 선택 칩 4그룹에 각 1개', page.locator('#danceGenre .chip.on').count() == 1 and page.locator('#danceMotion .chip.on').count() == 1 and page.locator('#danceStage .chip.on').count() == 1 and page.locator('#danceLook .chip.on').count() == 1)
            check('랜덤 3회 중 서로 다른 조합 존재', len(outs) >= 2, len(outs))
            tap(page, chip(page, 'danceGenre', 'ballet'))
            tap(page, chip(page, 'danceMotion', 'jump'))
            tap(page, chip(page, 'danceStage', 'mirror'))
            tap(page, chip(page, 'danceLook', 'pastel'))
            check('장르·동작·무대·의상 직접 선택 반영', 'classical ballet' in res_en(page) and 'frozen at the peak' in res_en(page) and 'wall mirrors' in res_en(page) and 'whip pan camera sweep' in res_en(page), res_en(page)[:200])
            check('댄스 한글 요약', all(k in res_ko(page) for k in ['발레', '점프 클라이맥스', '연습실 거울', '파스텔 교복 · 휩팬']), res_ko(page))
            page.fill('#danceSubject', '5인조 아이돌 그룹')
            page.wait_for_timeout(90)
            check('댄서 입력 반영', '[Dancer] 5인조 아이돌 그룹' in res_en(page) and '댄서: 5인조 아이돌 그룹' in res_ko(page))
            page.screenshot(path=os.path.join(SHOTS, 'mobile-dance.png'))

            print('\n[보관함 · 저장 · JSON]')
            page.click('#tabnav [data-tab="archive"]')
            page.wait_for_timeout(200)
            check('보관함 탭: 빈 상태 안내', '아직 저장한 프롬프트가 없어요' in page.inner_text('#archList'))
            check('보관함 탭에서도 직전(댄스) 프롬프트 유지', page.inner_text('#resBadge') == '댄스 자판기')

            page.click('#btnSave')
            page.wait_for_timeout(200)
            saved_ko = res_ko(page)
            arch = page.evaluate("() => JSON.parse(localStorage.getItem('ywPromptGen.archive.v1') || '[]')")
            check('보관함 저장 → localStorage 1개 · 배지 1', len(arch) == 1 and page.inner_text('#archCount') == '1' and arch[0]['ko'] == saved_ko and arch[0]['tab'] == 'dance', len(arch))
            check('저장 항목에 settings 스냅샷 포함', 'dance' in (arch[0].get('data') or {}) and arch[0]['data']['dance']['genreId'] == 'ballet')
            check('보관함 목록에 1개 표시', page.locator('#archList .arch-item').count() == 1 and saved_ko in page.inner_text('#archList'))
            page.screenshot(path=os.path.join(SHOTS, 'mobile-archive-1.png'))

            page.click('#tabnav [data-tab="jp"]')
            page.wait_for_timeout(200)
            page.click('#btnSave')
            page.wait_for_timeout(200)
            check('두 번째 저장 → 2개', page.inner_text('#archCount') == '2')

            page.reload(wait_until='networkidle')
            page.wait_for_timeout(500)
            arch = page.evaluate("() => JSON.parse(localStorage.getItem('ywPromptGen.archive.v1') || '[]')")
            check('새로고침 후 보관함 유지(2개)', len(arch) == 2 and page.inner_text('#archCount') == '2', len(arch))
            check('새로고침 후 현재 탭(일본 감성) 유지 · 프롬프트 복원', not page.locator('#panel-jp').is_hidden() and page.inner_text('#resBadge') == '일본 감성' and len(res_en(page)) > 50)
            page.click('#tabnav [data-tab="archive"]')
            page.wait_for_timeout(200)
            check('보관함 목록 2개 표시', page.locator('#archList .arch-item').count() == 2)
            page.screenshot(path=os.path.join(SHOTS, 'mobile-archive.png'))

            first_ko = page.locator('#archList .arch-item .ai-ko').first.inner_text()
            tap(page, page.locator('#archList .arch-item [data-act="load"]').first)
            page.wait_for_timeout(200)
            check('보관함에서 불러오기 → 탭 전환·프롬프트 복원', res_ko(page) == first_ko and '보관함에서 불러왔어요' in page.inner_text('#toast'), (res_ko(page), first_ko))
            if '발레' in first_ko:
                check('불러온 설정이 칩에도 반영(발레)', 'on' in chip(page, 'danceGenre', 'ballet').get_attribute('class') and page.locator('#panel-dance').is_hidden() is False and page.input_value('#danceSubject') == '5인조 아이돌 그룹')
            else:
                check('불러온 설정이 칩에도 반영(일본)', page.locator('#jpFilm .chip.on').count() == 1 and not page.locator('#panel-jp').is_hidden())

            page.click('#tabnav [data-tab="archive"]')
            page.wait_for_timeout(200)
            tap(page, page.locator('#archList .arch-item [data-act="copy"]').first)
            page.wait_for_timeout(250)
            check('보관함 항목 복사 → 토스트', '복사했어요' in page.inner_text('#toast'), page.inner_text('#toast'))

            with page.expect_download() as dl_info:
                page.click('#btnExport')
            dl = dl_info.value
            fname = dl.suggested_filename
            export_path = os.path.join(TMP, 'export.json')
            dl.save_as(export_path)
            with open(export_path, 'r', encoding='utf-8') as f:
                exported = json.load(f)
            check('JSON 내보내기: 파일명·형식', re.match(r'^YW프롬프트생성기_보관함_\d{8}-\d{4}\.json$', fname) is not None and exported.get('app') == 'YW프롬프트생성기' and len(exported.get('items', [])) == 2, fname)
            check('내보낸 JSON에 프롬프트·설정 포함', all(('en' in i and 'ko' in i and 'data' in i) for i in exported['items']))

            page.set_input_files('#importFile', export_path)
            page.wait_for_timeout(400)
            check('같은 파일 가져오기 → 중복 건너뜀 안내', '새로 가져올 항목이 없어요' in page.inner_text('#toast') and page.inner_text('#archCount') == '2', page.inner_text('#toast'))

            new_item = dict(exported['items'][0])
            new_item['id'] = 'import-test-1'
            new_item['ko'] = new_item['ko'] + ' (가져온 것)'
            new_item['ts'] = int(time.time() * 1000) + 1000
            nodata_item = {'id': 'import-test-2', 'ts': int(time.time() * 1000) + 2000, 'tab': 'tech', 'ko': '스냅샷 없는 항목', 'en': 'A test prompt without data.'}
            imp_path = os.path.join(TMP, 'import.json')
            with open(imp_path, 'w', encoding='utf-8') as f:
                json.dump({'app': 'YW프롬프트생성기', 'version': 1, 'items': [new_item, nodata_item, {'bad': True}]}, f, ensure_ascii=False)
            page.set_input_files('#importFile', imp_path)
            page.wait_for_timeout(400)
            arch = page.evaluate("() => JSON.parse(localStorage.getItem('ywPromptGen.archive.v1') || '[]')")
            check('JSON 가져오기 → 새 항목 2개 추가(총 4개)', len(arch) == 4 and page.inner_text('#archCount') == '4' and '2개를 가져왔어요' in page.inner_text('#toast'), (len(arch), page.inner_text('#toast')))
            check('가져온 항목이 목록에 표시', page.locator('#archList .arch-item').count() == 4 and '(가져온 것)' in page.inner_text('#archList'))

            bad_path = os.path.join(TMP, 'bad.json')
            with open(bad_path, 'w', encoding='utf-8') as f:
                f.write('not json')
            page.set_input_files('#importFile', bad_path)
            page.wait_for_timeout(400)
            check('잘못된 JSON → 오류 안내(보관함 그대로)', '가져올 수 없는 파일' in page.inner_text('#toast') and page.inner_text('#archCount') == '4', page.inner_text('#toast'))

            # 스냅샷 없는 항목 불러오기 → 안내만
            nodata_loc = page.locator('#archList .arch-item').filter(has_text='스냅샷 없는 항목')
            tap(page, nodata_loc.locator('[data-act="load"]'))
            page.wait_for_timeout(150)
            check('스냅샷 없는 항목은 불러오기 안내', '불러올 설정이 없어요' in page.inner_text('#toast'), page.inner_text('#toast'))

            # 가져온 항목 불러오기
            imp_loc = page.locator('#archList .arch-item').filter(has_text='(가져온 것)')
            imp_ko = imp_loc.locator('.ai-ko').inner_text().replace(' (가져온 것)', '')
            tap(page, imp_loc.locator('[data-act="load"]'))
            page.wait_for_timeout(250)
            check('가져온 항목 불러오기 성공(설정으로 프롬프트 재생성)', res_ko(page) == imp_ko and not page.locator('#panel-jp').is_hidden(), (res_ko(page), imp_ko))

            page.click('#tabnav [data-tab="archive"]')
            page.wait_for_timeout(200)
            n_before = page.locator('#archList .arch-item').count()
            tap(page, page.locator('#archList .arch-item [data-act="del"]').first)
            page.wait_for_timeout(200)
            arch = page.evaluate("() => JSON.parse(localStorage.getItem('ywPromptGen.archive.v1') || '[]')")
            check('보관함 삭제 → 1개 감소', page.locator('#archList .arch-item').count() == n_before - 1 and len(arch) == 3 and page.inner_text('#archCount') == '3', (len(arch), page.inner_text('#toast')))

            print('\n[레이아웃 · 터치 크기 · 가로 넘침]')
            for t in ['tech', 'nec', 'jp', 'dance', 'archive']:
                page.click(f'#tabnav [data-tab="{t}"]')
                page.wait_for_timeout(200)
                small = too_small_buttons(page)
                check(f'{t}: 가로 넘침 없음(390px)', overflow_free(page), page.evaluate("() => [document.body.scrollWidth, document.documentElement.scrollWidth, window.innerWidth]"))
                check(f'{t}: 터치 버튼 모두 44px 이상', len(small) == 0, small[:5])

            print('\n[오프라인 PWA]')
            page.goto(BASE, wait_until='networkidle')
            page.wait_for_timeout(600)
            page.evaluate("() => navigator.serviceWorker.ready")
            page.wait_for_timeout(300)
            off = False
            try:
                ctx.set_offline(True)
                page.reload(wait_until='domcontentloaded', timeout=8000)
                page.wait_for_timeout(500)
                off = page.title() == 'YW프롬프트생성기' and len(res_en(page)) > 50 and page.locator('#techChips .chip').count() == 23
            except Exception as e:
                off = False
            finally:
                ctx.set_offline(False)
            check('오프라인 새로고침에서도 앱이 열림(캐시)', off)
            page.wait_for_timeout(300)

            print('\n[PC 1280×800]')
            ctx2 = browser.new_context(viewport={'width': 1280, 'height': 800})
            p2 = ctx2.new_page()
            errors2 = []
            p2.on('console', lambda m: errors2.append('console: ' + m.text) if m.type == 'error' else None)
            p2.on('pageerror', lambda e: errors2.append('pageerror: ' + str(e)))
            p2.goto(BASE, wait_until='networkidle')
            p2.wait_for_timeout(500)
            check('PC: 가로 넘침 없음', overflow_free(p2), p2.evaluate("() => [document.body.scrollWidth, window.innerWidth]"))
            check('PC: 결과 카드 왼쪽 고정(sticky)', p2.evaluate("() => getComputedStyle(document.querySelector('#resultCard')).position") == 'sticky')
            check('PC: 탭 가로 배치', p2.evaluate("() => getComputedStyle(document.querySelector('#tabnav button')).flexDirection") == 'row')
            check('PC: 기법 23개', p2.locator('#techChips .chip').count() == 23)
            check('PC: 펼치기 버튼 숨김', p2.evaluate("() => getComputedStyle(document.querySelector('#btnExpand')).display") == 'none')
            p2.screenshot(path=os.path.join(SHOTS, 'pc-tech.png'))
            tap(p2, chip(p2, 'moodChips', 'dreamy'))
            tap(p2, chip(p2, 'moodChips', 'nostalgic'))
            tap(p2, chip(p2, 'techChips', 'dollyzoom'))
            p2.screenshot(path=os.path.join(SHOTS, 'pc-tech-2.png'))
            p2.click('#tabnav [data-tab="nec"]')
            p2.wait_for_timeout(250)
            p2.screenshot(path=os.path.join(SHOTS, 'pc-necut.png'))
            p2.click('#tabnav [data-tab="jp"]')
            p2.wait_for_timeout(250)
            p2.screenshot(path=os.path.join(SHOTS, 'pc-japan.png'))
            p2.click('#tabnav [data-tab="dance"]')
            p2.wait_for_timeout(250)
            p2.screenshot(path=os.path.join(SHOTS, 'pc-dance.png'))
            check('PC: 콘솔 오류 0', len(errors2) == 0, errors2[:3])
            ctx2.close()

            check('모바일 콘솔 오류 0 · 페이지 오류 0', len(errors) == 0, errors[:5])
            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()

    passed = sum(1 for _, ok, _ in results if ok)
    print(f'\n=== {passed}/{len(results)} 통과 ===')
    if passed != len(results):
        for name, ok, detail in results:
            if not ok:
                print('FAIL:', name, detail)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(run())
