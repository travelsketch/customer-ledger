#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YW고객관리대장 v1.9.3 — 🆔 고객 주민등록번호 13자리 보존 검증

    python3 test/rrn-13-test.py [--root <저장소 경로>] [--shots <사진 폴더>]

- 13자리 숫자는 생년월일을 계산할 수 없는 번호(특이한 7번째 자리·잘못된 날짜)라도
  하이픈 포함 13자리(YYMMDD-GXXXXXX) 그대로 보존되는지
- CSV 가져오기: 기존 고객에게 birth(생년월일)만 있고 rrn 이 비어 있을 때,
  CSV 의 13자리 주민등록번호가 rrn 에 반영되는지
- CSV 가져오기: 같은 고객의 계약이 여러 줄일 때 첫 줄 6자리 · 둘째 줄 13자리면
  대표값으로 13자리를 채택하는지 (기존 고객 · 신규 고객 모두)
- 고객 신규 등록/수정 화면 #f_rrn 에 13자리를 입력하면 자동 하이픈이 되고,
  저장 · 새로 고침 · 수정 재열람 · 상세 화면에 13자리가 모두 표시되는지
- 기존 6자리 생년월일 입력 동작은 그대로인지
- 콘솔·페이지 오류 0건

※ 시험 자료는 모두 이 파일에서 지어낸 가짜 이름·번호입니다. 실제 고객 자료는 없습니다.
"""
import os
import sys
import csv
import time
import shutil
import argparse
import tempfile
import threading
import functools

DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(DEPS):
    os.environ["LD_LIBRARY_PATH"] = DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ROOT = os.path.dirname(HERE)
PORT = 8896
BASE = f"http://127.0.0.1:{PORT}"
VERSION = "1.9.3"

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append((name, detail))
    line = ("  통과 " if ok else "  실패 ") + name
    if not ok and detail:
        line += "  → " + str(detail)[:500]
    print(line, flush=True)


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
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    pg.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
    return ctx, pg, errs


# ────────────────────────────────────────────────────────────
# 시험 자료 — 모두 지어낸 이름·번호입니다 (실제 고객 아님)
# ────────────────────────────────────────────────────────────
CSV_HEADER = ["보험사", "상품명", "증권번호", "계약일자", "납입기간",
              "계약자", "계약자주민등록번호", "피보험자", "피보험자주민등록번호", "보험료"]

CSV_ROWS = [
    # 기존 고객 가상이: birth 만 있고 rrn 은 비어 있음 → 13자리를 rrn 에 반영해야 함
    ["가상생명", "가상암보험", "P-1001", "2024-01-01", "20년납",
     "가상이", "600304-1234567", "가상이", "600304-1234567", "30,000"],
    # 기존 고객 가상삼: 첫 줄 6자리, 둘째 줄 13자리 → 13자리 채택
    ["가상화재", "가상실손", "P-2001", "2023-02-02", "20년납",
     "가상삼", "700101", "가상삼", "700101", "12,000"],
    ["가상화재", "가상운전자", "P-2002", "2025-03-03", "10년납",
     "가상삼", "700101-2345678", "가상삼", "700101-2345678", "15,000"],
    # 신규 고객 가상사: 첫 줄 6자리, 둘째 줄 13자리 → 13자리 채택
    ["가상생명", "가상신규보험", "P-3001", "2022-04-04", "20년납",
     "가상사", "580214", "가상사", "580214", "20,000"],
    ["가상생명", "가상신규보험2", "P-3002", "2024-05-05", "20년납",
     "가상사", "580214-1568013", "가상사", "580214-1568013", "25,000"],
]


def write_csv(path):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\r\n")
        w.writerow(CSV_HEADER)
        w.writerows(CSV_ROWS)
    return path


SEED = """() => {
  localStorage.setItem('customerLedger.v1', JSON.stringify({ version: 1, rev: 5, deleted: {}, fileIds: {},
    customers: [
      { id: 'r1', name: '가상이', birth: '1960-03-04', rrn: '', phone: '010-1111-2222', memo: '생일만 있음',
        createdAt: '2026-01-01T00:00:00.000Z', files: [], insurances: [] },
      { id: 'r2', name: '가상삼', birth: '1970-01-01', rrn: '', phone: '010-2222-3333', memo: '',
        createdAt: '2026-01-01T00:00:00.000Z', files: [], insurances: [] }
    ] }));
}"""


def seed(pg):
    pg.evaluate(SEED)
    pg.reload(wait_until="load")
    pg.wait_for_timeout(1200)


def customers(pg):
    return pg.evaluate("() => JSON.parse(JSON.stringify(window.__ledger.db.customers))")


def by_name(data, name):
    out = [c for c in data if c.get("name") == name]
    return out[0] if out else None


def open_preview(pg, path):
    pg.set_input_files("#csvImportFile", path)
    pg.wait_for_timeout(1000)


def click_card(pg, name):
    pg.evaluate("""(name) => {
        const el = [...document.querySelectorAll('.card')].find(c => c.textContent.includes(name));
        if (el) el.click();
    }""", name)
    pg.wait_for_timeout(700)


def api_checks(pg):
    # 13자리 정상 번호
    got = pg.evaluate("() => window.__ledger.rrn.normalize('6512061234567')")
    check("정규화: 13자리 숫자 → YYMMDD-GXXXXXX", got == "651206-1234567", got)
    got = pg.evaluate("() => window.__ledger.rrn.normalize('651206-1234567')")
    check("정규화: 하이픈 있는 13자리도 그대로", got == "651206-1234567", got)
    got = pg.evaluate("() => window.__ledger.rrn.read('651206-1234567')")
    check("읽기: 13자리 → rrn·birth 모두 계산",
          got == {"rrn": "651206-1234567", "birth": "1965-12-06"}, got)

    # 생년월일 계산이 안 되는 13자리(13월)라도 13자리는 버리지 않음
    got = pg.evaluate("() => window.__ledger.rrn.normalize('6513991234567')")
    check("정규화: 날짜가 이상한 13자리도 13자리 보존", got == "651399-1234567", got)
    got = pg.evaluate("() => window.__ledger.rrn.birth('651399-1234567')")
    check("생일 계산: 날짜가 이상한 13자리는 birth 빈 값", got == "", got)
    got = pg.evaluate("() => window.__ledger.rrn.read('6513991234567')")
    check("읽기: 날짜가 이상한 13자리도 rrn 보존",
          got.get("rrn") == "651399-1234567" and got.get("birth") == "", got)

    # 외국인 등 7·8 등 특이 7번째 자리 13자리
    got = pg.evaluate("() => window.__ledger.rrn.normalize('9001015234567')")
    check("정규화: 7번째 자리 5(외국인) 13자리 보존", got == "900101-5234567", got)
    got = pg.evaluate("() => window.__ledger.rrn.normalize('9001018234567')")
    check("정규화: 7번째 자리 8(외국인) 13자리 보존", got == "900101-8234567", got)

    # 짧은 번호는 기존처럼 birth 로
    got = pg.evaluate("() => window.__ledger.rrn.read('651206')")
    check("읽기: 6자리는 생년월일로(기존 동작)", got == {"rrn": "", "birth": "1965-12-06"}, got)
    got = pg.evaluate("() => window.__ledger.rrn.normalize('651206')")
    check("정규화: 6자리는 rrn 으로 저장하지 않음(기존 동작)", got == "", got)


def csv_flow(browser, shots, csv_path):
    ctx, pg, errs = new_page(browser)
    pg.goto(BASE + "/", wait_until="load")
    pg.wait_for_timeout(1500)
    check("앱 버전 v" + VERSION, pg.evaluate("() => window.__ledger.version") == VERSION,
          pg.evaluate("() => window.__ledger.version"))

    api_checks(pg)

    seed(pg)
    before = by_name(customers(pg), "가상이")
    check("준비: 기존 고객은 birth 만 있고 rrn 은 비어 있음",
          before and before.get("birth") == "1960-03-04" and before.get("rrn") == "", before)

    open_preview(pg, csv_path)
    check("CSV 미리보기: 창이 열림", pg.evaluate("() => !document.getElementById('modal').hidden")
          and "CSV" in pg.inner_text("#modalTitle"), pg.inner_text("#modalTitle"))
    pg.click("#ciRun")
    pg.wait_for_timeout(1200)

    data = customers(pg)
    lee = by_name(data, "가상이")
    check("CSV ①: birth 만 있던 기존 고객에 13자리 rrn 반영",
          lee and lee.get("rrn") == "600304-1234567" and lee.get("birth") == "1960-03-04", lee)
    check("CSV ①: 계약도 등록됨", lee and len(lee.get("insurances") or []) == 1, lee)

    sam = by_name(data, "가상삼")
    check("CSV ②: 기존 고객 두 줄(6자리→13자리) → 13자리 채택",
          sam and sam.get("rrn") == "700101-2345678" and sam.get("birth") == "1970-01-01", sam)
    check("CSV ②: 두 계약 모두 등록", sam and len(sam.get("insurances") or []) == 2, sam)

    sa = by_name(data, "가상사")
    check("CSV ③: 신규 고객 두 줄(6자리→13자리) → 13자리 채택",
          sa and sa.get("rrn") == "580214-1568013" and sa.get("birth") == "1958-02-14", sa)
    check("CSV ③: 신규 고객 계약 2건", sa and len(sa.get("insurances") or []) == 2, sa)

    # 새로 고침(normalizeCustomer 를 거침) 뒤에도 13자리가 그대로인지
    pg.reload(wait_until="load")
    pg.wait_for_timeout(1200)
    data2 = customers(pg)
    check("CSV 새로 고침 뒤에도 13자리 유지(가상이)",
          (by_name(data2, "가상이") or {}).get("rrn") == "600304-1234567", by_name(data2, "가상이"))
    check("CSV 새로 고침 뒤에도 13자리 유지(가상삼)",
          (by_name(data2, "가상삼") or {}).get("rrn") == "700101-2345678", by_name(data2, "가상삼"))
    check("CSV 새로 고침 뒤에도 13자리 유지(가상사)",
          (by_name(data2, "가상사") or {}).get("rrn") == "580214-1568013", by_name(data2, "가상사"))

    # 상세 화면에도 13자리가 모두 표시되는지
    click_card(pg, "가상이")
    pg.click("#fDetail")
    pg.wait_for_timeout(700)
    detail = pg.inner_text("#modalBody")
    check("CSV 상세: 13자리 주민등록번호 표시", "600304-1234567" in detail, detail[:300])
    pg.screenshot(path=f"{shots}/csv-detail-rrn.png")
    pg.click("#modalClose")
    pg.wait_for_timeout(300)

    # 콘솔 오류
    new_errs = [e for e in errs if "favicon" not in e]
    check("CSV 흐름: 콘솔·페이지 오류 0건", len(new_errs) == 0, new_errs[:3])
    ctx.close()


def form_flow(browser, shots):
    ctx, pg, errs = new_page(browser)
    pg.goto(BASE + "/", wait_until="load")
    pg.wait_for_timeout(1500)
    pg.evaluate("""() => {
        localStorage.setItem('customerLedger.v1', JSON.stringify({ version: 1, rev: 1, deleted: {}, fileIds: {}, customers: [] }));
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(1200)

    # ── 신규 등록 ──────────────────────────────────────────────
    pg.click("#btnAdd")
    pg.wait_for_timeout(500)
    pg.fill("#f_name", "가상폼")
    pg.fill("#f_rrn", "6512061234567")
    pg.wait_for_timeout(200)
    check("폼 신규: 13자리 입력 → 자동 하이픈", pg.input_value("#f_rrn") == "651206-1234567",
          pg.input_value("#f_rrn"))
    pg.screenshot(path=f"{shots}/form-rrn-input.png")
    pg.click("#fSave")
    pg.wait_for_timeout(1000)
    saved = by_name(customers(pg), "가상폼")
    check("폼 신규 저장: rrn 13자리", saved and saved.get("rrn") == "651206-1234567", saved)
    check("폼 신규 저장: 생년월일 자동 계산", saved and saved.get("birth") == "1965-12-06", saved)

    # ── 새로 고침 후 재열람 ────────────────────────────────────
    pg.reload(wait_until="load")
    pg.wait_for_timeout(1200)
    saved2 = by_name(customers(pg), "가상폼")
    check("새로 고침 뒤 저장값 유지: rrn 13자리",
          saved2 and saved2.get("rrn") == "651206-1234567" and saved2.get("birth") == "1965-12-06", saved2)

    click_card(pg, "가상폼")
    check("수정 화면 열림", pg.inner_text("#modalTitle") == "고객 수정", pg.inner_text("#modalTitle"))
    check("수정 재열람: #f_rrn 에 13자리 전체 표시", pg.input_value("#f_rrn") == "651206-1234567",
          pg.input_value("#f_rrn"))

    # ── 수정 저장 ──────────────────────────────────────────────
    pg.fill("#f_rrn", "8002022345678")
    pg.wait_for_timeout(200)
    check("수정: 13자리 다시 입력 → 자동 하이픈", pg.input_value("#f_rrn") == "800202-2345678",
          pg.input_value("#f_rrn"))
    pg.click("#fSave")
    pg.wait_for_timeout(1000)
    saved3 = by_name(customers(pg), "가상폼")
    check("수정 저장: rrn·birth 갱신",
          saved3 and saved3.get("rrn") == "800202-2345678" and saved3.get("birth") == "1980-02-02", saved3)

    # ── 상세 화면 ──────────────────────────────────────────────
    click_card(pg, "가상폼")
    pg.click("#fDetail")
    pg.wait_for_timeout(700)
    detail = pg.inner_text("#modalBody")
    check("상세 화면: 13자리 주민등록번호 전체 표시", "800202-2345678" in detail, detail[:400])
    check("상세 화면: 주민등록번호 줄에 13자리(잘림 없음)",
          "800202-234567" in detail and "800202-2345678" in detail and "800202-23456789" not in detail,
          detail[:400])
    pg.screenshot(path=f"{shots}/detail-rrn-13.png")
    pg.click("#modalClose")
    pg.wait_for_timeout(400)

    # ── 생일 계산이 안 되는 13자리도 저장·표시 ─────────────────
    pg.click("#btnAdd")
    pg.wait_for_timeout(500)
    pg.fill("#f_name", "가상특")
    pg.fill("#f_rrn", "6513991234567")
    pg.wait_for_timeout(200)
    check("폼 신규: 날짜가 이상한 13자리도 자동 하이픈", pg.input_value("#f_rrn") == "651399-1234567",
          pg.input_value("#f_rrn"))
    pg.click("#fSave")
    pg.wait_for_timeout(900)
    special = by_name(customers(pg), "가상특")
    check("특이 13자리 저장: rrn 13자리 보존 · birth 빈 값",
          special and special.get("rrn") == "651399-1234567" and special.get("birth") == "", special)

    pg.reload(wait_until="load")
    pg.wait_for_timeout(1200)
    special2 = by_name(customers(pg), "가상특")
    check("특이 13자리 새로 고침 뒤에도 보존",
          special2 and special2.get("rrn") == "651399-1234567", special2)
    click_card(pg, "가상특")
    check("특이 13자리 수정 재열람 #f_rrn", pg.input_value("#f_rrn") == "651399-1234567",
          pg.input_value("#f_rrn"))
    pg.click("#fDetail")
    pg.wait_for_timeout(700)
    detail2 = pg.inner_text("#modalBody")
    check("특이 13자리 상세 표시", "651399-1234567" in detail2, detail2[:400])

    new_errs = [e for e in errs if "favicon" not in e]
    check("폼 흐름: 콘솔·페이지 오류 0건", len(new_errs) == 0, new_errs[:3])
    ctx.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--shots", default=os.path.join("/workspace", "artifacts", "yw-ledger-rrn13"))
    args = ap.parse_args()
    os.makedirs(args.shots, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="yw-rrn13-")
    csv_path = write_csv(os.path.join(tmp, "보유계약_시험_rrn13.csv"))
    srv = serve(os.path.abspath(args.root))
    t0 = time.time()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox"])
            csv_flow(browser, args.shots, csv_path)
            form_flow(browser, args.shots)
            browser.close()
    finally:
        srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n" + "─" * 60)
    print(f"통과 {len(PASS)} · 실패 {len(FAIL)}  ({time.time() - t0:.1f}초)")
    if FAIL:
        print("실패 목록:")
        for n, d in FAIL:
            print(" -", n, "→", str(d)[:300])
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
