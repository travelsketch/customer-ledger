#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YW고객관리대장 v1.7.1 — 고객을 고르면 ‘수정 화면’이 먼저 열리는지 검증

    python3 test/select-fix-test.py [--root <저장소 경로>] [--shots <사진 폴더>]

- 고객찾기(검색) 후 카드 클릭 → 선택인쇄가 아니라 고객 수정 화면이 바로 열림
- 수정 화면에서 값 수정 · 보험 추가 → 저장 반영, 저장 뒤 화면 닫힘
- 검색어 · 스크롤 위치 · 직업/직무 값 유지, 🎤 음성 입력 동작
- ‘선택 인쇄’는 그 버튼(또는 메뉴 인쇄)을 눌렀을 때만 켜짐, 인쇄 뒤 자동 해제
- PC 1280px: 카드 클릭 → 수정 화면 + 오른쪽 패널, ‘상세’ 버튼으로 읽기용 상세
- 콘솔·페이지 오류 0건, 서비스 워커 v1.7.1 캐시
"""
import os
import sys
import argparse
import threading
import functools

DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(DEPS):
    os.environ["LD_LIBRARY_PATH"] = DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ROOT = os.path.dirname(HERE)
PORT = 8881
BASE = f"http://127.0.0.1:{PORT}"

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append((name, detail))
    line = ("  통과 " if ok else "  실패 ") + name
    if not ok and detail:
        line += "  → " + str(detail)[:400]
    print(line, flush=True)


MOCK = r"""
window.__rec = { started: 0, stopped: 0, text: '' };
window.SpeechRecognition = window.webkitSpeechRecognition = function () {
  var rec = this;
  rec.lang = ''; rec.continuous = false; rec.interimResults = false; rec.maxAlternatives = 1;
  rec.start = function () {
    window.__rec.started++;
    var text = window.__rec.text;
    setTimeout(function () { if (rec.onstart) rec.onstart(); }, 0);
    setTimeout(function () {
      if (rec.onresult) rec.onresult({ resultIndex: 0, results: [{ 0: { transcript: text }, isFinal: true, length: 1 }] });
    }, 90);
  };
  rec.stop = function () {
    window.__rec.stopped++;
    setTimeout(function () { if (rec.onend) rec.onend(); }, 10);
  };
  rec.abort = rec.stop;
};
"""

JS_CHIP_FOR = """
(sel) => {
  const el = document.querySelector(sel);
  if (!el) return { err: 'no-field' };
  const r = el.getBoundingClientRect();
  const cy = r.top + Math.min(Math.max(r.height / 2, 13), 22);
  const chips = [...document.querySelectorAll('.ywv-chip')].filter(c => !c.hidden);
  let best = null, bd = 1e9;
  chips.forEach(c => {
    const q = c.getBoundingClientRect();
    const cx = q.x + q.width / 2, yc = q.y + q.height / 2;
    const insideX = cx > r.left + 4 && cx < Math.min(r.right, innerWidth) + 2;
    const d = Math.abs(yc - cy) + (insideX ? 0 : 900);
    if (d < bd) { bd = d; best = c; }
  });
  if (!best || bd > 16) return { err: 'no-chip', chips: chips.length };
  const q = best.getBoundingClientRect();
  return { x: q.x + q.width / 2, y: q.y + q.height / 2, w: q.width, dist: bd };
}
"""

SEED = """() => {
  localStorage.setItem('customerLedger.v1', JSON.stringify({version:1, rev:1, deleted:{}, fileIds:{},
    customers: [
      { id:'c1', name:'홍길동', birth:'1965-01-01', phone:'010-1111-2222', address:'부산광역시 해운대구 센텀중앙로 97',
        job:'세무사', jobDuty:'개인사업', memo:'기존 메모',
        insurances:[{ id:'i1', company:'DB손해보험', product:'무배당 암보험', policyNo:'2019-1234-5678',
                      startDate:'2024-01-01', endDate:'2034-01-01', monthlyFee:50000, payDay:'20', status:'유지' }],
        files:[], createdAt:'2026-01-01T00:00:00.000Z' },
      { id:'c2', name:'김영희', birth:'1970-02-02', phone:'010-3333-4444', address:'부산광역시 사하구 당리동',
        job:'간호사', jobDuty:'병동', insurances:[], files:[], createdAt:'2026-01-02T00:00:00.000Z' }
    ]}));
}"""


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class Server(ThreadingHTTPServer):
    def handle_error(self, *a):
        pass


def serve(root):
    srv = Server(("127.0.0.1", PORT), functools.partial(Quiet, directory=root))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def new_page(browser, w=390, h=844):
    ctx = browser.new_context(viewport={"width": w, "height": h}, is_mobile=(w < 600), has_touch=(w < 600),
                              locale="ko-KR", device_scale_factor=2)
    ctx.add_init_script(MOCK)
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    pg.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
    return ctx, pg, errs


def errkey(e):
    return e.split("\n")[0][:160]


def dictation(pg, selector, text):
    pg.evaluate("(t) => { window.__rec.started = 0; window.__rec.stopped = 0; window.__rec.text = t; }", text)
    box = pg.evaluate(JS_CHIP_FOR, selector)
    if not isinstance(box, dict) or "x" not in box:
        return {"ok": False, "reason": box}
    pg.mouse.click(box["x"], box["y"])
    pg.wait_for_timeout(320)
    if pg.evaluate("() => { var b = document.getElementById('ywvBar'); return b && !b.hidden; }"):
        pg.click("#ywvBar .ywv-stop")
        pg.wait_for_timeout(200)
    return {"ok": True}


def card_for(pg, name, scroll=False):
    pg.evaluate("""([n, sc]) => {
      const el = [...document.querySelectorAll('.card')].find(c => c.querySelector('.cname') && c.querySelector('.cname').textContent.trim() === n);
      if (!el) return;
      if (sc) el.scrollIntoView({block: 'center'});
      el.click();
    }""", [name, scroll])


def cust(pg, name):
    return pg.evaluate("""(n) => {
      const c = (window.__ledger.db.customers || []).find(x => x.name === n);
      if (!c) return null;
      return { phone: c.phone, job: c.job, jobDuty: c.jobDuty,
               ins: (c.insurances || []).map(i => ({ company: i.company, product: i.product, fee: i.monthlyFee })) };
    }""", name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--shots", default="/workspace/artifacts/yw-ledger-select-fix")
    args = ap.parse_args()
    shots = args.shots
    os.makedirs(shots, exist_ok=True)
    serve(os.path.abspath(args.root))

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])

        # ================= 모바일 390px =================
        ctx, pg, errs = new_page(browser)
        pg.goto(BASE + "/index.html", wait_until="load")
        pg.wait_for_timeout(700)
        pg.evaluate(SEED)
        pg.reload(wait_until="load")
        pg.wait_for_timeout(900)

        check("앱 버전 v1.7.1", pg.evaluate("() => window.__ledger.version") == "1.7.1",
              pg.evaluate("() => window.__ledger.version"))

        # --- 고객찾기 → 카드 클릭 ---
        pg.fill("#search", "홍길동")
        pg.wait_for_timeout(450)
        check("검색 결과 1명", pg.evaluate("() => document.querySelectorAll('.card').length") == 1, "")
        pg.evaluate("() => window.scrollBy(0, 160)")
        pg.wait_for_timeout(300)
        scroll_before = pg.evaluate("() => window.scrollY")
        card_for(pg, "홍길동")
        pg.wait_for_timeout(700)
        check("검색 후 카드 클릭 → 모달 제목 '고객 수정'",
              pg.inner_text("#modalTitle") == "고객 수정", pg.inner_text("#modalTitle"))
        check("검색 후 카드 클릭 → 선택바(선택 인쇄)가 뜨지 않음",
              pg.evaluate("() => document.getElementById('selectbar').hidden") and
              pg.evaluate("() => !document.body.classList.contains('select-mode')"), "")
        check("수정 화면: 이름 값", pg.input_value("#f_name") == "홍길동", pg.input_value("#f_name"))
        check("수정 화면: 직업·직무 값 유지",
              pg.input_value("#f_job") == "세무사" and pg.input_value("#f_job_duty") == "개인사업",
              pg.input_value("#f_job") + "/" + pg.input_value("#f_job_duty"))
        pg.screenshot(path=f"{shots}/mobile-1-edit-open.png")

        # --- 수정 화면에서 값 수정 + 보험 추가 ---
        pg.fill("#f_phone", "010-9999-8888")
        pg.click("#btnAddIns")
        pg.wait_for_timeout(300)
        blocks = pg.query_selector_all("#insWrap .ins-block")
        check("보험 추가: 블록 2개", len(blocks) == 2, len(blocks))
        nb = blocks[-1]
        nb.query_selector('[data-f="company"]').fill("삼성화재")
        nb.query_selector('[data-f="product"]').fill("무배당 실손보험")
        nb.query_selector('[data-f="monthlyFee"]').fill("30000")
        nb.query_selector('[data-f="payDay"]').fill("25")
        pg.screenshot(path=f"{shots}/mobile-2-edit-insurance.png")

        # --- 🎤 음성 입력: 직무 칸 ---
        pg.fill("#f_job_duty", "")
        pg.eval_on_selector("#f_job_duty", "e => e.scrollIntoView({block: 'center'})")
        pg.wait_for_timeout(300)
        r = dictation(pg, "#f_job_duty", "법인 세무 자문")
        pg.wait_for_timeout(400)
        check("🎤 음성 입력: 직무 칸 반영", r.get("ok") and pg.input_value("#f_job_duty") == "법인 세무 자문",
              str(r) + " / " + pg.input_value("#f_job_duty"))

        pg.click("#fSave")
        pg.wait_for_timeout(1000)
        check("저장: 수정 화면 닫힘", pg.evaluate("() => document.getElementById('modal').hidden"), "")
        saved = cust(pg, "홍길동")
        check("저장: 전화번호 반영", saved and saved["phone"] == "010-9999-8888", saved)
        check("저장: 직무(음성 입력) 반영", saved and saved["jobDuty"] == "법인 세무 자문", saved)
        check("저장: 보험 2건 · 새 보험 반영",
              saved and len(saved["ins"]) == 2 and any(i["company"] == "삼성화재" for i in saved["ins"]), saved)
        card_txt = pg.evaluate("""() => {
          const el = [...document.querySelectorAll('.card')].find(c => c.textContent.includes('홍길동'));
          return el ? el.innerText : '';
        }""")
        check("목록 카드: 보험 2건 표시", "보험 2건" in card_txt, card_txt[:200])
        check("저장 뒤 목록: 검색어 유지", pg.input_value("#search") == "홍길동", pg.input_value("#search"))
        pg.screenshot(path=f"{shots}/mobile-3-saved-list.png")

        # --- 수정 화면에서 ‘상세’ ---
        card_for(pg, "홍길동")
        pg.wait_for_timeout(600)
        pg.click("#fDetail")
        pg.wait_for_timeout(600)
        detail = pg.inner_text("#modalBody")
        check("상세: 직무 표시", "법인 세무 자문" in detail, detail[:200])
        check("상세: 인쇄 버튼 있음", pg.evaluate("() => !!document.getElementById('dPrint')"), "")
        pg.screenshot(path=f"{shots}/mobile-4-detail.png")
        pg.click("#modalClose")
        pg.wait_for_timeout(400)
        after_scroll = pg.evaluate("() => window.scrollY")
        check("수정·상세를 닫아도 스크롤 위치 유지", abs(after_scroll - scroll_before) <= 8,
              f"{scroll_before} → {after_scroll}")

        # --- 선택 인쇄: 버튼을 눌렀을 때만 ---
        pg.click("#btnSelectMode")
        pg.wait_for_timeout(500)
        check("‘선택 인쇄’ 누름 → 선택 모드 켜짐",
              pg.evaluate("() => document.body.classList.contains('select-mode')") and
              pg.evaluate("() => !document.getElementById('selectbar').hidden"), "")
        check("선택 모드 안내 띠", pg.evaluate("() => !!document.querySelector('.select-banner')"), "")
        pg.screenshot(path=f"{shots}/mobile-5-select-mode.png")
        card_for(pg, "홍길동")
        pg.wait_for_timeout(400)
        check("선택 모드: 카드를 누르면 선택(1명)",
              pg.inner_text("#selCount") == "(1)" and pg.evaluate("() => document.getElementById('modal').hidden"),
              pg.inner_text("#selCount"))
        pg.screenshot(path=f"{shots}/mobile-6-selected.png")
        pg.click("#btnPrintSelected")
        pg.wait_for_timeout(900)
        check("선택 인쇄 → 인쇄 미리보기 열림",
              pg.evaluate("() => !document.getElementById('preview').hidden"), "")
        sheet = pg.inner_text("#sheet")
        check("선택 인쇄: 고른 고객 1명 인쇄물", "홍길동" in sheet, sheet[:200])
        pg.screenshot(path=f"{shots}/mobile-7-print-preview.png")
        check("인쇄 시작 뒤 선택 모드 자동 해제",
              pg.evaluate("() => !document.body.classList.contains('select-mode')") and
              pg.evaluate("() => document.getElementById('selectbar').hidden") and
              pg.evaluate("() => !document.getElementById('bottombar').hidden"), "")
        pg.click("#btnPreviewClose")
        pg.wait_for_timeout(500)
        card_for(pg, "홍길동")
        pg.wait_for_timeout(700)
        check("인쇄 뒤 카드 클릭: 선택이 아니라 '고객 수정' 열림",
              pg.inner_text("#modalTitle") == "고객 수정", pg.inner_text("#modalTitle"))
        pg.click("#fCancel")
        pg.wait_for_timeout(400)

        # --- 선택 모드에서 취소하면 바로 풀림 ---
        pg.click("#btnSelectMode")
        pg.wait_for_timeout(400)
        pg.click("#btnCancelSelect")
        pg.wait_for_timeout(400)
        check("선택 모드 취소 → 보통 목록으로",
              pg.evaluate("() => !document.body.classList.contains('select-mode')") and
              pg.evaluate("() => document.getElementById('selectbar').hidden"), "")

        # --- 메뉴 인쇄: 전체 / 골라서 ---
        pg.click("#btnMenuPrint")
        pg.wait_for_timeout(500)
        menu_txt = pg.inner_text("#confirm")
        check("메뉴 인쇄 → 인쇄 고르기 창",
              pg.evaluate("() => !document.getElementById('confirm').hidden") and "인쇄" in menu_txt, menu_txt[:150])
        check("인쇄 고르기: 골라서 인쇄 · 목록 인쇄 · 닫기",
              "골라서" in menu_txt and "인쇄" in menu_txt and "닫기" in menu_txt, menu_txt[:200])
        pg.screenshot(path=f"{shots}/mobile-8-print-menu.png")
        pg.click("#confirmActions button:has-text('골라서')")
        pg.wait_for_timeout(500)
        check("‘고객 골라서 인쇄’ → 선택 모드", pg.evaluate("() => document.body.classList.contains('select-mode')"), "")
        pg.click("#btnCancelSelect")
        pg.wait_for_timeout(400)

        pg.click("#btnMenuPrint")
        pg.wait_for_timeout(400)
        pg.click("#confirmActions button:has-text('인쇄 1명')")
        pg.wait_for_timeout(800)
        check("메뉴 인쇄 → 지금 목록(홍길동) 인쇄 미리보기",
              pg.evaluate("() => !document.getElementById('preview').hidden") and
              "홍길동" in pg.inner_text("#sheet"), "")
        pg.click("#btnPreviewClose")
        pg.wait_for_timeout(400)

        # --- 아래 바 ‘전체 인쇄’는 바로 인쇄 ---
        pg.fill("#search", "")
        pg.wait_for_timeout(400)
        pg.click("#btnPrintAll")
        pg.wait_for_timeout(800)
        check("아래 바 ‘전체 인쇄’ → 미리보기",
              pg.evaluate("() => !document.getElementById('preview').hidden"), "")
        pg.click("#btnPreviewClose")
        pg.wait_for_timeout(400)
        check("인쇄를 닫아도 선택 모드는 꺼진 상태",
              pg.evaluate("() => !document.body.classList.contains('select-mode')"), "")

        new_errs = [e for e in errs if "favicon" not in e]
        uniq = sorted({errkey(e) for e in new_errs})
        check("모바일: 콘솔·페이지 오류 0건", len(uniq) == 0, uniq[:5])
        ctx.close()

        # ================= PC 1280px =================
        ctx2, pg2, errs2 = new_page(browser, 1280, 900)
        pg2.goto(BASE + "/index.html", wait_until="load")
        pg2.wait_for_timeout(700)
        pg2.evaluate(SEED)
        pg2.reload(wait_until="load")
        pg2.wait_for_timeout(900)
        pg2.fill("#search", "김영희")
        pg2.wait_for_timeout(450)
        check("PC: 검색 결과 1명", pg2.evaluate("() => document.querySelectorAll('.card').length") == 1, "")
        card_for(pg2, "김영희")
        pg2.wait_for_timeout(700)
        check("PC: 카드 클릭 → 수정 화면", pg2.inner_text("#modalTitle") == "고객 수정", pg2.inner_text("#modalTitle"))
        check("PC: 오른쪽 ‘선택한 고객’ 패널", pg2.evaluate("() => !document.getElementById('selPanel').hidden") and
              "김영희" in pg2.inner_text("#selBody"), pg2.inner_text("#selBody")[:120])
        pg2.screenshot(path=f"{shots}/pc-1-edit-open.png")
        pg2.click("#fDetail")
        pg2.wait_for_timeout(700)
        check("PC: ‘상세’ 버튼 → 상세 화면", "가입보험현황" in pg2.inner_text("#modalBody"), "")
        pg2.screenshot(path=f"{shots}/pc-2-detail.png")
        pg2.click("#dPrint")
        pg2.wait_for_timeout(900)
        check("PC: 상세에서 ‘이 고객 인쇄’ → 미리보기",
              pg2.evaluate("() => !document.getElementById('preview').hidden") and "김영희" in pg2.inner_text("#sheet"), "")
        pg2.click("#btnPreviewClose")
        pg2.wait_for_timeout(300)
        check("PC: 인쇄를 닫아도 선택 모드 아님",
              pg2.evaluate("() => !document.body.classList.contains('select-mode')"), "")
        new_errs2 = [e for e in errs2 if "favicon" not in e]
        uniq2 = sorted({errkey(e) for e in new_errs2})
        check("PC: 콘솔·페이지 오류 0건", len(uniq2) == 0, uniq2[:5])

        # 서비스 워커 캐시
        pg2.reload(wait_until="load")
        pg2.wait_for_timeout(1200)
        caches = pg2.evaluate("async () => await caches.keys()")
        check("서비스 워커: v1.7.1 새 캐시", any("v1.7.1" in c for c in caches), caches)
        ctx2.close()
        browser.close()

    print()
    print(f"통과 {len(PASS)}건 · 실패 {len(FAIL)}건")
    if FAIL:
        for n, d in FAIL:
            print("  실패:", n, "→", str(d)[:200])
        sys.exit(1)


if __name__ == "__main__":
    main()
