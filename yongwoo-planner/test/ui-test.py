"""YW웹앱기획 PWA — 로컬/실서버 공통 UI 시험.

사용: python3 apps/yongwoo-planner/test/ui-test.py [URL]
  기본 URL = http://localhost:8765/index.html (로컬 http.server)
검사: 기획서 저장·수정·삭제, 보관함 9종 링크, 망고에게 복사(클립보드+안내 시트),
      manifest/아이콘/sw.js 200, 콘솔·페이지 오류 0, PC·폰 가로 넘침 없음.
"""
import asyncio
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

# 이 작업 환경의 크로미움은 시스템 라이브러리를 따로 모아 둔 폴더를 씁니다.
_DEPS = Path("/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu")
if _DEPS.is_dir():
    os.environ["LD_LIBRARY_PATH"] = str(_DEPS) + (
        ":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else ""
    )

from playwright.async_api import async_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765/index.html"
P = urlparse(URL)
ORIGIN = "%s://%s" % (P.scheme, P.netloc)
BASE = URL[:-len("index.html")].rstrip("/") if URL.endswith("index.html") else URL.rstrip("/")
OUT = "/workspace/apps/yongwoo-planner/.test-artifacts"
os.makedirs(OUT, exist_ok=True)

EXPECTED_APPS = [
    ("YW고객관리대장", "https://travelsketch.github.io/customer-ledger/"),
    ("YW입출금관리대장", "https://travelsketch.github.io/customer-ledger/yongwoo-cashbook/"),
    ("YW노트", "https://travelsketch.github.io/customer-ledger/yongwoo-note/"),
    ("YW일정표", "https://travelsketch.github.io/customer-ledger/yongwoo-schedule/"),
    ("YW매일일정표", "https://travelsketch.github.io/customer-ledger/yongwoo-daily/"),
    ("YW트랭글", "https://travelsketch.github.io/customer-ledger/yongwoo-route/"),
    ("예외질환 검색기", "https://travelsketch.github.io/customer-ledger/yongwoo-disease/"),
    ("보험 상담 도우미", "https://travelsketch.github.io/customer-ledger/yongwoo-consult/"),
    ("GA 업무 체크리스트", "https://travelsketch.github.io/customer-ledger/yongwoo-ga-checklist/"),
]

PASS = 0
FAIL = []


def ok(name, cond, extra=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS", name, extra)
    else:
        FAIL.append(name)
        print("FAIL", name, extra)


class Watch:
    def __init__(self, page):
        self.logs = []
        page.on("console", lambda m: self.logs.append(("console", m.type, m.text)))
        page.on("pageerror", lambda e: self.logs.append(("pageerror", str(e))))
        page.on("requestfailed", lambda r: self.logs.append(("requestfailed", r.url, str(r.failure))))

    def errors(self):
        out = []
        for item in self.logs:
            if item[0] == "pageerror":
                out.append(item)
            elif item[0] == "console" and item[1] == "error":
                out.append(item)
        return out


async def new_page(p, viewport, touch=False, tag=""):
    b = await p.chromium.launch()
    ctx = await b.new_context(viewport=viewport, device_scale_factor=2, has_touch=touch,
                              locale="ko-KR", accept_downloads=True)
    try:
        await ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=ORIGIN)
    except Exception:
        pass
    page = await ctx.new_page()
    w = Watch(page)
    return b, ctx, page, w


async def count(page, sel):
    return await page.eval_on_selector_all(sel, "els=>els.length")


async def seed_clear(page):
    await page.goto(URL)
    await page.evaluate("() => { localStorage.clear(); sessionStorage.clear(); }")


