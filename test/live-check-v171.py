#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""실서버(GitHub Pages) 확인 — https://travelsketch.github.io/customer-ledger/"""
import os, sys
DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(DEPS):
    os.environ["LD_LIBRARY_PATH"] = DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")
from playwright.sync_api import sync_playwright

LIVE = "https://travelsketch.github.io/customer-ledger/"
OUT = "/workspace/artifacts/yw-ledger-select-fix"
os.makedirs(OUT, exist_ok=True)
PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append((name, detail))
    print(("  통과 " if ok else "  실패 ") + name + ("" if ok else "  → " + str(detail)[:300]), flush=True)


SEED = """() => {
  localStorage.setItem('customerLedger.v1', JSON.stringify({version:1, rev:1, deleted:{}, fileIds:{},
    customers: [
      { id:'live1', name:'테스트고객', birth:'1965-01-01', phone:'010-0000-0000', address:'부산광역시 해운대구',
        job:'세무사', jobDuty:'개인사업', insurances:[{ id:'i1', company:'DB손해보험', product:'암보험', monthlyFee:50000, payDay:'20' }],
        files:[], createdAt:'2026-01-01T00:00:00.000Z' },
      { id:'live2', name:'두번째고객', birth:'1970-02-02', phone:'010-1111-1111', insurances:[], files:[] }
    ]}));
}"""

with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="ko-KR",
                        device_scale_factor=2)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    pg.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
    pg.goto(LIVE + "index.html", wait_until="load")
    pg.wait_for_timeout(2500)
    check("실서버 버전 v1.7.1", pg.evaluate("() => window.__ledger.version") == "1.7.1",
          pg.evaluate("() => window.__ledger.version"))
    pg.evaluate(SEED)
    pg.reload(wait_until="load")
    pg.wait_for_timeout(1500)
    check("실서버: 서비스 워커 새 캐시", any("v1.7.1" in c for c in pg.evaluate("async () => await caches.keys()")),
          pg.evaluate("async () => await caches.keys()"))

    pg.fill("#search", "테스트고객")
    pg.wait_for_timeout(600)
    pg.screenshot(path=f"{OUT}/live-1-search.png")
    pg.evaluate("""() => {
      const el = [...document.querySelectorAll('.card')].find(c => c.textContent.includes('테스트고객'));
      if (el) el.click();
    }""")
    pg.wait_for_timeout(900)
    check("실서버: 검색 후 카드 클릭 → '고객 수정'", pg.inner_text("#modalTitle") == "고객 수정", pg.inner_text("#modalTitle"))
    check("실서버: 선택 인쇄 바가 뜨지 않음",
          pg.evaluate("() => document.getElementById('selectbar').hidden") and
          pg.evaluate("() => !document.body.classList.contains('select-mode')"), "")
    check("실서버: 수정 폼 값 유지", pg.input_value("#f_name") == "테스트고객" and pg.input_value("#f_job") == "세무사",
          pg.input_value("#f_name"))
    pg.screenshot(path=f"{OUT}/live-2-edit.png")
    pg.click("#fDetail")
    pg.wait_for_timeout(800)
    check("실서버: '상세' 버튼 → 상세", "가입보험현황" in pg.inner_text("#modalBody"), pg.inner_text("#modalBody")[:120])
    pg.screenshot(path=f"{OUT}/live-3-detail.png")
    pg.click("#modalClose")
    pg.wait_for_timeout(400)

    pg.click("#btnSelectMode")
    pg.wait_for_timeout(600)
    check("실서버: '선택 인쇄' → 선택 모드",
          pg.evaluate("() => document.body.classList.contains('select-mode')") and
          pg.evaluate("() => !document.getElementById('selectbar').hidden"), "")
    pg.screenshot(path=f"{OUT}/live-4-select.png")
    pg.click("#btnCancelSelect")
    pg.wait_for_timeout(300)

    pg.click("#btnMenuPrint")
    pg.wait_for_timeout(600)
    txt = pg.inner_text("#confirm")
    check("실서버: 메뉴 인쇄 → 고르기 창", "골라서" in txt and "닫기" in txt, txt[:150])
    pg.click("#confirmActions button:has-text('닫기')")
    pg.wait_for_timeout(300)

    uniq = sorted({e.split("\n")[0][:160] for e in errs if "favicon" not in e})
    check("실서버: 콘솔·페이지 오류 0건", len(uniq) == 0, uniq[:5])
    b.close()

print()
print(f"통과 {len(PASS)}건 · 실패 {len(FAIL)}건")
if FAIL:
    sys.exit(1)
