#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YW고객관리대장 v1.7.1 — '직업'(직업·직무) 항목 검증

    python3 test/job-field-test.py [--root <저장소 경로>] [--shots <사진 폴더>]

- 고객 추가/수정 폼의 '직업' 묶음과 세부 입력칸 '직업'·'직무' 표시
- 🎤 음성 입력 → 저장 → 목록 카드 → 상세 보기 → 수정(값 유지) → 검색(직업/직무)
- 인쇄 미리보기, CSV, .xlsx, JSON 백업, 구글 드라이브 동기화 자료에 반영
- '직업' 칸이 없는 옛 자료(localStorage)도 오류 없이 열림
- 모바일 390px · PC 1280px 스크린샷 저장
"""
import os
import sys
import io
import csv
import json
import time
import zipfile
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
PORT = 8879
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
                              locale="ko-KR", device_scale_factor=2, accept_downloads=True)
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


def find_customer(pg, name):
    return pg.evaluate("""(n) => {
        const c = (window.__ledger.db.customers || []).find(x => x.name === n);
        return c ? { id: c.id, job: c.job, jobDuty: c.jobDuty } : null;
    }""", name)


def mobile_flow(browser, shots):
    ctx, pg, errs = new_page(browser)
    pg.goto(BASE + "/", wait_until="load")
    pg.wait_for_timeout(1500)
    check("앱 버전 v1.7.1", pg.evaluate("() => window.__ledger.version") == "1.7.1",
          pg.evaluate("() => window.__ledger.version"))

    # ── 고객 추가 폼: '직업' 묶음 + 세부 '직업'/'직무' ────────────────
    pg.click("#btnAdd")
    pg.wait_for_timeout(700)
    info = pg.evaluate("""() => {
        const job = document.getElementById('f_job');
        const duty = document.getElementById('f_job_duty');
        const heads = [...document.querySelectorAll('#custForm .section-head h3')].map(h => h.textContent.trim());
        const chipNear = (el) => !!el;
        return {
          job: job ? { lang: job.getAttribute('lang'), im: job.getAttribute('inputmode'), type: job.type } : null,
          duty: duty ? { lang: duty.getAttribute('lang'), im: duty.getAttribute('inputmode'), type: duty.type } : null,
          heads: heads,
          labels: [...document.querySelectorAll('#custForm .card-block .label')].map(l => l.textContent.trim())
                       .filter(t => t === '직업' || t === '직무')
        };
    }""")
    check("폼: 직업 입력칸 있음", info["job"] is not None, info)
    check("폼: 직무 입력칸 있음", info["duty"] is not None, info)
    check("폼: 두 칸 모두 lang=ko · inputmode=text", info["job"] and info["duty"] and
          info["job"]["lang"] == "ko" and info["job"]["im"] == "text" and
          info["duty"]["lang"] == "ko" and info["duty"]["im"] == "text", info)
    check("폼: '직업' 섹션 제목", "직업" in info["heads"], info["heads"])
    check("폼: 세부 항목 이름 '직업'·'직무'", sorted(info["labels"]) == ["직무", "직업"], info["labels"])

    pg.evaluate("document.getElementById('f_job').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(500)
    chips = pg.evaluate("""() => {
        const near = (id) => {
          const el = document.getElementById(id); const r = el.getBoundingClientRect();
          const cy = r.top + Math.min(Math.max(r.height / 2, 13), 22);
          return [...document.querySelectorAll('.ywv-chip')].filter(c => !c.hidden).some(c => {
            const q = c.getBoundingClientRect();
            const cx = q.x + q.width / 2, yc = q.y + q.height / 2;
            return Math.abs(yc - cy) < 16 && cx > r.left + 4 && cx < Math.min(r.right, innerWidth) + 2;
          });
        };
        return { job: near('f_job'), duty: near('f_job_duty') };
    }""")
    check("폼: 직업 칸에 🎤 버튼", chips["job"], chips)
    check("폼: 직무 칸에 🎤 버튼", chips["duty"], chips)
    pg.screenshot(path=f"{shots}/mobile-form-job.png")

    r1 = dictation(pg, "#f_job", "세무사")
    r2 = dictation(pg, "#f_job_duty", "개인사업자 세무 상담")
    check("폼: 🎤로 직업 입력", r1.get("ok") and pg.input_value("#f_job") == "세무사",
          (r1, pg.input_value("#f_job")))
    check("폼: 🎤로 직무 입력", r2.get("ok") and pg.input_value("#f_job_duty") == "개인사업자 세무 상담",
          (r2, pg.input_value("#f_job_duty")))
    pg.screenshot(path=f"{shots}/mobile-form-job-voice.png")

    # 나머지 필수 값 + 저장
    pg.fill("#f_name", "한상철")
    pg.fill("#f_phone", "010-9876-5432")
    pg.click("#fSave")
    pg.wait_for_timeout(900)
    saved = find_customer(pg, "한상철")
    check("저장: 직업 값", saved and saved["job"] == "세무사", saved)
    check("저장: 직무 값", saved and saved["jobDuty"] == "개인사업자 세무 상담", saved)
    card = pg.evaluate("""() => {
        const el = [...document.querySelectorAll('.card')].find(c => c.textContent.includes('한상철'));
        return el ? el.innerText : '';
    }""")
    check("목록 카드: 직업 줄 표시", "직업" in card and "세무사" in card and "개인사업자 세무 상담" in card, card)
    pg.evaluate("""() => {
        const el = [...document.querySelectorAll('.card')].find(c => c.textContent.includes('한상철'));
        if (el) el.scrollIntoView({block: 'center'});
    }""")
    pg.wait_for_timeout(500)
    card_el = pg.query_selector(".card")
    if card_el:
        card_el.screenshot(path=f"{shots}/mobile-card-job.png")
    pg.screenshot(path=f"{shots}/mobile-list-job.png")

    # ── 카드를 누르면 상세가 아니라 수정 화면이 먼저 (v1.7.1) ─────
    pg.evaluate("""() => {
        [...document.querySelectorAll('.card')].find(c => c.textContent.includes('한상철')).click();
    }""")
    pg.wait_for_timeout(700)
    check("카드 클릭: 수정 화면이 먼저 열림", pg.inner_text("#modalTitle") == "고객 수정", pg.inner_text("#modalTitle"))
    check("수정: 직업 값 유지", pg.input_value("#f_job") == "세무사", pg.input_value("#f_job"))
    check("수정: 직무 값 유지", pg.input_value("#f_job_duty") == "개인사업자 세무 상담", pg.input_value("#f_job_duty"))
    pg.screenshot(path=f"{shots}/mobile-edit-job.png")

    # ── 수정 화면에서 ‘상세’로 읽기 전용 상세 ─────────────────
    pg.click("#fDetail")
    pg.wait_for_timeout(700)
    detail = pg.inner_text("#modalBody")
    check("상세: 직업 줄", "직업" in detail and "세무사" in detail, detail[:300])
    check("상세: 직무 줄", "직무" in detail and "개인사업자 세무 상담" in detail, detail[:300])
    pg.screenshot(path=f"{shots}/mobile-detail-job.png")

    # ── 수정: 값 유지 + 변경 ────────────────────────────────────
    pg.click("#dEdit")
    pg.wait_for_timeout(900)
    check("수정: 직업 값 유지", pg.input_value("#f_job") == "세무사", pg.input_value("#f_job"))
    check("수정: 직무 값 유지", pg.input_value("#f_job_duty") == "개인사업자 세무 상담", pg.input_value("#f_job_duty"))
    pg.fill("#f_job_duty", "법인 세무 자문")
    pg.click("#fSave")
    pg.wait_for_timeout(900)
    saved2 = find_customer(pg, "한상철")
    check("수정 저장: 직무 변경 반영", saved2 and saved2["jobDuty"] == "법인 세무 자문", saved2)
    check("수정 저장: 저장 뒤 수정 화면 닫힘", pg.evaluate("() => document.getElementById('modal').hidden"), "")
    pg.evaluate("""() => {
        [...document.querySelectorAll('.card')].find(c => c.textContent.includes('한상철')).click();
    }""")
    pg.wait_for_timeout(600)
    pg.click("#fDetail")
    pg.wait_for_timeout(600)
    detail2 = pg.inner_text("#modalBody")
    check("상세: 수정한 직무 표시", "법인 세무 자문" in detail2, detail2[:200])
    pg.click("#modalClose") if pg.evaluate("() => !!document.getElementById('modalClose')") else pg.keyboard.press("Escape")
    pg.wait_for_timeout(400)

    # ── 검색 (직업 / 직무) ─────────────────────────────────────
    for q, label in [("세무사", "직업 이름"), ("법인 세무", "직무 이름")]:
        pg.fill("#search", "")
        pg.fill("#search", q)
        pg.wait_for_timeout(450)
        cards = pg.evaluate("() => [...document.querySelectorAll('.card')].map(c => c.innerText)")
        check(f"검색: {label}('{q}')로 고객 찾기", len(cards) == 1 and "한상철" in cards[0], cards)
    pg.fill("#search", "없는직업이름")
    pg.wait_for_timeout(450)
    check("검색: 없는 직업은 결과 0", pg.evaluate("() => document.querySelectorAll('.card').length") == 0)
    pg.fill("#search", "")
    pg.wait_for_timeout(300)

    # ── 인쇄 미리보기 ──────────────────────────────────────────
    pg.evaluate("""() => {
        const c = window.__ledger.db.customers.find(x => x.name === '한상철');
        window.__ledger.openPrint([c], '한상철 1명');
    }""")
    pg.wait_for_timeout(800)
    sheet = pg.inner_text("#sheet") if pg.evaluate("() => !!document.getElementById('sheet')") else ""
    check("인쇄: 직업·직무 포함", "직업" in sheet and "세무사" in sheet and "직무" in sheet and "법인 세무 자문" in sheet,
          sheet[:400])
    pg.screenshot(path=f"{shots}/mobile-print-job.png")
    pg.click("#btnPreviewClose")
    pg.wait_for_timeout(500)

    # ── CSV · XLSX · JSON 백업 ────────────────────────────────
    pg.click("#btnSettings")
    pg.wait_for_timeout(700)
    with pg.expect_download() as dl:
        pg.click("#sCsv")
        pg.wait_for_timeout(400)
    csv_path = dl.value.path()
    with open(csv_path, "r", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    head = rows[0]
    row = next((r for r in rows[1:] if r and r[0] == "한상철"), None)
    check("CSV: 직업·직무 열 머리글", "직업" in head and "직무" in head, head)
    ok_csv = bool(row) and row[head.index("직업")] == "세무사" and row[head.index("직무")] == "법인 세무 자문"
    check("CSV: 고객 줄에 직업·직무 값", ok_csv, row)

    with pg.expect_download() as dl2:
        pg.click("#sXlsx")
        pg.wait_for_timeout(600)
    xlsx_path = dl2.value.path()
    try:
        from openpyxl import load_workbook
        wb = load_workbook(xlsx_path)
        ws = wb["고객목록"]
        hdr = [c.value for c in ws[1]]
        crow = None
        for r in ws.iter_rows(min_row=2, values_only=True):
            if r[1] == "한상철":
                crow = r
                break
        check("XLSX: 고객목록에 직업·직무 열", "직업" in hdr and "직무" in hdr, hdr)
        ok_x = bool(crow) and crow[hdr.index("직업")] == "세무사" and crow[hdr.index("직무")] == "법인 세무 자문"
        check("XLSX: 고객 줄에 직업·직무 값", ok_x, crow)
    except Exception as e:
        z = zipfile.ZipFile(xlsx_path)
        xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
        check("XLSX: 고객목록에 직업·직무 열", "직업" in xml and "직무" in xml, str(e))
        check("XLSX: 고객 줄에 직업·직무 값", "세무사" in xml and "법인 세무 자문" in xml, str(e))

    with pg.expect_download() as dl3:
        pg.click("#sJson")
        pg.wait_for_timeout(400)
    with open(dl3.value.path(), "r", encoding="utf-8") as f:
        backup = json.load(f)
    items = backup.get("customers") or backup.get("items") or []
    bj = next((c for c in items if c.get("name") == "한상철"), None)
    check("JSON 백업: 직업·직무 저장", bj and bj.get("job") == "세무사" and bj.get("jobDuty") == "법인 세무 자문", bj)

    # JSON 복원 — 같은 백업 파일을 다시 불러와 직업·직무가 살아나는지
    import shutil
    restore_path = "/tmp/ledger-restore-job.json"
    shutil.copy(dl3.value.path(), restore_path)
    pg.set_input_files("#importFile", restore_path)
    pg.wait_for_timeout(700)
    pg.click("#confirmActions button:has-text('전부 바꾸기')")
    pg.wait_for_timeout(1000)
    restored = find_customer(pg, "한상철")
    check("JSON 복원: 직업·직무 유지", restored and restored["job"] == "세무사" and restored["jobDuty"] == "법인 세무 자문",
          restored)
    pg.evaluate("() => { var b = document.getElementById('modalClose'); if (b) b.click(); }")
    pg.wait_for_timeout(300)

    # ── 구글 드라이브 동기화 자료 ─────────────────────────────
    built = pg.evaluate("""async () => {
        const p = await window.__ledger.driveBuild();
        const c = (p.items || []).find(x => x.name === '한상철');
        return c ? { job: c.job, jobDuty: c.jobDuty } : null;
    }""")
    check("드라이브 동기화: 직업·직무 포함", built and built["job"] == "세무사" and built["jobDuty"] == "법인 세무 자문", built)

    # ── 옛 자료(직업 칸 없음) 호환 ────────────────────────────
    pg.evaluate("""() => {
        localStorage.setItem('customerLedger.v1', JSON.stringify({version:1, rev:1, deleted:{}, fileIds:{},
          customers: [{ id: 'oldcust1', name: '옛고객', birth: '1950-01-01', phone: '010-0000-0000',
                       address: '부산 사하구', memo: '예전 자료', insurances: [] }]}));
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(1400)
    old_card = pg.evaluate("""() => {
        const el = [...document.querySelectorAll('.card')].find(c => c.textContent.includes('옛고객'));
        return el ? el.innerText : '';
    }""")
    check("옛 자료: 목록에 빈 직업 줄 없음", "직업" not in old_card, old_card)
    pg.evaluate("""() => { [...document.querySelectorAll('.card')].find(c => c.textContent.includes('옛고객')).click(); }""")
    pg.wait_for_timeout(600)
    check("옛 자료: 카드 클릭 시 수정 화면", pg.inner_text("#modalTitle") == "고객 수정", pg.inner_text("#modalTitle"))
    check("옛 자료: 수정 폼 직업 빈 칸", pg.input_value("#f_job") == "" and pg.input_value("#f_job_duty") == "", "")
    pg.click("#fDetail")
    pg.wait_for_timeout(600)
    old_detail = pg.inner_text("#modalBody")
    check("옛 자료: 상세에 빈 직업 줄 없음", "직업" not in old_detail, old_detail[:200])
    pg.click("#dEdit")
    pg.wait_for_timeout(800)
    check("옛 자료: 수정 폼 직업 빈 칸", pg.input_value("#f_job") == "" and pg.input_value("#f_job_duty") == "", "")
    pg.click("#fSave")
    pg.wait_for_timeout(800)
    old_saved = find_customer(pg, "옛고객")
    check("옛 자료: 직업 비운 채 저장해도 오류 없음", old_saved and old_saved["job"] == "" and old_saved["jobDuty"] == "", old_saved)

    # 직업만 있는 경우 / 직무만 있는 경우 표시
    pg.evaluate("""() => {
        localStorage.removeItem('customerLedger.v1');
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(1200)

    # ── 서비스 워커 새 캐시 ──────────────────────────────────
    pg.wait_for_timeout(800)
    pg.reload(wait_until="load")
    pg.wait_for_timeout(1200)
    caches = pg.evaluate("async () => await caches.keys()")
    check("서비스 워커: v1.7.1 새 캐시", any("v1.7.1" in c for c in caches), caches)

    new_errs = [e for e in errs if "favicon" not in e]
    check("모바일: 콘솔·페이지 오류 0건", len(new_errs) == 0, new_errs[:3])
    ctx.close()


def desktop_flow(browser, shots):
    ctx, pg, errs = new_page(browser, 1280, 900)
    pg.goto(BASE + "/", wait_until="load")
    pg.wait_for_timeout(1500)

    # 샘플 고객으로 PC 화면 확인
    pg.click("#btnSettings")
    pg.wait_for_timeout(600)
    pg.click("#sSample")
    pg.wait_for_timeout(900)
    card = pg.evaluate("""() => {
        const el = [...document.querySelectorAll('.card')].find(c => c.textContent.includes('김영수'));
        return el ? el.innerText : '';
    }""")
    check("PC: 목록 카드에 샘플 직업 표시", "자영업" in card and "식당 운영" in card, card)

    pg.evaluate("""() => {
        const el = [...document.querySelectorAll('.card')].find(c => c.textContent.includes('김영수'));
        window.__ledger.selectPanel(el.getAttribute('data-id'));
    }""")
    pg.wait_for_timeout(600)
    panel = pg.inner_text("#selBody")
    check("PC: '선택한 고객' 패널에 직업·직무", "직업" in panel and "자영업" in panel and "직무" in panel and "식당 운영" in panel,
          panel[:300])
    pg.screenshot(path=f"{shots}/pc-list-job.png")

    pg.evaluate("() => { document.getElementById('btnAddTop').click(); }")
    pg.wait_for_timeout(800)
    pg.evaluate("document.getElementById('f_job').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(500)
    pg.screenshot(path=f"{shots}/pc-form-job.png")
    check("PC: 폼에 직업·직무 칸", pg.evaluate("() => !!(document.getElementById('f_job') && document.getElementById('f_job_duty'))"))

    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)
    new_errs = [e for e in errs if "favicon" not in e]
    check("PC: 콘솔·페이지 오류 0건", len(new_errs) == 0, new_errs[:3])
    ctx.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--shots", default=os.path.join("/workspace", "artifacts", "yw-ledger-job"))
    args = ap.parse_args()
    os.makedirs(args.shots, exist_ok=True)
    srv = serve(os.path.abspath(args.root))
    t0 = time.time()
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        mobile_flow(browser, args.shots)
        desktop_flow(browser, args.shots)
        browser.close()
    print("\n" + "─" * 60)
    print(f"통과 {len(PASS)} · 실패 {len(FAIL)}  ({time.time() - t0:.1f}초)")
    if FAIL:
        print("실패 목록:")
        for n, d in FAIL:
            print(" -", n, "→", str(d)[:300])
    srv.shutdown()
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