async def run_mobile(p):
    print("\n== 모바일 390x844 ==")
    b, ctx, page, w = await new_page(p, {"width": 390, "height": 844}, touch=True)
    await seed_clear(page)
    await page.goto(URL)
    await page.wait_for_timeout(700)

    ok("m title", await page.title() == "YW웹앱기획", await page.title())
    ok("m html data-wide", await page.evaluate("() => document.documentElement.hasAttribute('data-wide')"))
    ok("m lang ko", await page.evaluate("() => document.documentElement.lang") == "ko")
    ok("m theme-color", await page.get_attribute("meta[name='theme-color']", "content") == "#7C3AED")
    ok("m manifest link", await page.get_attribute("link[rel='manifest']", "href") == "./manifest.webmanifest")
    ok("m apple-touch-icon", await page.get_attribute("link[rel='apple-touch-icon']", "href") == "./icon-192.png")
    ok("m no prompt: link", await page.evaluate("() => !document.documentElement.outerHTML.includes('prompt:')"))

    # PWA 파일 응답
    for path, kind in [("manifest.webmanifest", "application/manifest+json"),
                       ("icon.svg", "image/svg+xml"),
                       ("icon-192.png", "image/png"),
                       ("icon-512.png", "image/png"),
                       ("icon-512-maskable.png", "image/png"),
                       ("sw.js", "javascript")]:
        r = await ctx.request.get(BASE + "/" + path)
        ok("m http 200 " + path, r.status == 200, str(r.status))
        ok("m type " + path, kind in (r.headers.get("content-type", "")), r.headers.get("content-type", ""))

    man = json.loads(await (await ctx.request.get(BASE + "/manifest.webmanifest")).text())
    ok("m manifest name", man.get("name") == "YW웹앱기획", man.get("name"))
    ok("m manifest short_name", man.get("short_name") == "웹앱기획", man.get("short_name"))
    ok("m manifest standalone", man.get("display") == "standalone")
    ok("m manifest icons 4", len(man.get("icons", [])) == 4, str(len(man.get("icons", []))))
    ok("m manifest maskable", any(i.get("purpose") == "maskable" for i in man.get("icons", [])))
    ok("m manifest theme", man.get("theme_color") == "#7C3AED")

    # 서비스 워커 등록
    sw = await page.evaluate("""async () => {
        if (!('serviceWorker' in navigator)) return 'no-api';
        const regs = await navigator.serviceWorker.getRegistrations();
        return regs.length ? (regs[0].active ? 'active' : 'registered') : 'none';
    }""")
    ok("m sw registered", sw in ("registered", "active"), sw)

    ok("m initial empty", await count(page, "#cards .spec[data-id]") == 0)
    ok("m tabs 2", await count(page, ".tab") == 2)

    # ── 기획서 저장 ──
    await page.fill("#f-title", "YW보험만기관리")
    await page.fill("#f-purpose", "고객 보험 만기·납입일을 한눈에 보기")
    await page.select_option("#f-ref", "YW고객관리대장")
    await page.click(".chip[data-feat='검색·필터']")
    await page.fill("#f-notes", "첫 화면에 이번 달 만기 고객 3명을 크게 보여 주세요.")
    await page.click("#btnSave")
    await page.wait_for_timeout(350)

    specs = await page.evaluate("""() => Object.keys(localStorage).filter(k=>k.startsWith('spec:'))
        .map(k=>JSON.parse(localStorage.getItem(k)))""")
    ok("m save 1 spec", len(specs) == 1, str(len(specs)))
    s0 = specs[0] if specs else {}
    ok("m save fields", s0.get("title") == "YW보험만기관리" and s0.get("referenceApp") == "YW고객관리대장"
       and "검색·필터" in (s0.get("features") or []) and s0.get("status") == "구상 중", json.dumps(s0, ensure_ascii=False)[:160])
    ok("m save principles", s0.get("principles") == ["github", "pc"], str(s0.get("principles")))
    ok("m card shown", await count(page, "#cards .spec[data-id]") == 1)
    ok("m card title", "YW보험만기관리" in await page.inner_text("#cards"))
    ok("m toast saved", "저장했어요" in await page.inner_text("#toast"))

    # ── 망고에게 제작 맡기기 (카드) : 클립보드 + 안내 시트 ──
    await page.click("#cards .spec .act.ask")
    await page.wait_for_timeout(400)
    ok("m sheet open", not await page.evaluate("() => document.getElementById('askSheet').hidden"))
    ok("m sheet title 복사", "복사됐어요" in await page.inner_text("#askTitle"))
    lead = await page.inner_text("#askLead")
    ok("m sheet lead 붙여넣기", "붙여넣어" in lead and "YW보험만기관리" in lead, lead[:80])
    body = await page.inner_text("#askText")
    ok("m copied text title", "■ 앱 이름: YW보험만기관리" in body, body[:120])
    ok("m copied text purpose", "고객 보험 만기·납입일을 한눈에 보기" in body)
    ok("m copied text features", "검색·필터" in body)
    ok("m copied text principle", "travelsketch/customer-ledger" in body and "PC 연동" in body)
    ok("m copied text notes", "이번 달 만기 고객 3명" in body)
    clip = await page.evaluate("() => navigator.clipboard.readText()")
    ok("m clipboard equals", clip.strip() == body.strip(), clip[:60])
    ok("m sheet JSON button", await count(page, "#askExport") == 1)

    # JSON 내보내기 버튼 → 다운로드
    try:
        async with page.expect_download(timeout=5000) as dl:
            await page.click("#askExport")
        d = await dl.value
        ok("m sheet export download", "YW웹앱기획" in d.suggested_filename, d.suggested_filename)
    except Exception as e:
        ok("m sheet export download", False, str(e)[:80])

    await page.click("#askClose")
    ok("m sheet closed", await page.evaluate("() => document.getElementById('askSheet').hidden"))

    # ── 수정 ──
    await page.click("#cards .spec [data-act='edit']")
    await page.wait_for_timeout(200)
    ok("m edit prefill", await page.input_value("#f-title") == "YW보험만기관리")
    ok("m edit note", "고치는 중" in await page.inner_text("#editNoteTxt"))
    await page.fill("#f-title", "YW보험만기관리 v2")
    await page.click("#btnSave")
    await page.wait_for_timeout(300)
    specs = await page.evaluate("""() => Object.keys(localStorage).filter(k=>k.startsWith('spec:'))
        .map(k=>JSON.parse(localStorage.getItem(k)))""")
    ok("m edit keeps 1 spec", len(specs) == 1, str(len(specs)))
    ok("m edit title", specs and specs[0].get("title") == "YW보험만기관리 v2", specs[0].get("title") if specs else "")
    ok("m edit card", "YW보험만기관리 v2" in await page.inner_text("#cards"))

    # ── 상태 변경 ──
    await page.select_option("#cards .spec select[data-act='status']", "배포 완료")
    await page.wait_for_timeout(250)
    specs = await page.evaluate("""() => Object.keys(localStorage).filter(k=>k.startsWith('spec:'))
        .map(k=>JSON.parse(localStorage.getItem(k)))""")
    ok("m status saved", specs and specs[0].get("status") == "배포 완료", specs[0].get("status") if specs else "")

    # ── 상단 망고 버튼: 최근 기획서 복사 ──
    await page.click("#askTop")
    await page.wait_for_timeout(350)
    body2 = await page.inner_text("#askText")
    ok("m top ask copies latest", "YW보험만기관리 v2" in body2, body2[:80])
    await page.click("#askClose")

    # ── 보관함 ──
    await page.click("#tabShelf")
    await page.wait_for_timeout(250)
    ok("m shelf visible", await page.evaluate("() => !document.getElementById('viewShelf').hidden"))
    apps = await page.eval_on_selector_all("#libGrid .app", """els=>els.map(e=>({
        name: e.querySelector('.app-h h3').textContent.trim(),
        href: e.querySelector('a.go').getAttribute('href')}))""")
    ok("m shelf 9 apps", len(apps) == 9, str(len(apps)))
    for name, url in EXPECTED_APPS:
        hit = [a for a in apps if a["name"] == name]
        ok("m shelf link " + name, bool(hit) and hit[0]["href"] == url, hit[0]["href"] if hit else "missing")
    ok("m shelf tab count", await page.inner_text("#tabShelfN") == "9", await page.inner_text("#tabShelfN"))
    # 자기 자신(내 기획서)은 배포 완료 + URL 없음이라 보관함에 끼지 않는다
    ok("m shelf no empty-url card", all(a["href"].startswith("https://") for a in apps))

    # 보관함 검색
    await page.fill("#shelfQ", "노트")
    await page.wait_for_timeout(200)
    ok("m shelf search", await count(page, "#libGrid .app") == 1, str(await count(page, "#libGrid .app")))
    await page.click("#shelfClr")
    await page.wait_for_timeout(150)
    ok("m shelf search clear", await count(page, "#libGrid .app") == 9)

    # 9종 실제 주소 응답 확인
    bad = []
    for name, url in EXPECTED_APPS:
        try:
            r = await ctx.request.get(url, timeout=20000)
            if r.status != 200:
                bad.append((name, r.status))
        except Exception as e:
            bad.append((name, str(e)[:40]))
    ok("m live 9 links 200", not bad, str(bad))

    # ── 삭제 ──
    await page.click("#tabPlan")
    await page.wait_for_timeout(200)
    await page.click("#cards .spec [data-act='del']")
    ok("m del confirm", await page.is_visible("#cards .spec .confirm"))
    await page.click("#cards .spec [data-act='del-yes']")
    await page.wait_for_timeout(250)
    ok("m deleted", await page.evaluate("""() => Object.keys(localStorage).filter(k=>k.startsWith('spec:')).length""") == 0)
    ok("m empty state", "아직 저장한 기획서가 없어요" in await page.inner_text("#cards"))

    # 가로 넘침
    ok("m no h-overflow", await page.evaluate("() => document.documentElement.scrollWidth <= innerWidth + 1"),
       str(await page.evaluate("() => [document.documentElement.scrollWidth, innerWidth]")))

    # 모바일 화면 캡처 (기획서 하나 다시 넣고)
    await page.evaluate("""() => localStorage.setItem('spec:p1', JSON.stringify({
        id:'p1', title:'YW보험만기관리', purpose:'고객 보험 만기·납입일을 한눈에 보기',
        referenceApp:'YW고객관리대장', features:['검색·필터','체크리스트·알림','엑셀·JSON 백업'],
        deployTarget:'GitHub Pages 웹앱 (폰 홈 화면 설치)', notes:'첫 화면에 이번 달 만기 고객을 크게 보여 주세요.',
        status:'구상 중', deployUrl:'', principles:['github','pc'],
        createdAt:'2026-12-04T10:00:00.000Z', updatedAt:'2026-12-04T10:00:00.000Z'}))""")
    await page.goto(URL)
    await page.wait_for_timeout(500)
    await page.evaluate("() => window.scrollTo(0, 0)")
    await page.screenshot(path=os.path.join(OUT, "mobile-plan.png"), full_page=False)
    await page.click("#cards .spec .act.ask")
    await page.wait_for_timeout(400)
    await page.screenshot(path=os.path.join(OUT, "mobile-ask-sheet.png"))
    await page.click("#askClose")
    await page.click("#tabShelf")
    await page.wait_for_timeout(300)
    await page.screenshot(path=os.path.join(OUT, "mobile-shelf.png"))

    errs = w.errors()
    ok("m no console/page errors", not errs, str(errs[:3]))
    await b.close()


async def run_desktop(p):
    print("\n== PC 1280x800 ==")
    b, ctx, page, w = await new_page(p, {"width": 1280, "height": 800})
    await seed_clear(page)
    await page.goto(URL)
    await page.wait_for_timeout(600)

    ok("d title", await page.title() == "YW웹앱기획")
    ok("d brand subtitle", "기획서" in await page.inner_text(".brand p"))
    # 2단 배치 (작성란 왼쪽 440px, 목록 오른쪽)
    boxes = await page.evaluate("""() => {
        const c = document.getElementById('compose').getBoundingClientRect();
        const l = document.querySelector('.list').getBoundingClientRect();
        return {cw: c.width, cx: c.x, lx: l.x, sameTop: Math.abs(c.y - l.y) < 20};
    }""")
    ok("d two columns", boxes["lx"] > boxes["cx"] + boxes["cw"] - 5 and boxes["sameTop"], json.dumps(boxes))
    ok("d banner hidden", not await page.is_visible(".banner"))
    ok("d no h-overflow", await page.evaluate("() => document.documentElement.scrollWidth <= innerWidth + 1"),
       str(await page.evaluate("() => [document.documentElement.scrollWidth, innerWidth]")))

    # 저장 → 상단 망고 버튼 복사
    await page.fill("#f-title", "YW영업일지")
    await page.fill("#f-purpose", "하루 영업 활동을 3줄로 남기기")
    await page.click("#btnSave")
    await page.wait_for_timeout(300)
    ok("d saved", await count(page, "#cards .spec[data-id]") == 1)

    await page.click("#askTop")
    await page.wait_for_timeout(400)
    ok("d sheet open", not await page.evaluate("() => document.getElementById('askSheet').hidden"))
    body = await page.inner_text("#askText")
    ok("d top copies latest", "YW영업일지" in body and "GitHub" in body, body[:80])
    clip = await page.evaluate("() => navigator.clipboard.readText()")
    ok("d clipboard equals", clip.strip() == body.strip())
    await page.evaluate("() => window.scrollTo(0, 0)")
    await page.screenshot(path=os.path.join(OUT, "pc-ask-sheet.png"))
    # ESC 닫기
    await page.keyboard.press("Escape")
    ok("d esc closes", await page.evaluate("() => document.getElementById('askSheet').hidden"))
    ok("d body scroll restored", await page.evaluate("() => document.body.style.overflow") == "")

    # 배너(모바일 전용)는 PC에서 숨김이지만 버튼 자체는 동작 확인
    ok("d banner-ask exists", await count(page, ".banner-ask") == 1)

    await page.evaluate("() => window.scrollTo(0, 0)")
    await page.wait_for_timeout(200)
    await page.screenshot(path=os.path.join(OUT, "pc-plan.png"))
    errs = w.errors()
    ok("d no console/page errors", not errs, str(errs[:3]))
    await b.close()


async def main():
    async with async_playwright() as p:
        await run_mobile(p)
        await run_desktop(p)
    print("\n==== RESULT: %d passed, %d failed ====" % (PASS, len(FAIL)))
    if FAIL:
        print("FAILED:", ", ".join(FAIL))
        sys.exit(1)


asyncio.run(main())
