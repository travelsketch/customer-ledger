#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YW고객관리대장 v1.9.1 — 📄 보유계약 CSV 가져오기 검증

    python3 test/csv-import-test.py [--root <저장소 경로>] [--shots <사진 폴더>]

- UTF-8(BOM) · CP949(EUC-KR) 두 인코딩을 스스로 가려 한글이 깨지지 않게 읽는지
- 쉼표·따옴표가 든 칸("31,013")을 정확히 나누는지
- 열 이름 변형(보험사/원수사명, 보험료 합계/보험료, 계약자연락처/계약자휴대전화 …)을 알아보는지
- 미리보기: 계약 건수 · 기존 고객 매칭 수 · 신규 고객 수, 기본 선택(초기화 ON · 계약자 기준 · 자동 등록 ON)
- 실행: 기존 가입보험현황 초기화, 계약자 기준 매칭, 동명이인(주민번호·휴대전화) 가리기,
        미등록 고객 자동 생성, 고객센터 자동 입력, 빈 고객 정보 보완, ‘되돌리기’
- 피보험자 기준 · 자동 등록 끄기 · 초기화 끄기
- 모바일 390px 가로 넘침 없음 · PC 1280px · 콘솔 오류 0건

※ 시험용 CSV는 이 파일이 그때그때 만들어 쓰는 가짜 자료입니다. 실제 고객 자료는 들어 있지 않습니다.
"""
import os
import sys
import csv
import io
import json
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
PORT = 8892
BASE = f"http://127.0.0.1:{PORT}"
VERSION = "1.9.1"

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
# 시험용 자료 — 모두 지어낸 이름·번호입니다 (실제 고객 아님)
# ────────────────────────────────────────────────────────────
CP949_HEADER = ["번호", "보험사", "상품명", "증권번호", "계약일자", "납입기간", "계약자", "계약자주민번호",
                "계약자연락처", "피보험자", "피보험자주민번호", "피보험자연락처", "보험료 합계", "납입일",
                "출금계좌", "고객센터", "비고"]

CP949_ROWS = [
    ["1", "한화생명", "간편가입암보험_202309", "223110189320", "2023-11-22", "20년갱신", "김영수", "580214-1568013",
     "010-1234-5678", "김영수", "580214-1568013", "010-1234-5678", "31,013", "", "", "", ""],
    ["2", "농협손해", "원더풀355간편보험", "20250007906", "2025-01-10", "20년납", "새고객아", "900101-1234567",
     "010-9999-8888", "새고객아", "900101-1234567", "010-9999-8888", "116,996", "", "", "", ""],
    ["3", "삼성화재", "무배당 실손의료비보험", "2020-1111-2222", "2020.03.02", "20년납", "이정숙", "560907-2345678",
     "010-2345-6789", "이정숙", "560907-2345678", "010-2345-6789", "12,300", "", "", "1588-5114", "특약 2개"],
    ["4", "메리츠화재", "또받는 간편암 355", "2025-7788-0043", "2025/01/05", "20년납", "박명자", "710101-2345678",
     "010-3456-7890", "박명자", "710101-2345678", "010-3456-7890", "88,000", "", "", "", ""],
    ["5", "메리츠화재", "운전자보험", "2022-6620-5512", "2022-04-04", "10년납", "박명자", "800202-2345678",
     "010-3456-9999", "박명자", "800202-2345678", "010-3456-9999", "12,000", "", "", "", ""],
    ["6", "현대해상", "무배당 간편한 355 암보험", "2023-3311-9087", "2023-08-21", "20년납", "신규둘", "850505-1111111",
     "010-7777-6666", "자녀", "150505-3111111", "010-5555-4444", "5,000", "5일", "", "", ""],
    ["7", "교보생명", "이름없는줄보험", "2024-0000-0001", "2024-01-01", "20년납", "", "", "", "", "", "",
     "1,000", "", "", "", ""],
]

# UTF-8(BOM) + 열 이름이 다른 보험사 양식
UTF8_HEADER = ["원수사명", "상품명", "증권번호", "계약일자", "납입기간", "계약자", "계약자주민등록번호", "계약자휴대전화",
               "피보험자", "피보험자주민등록번호", "피보험자휴대전화", "보험료", "출금일", "출금계좌", "비고"]

UTF8_ROWS = [
    ["KB손해", "무배당 KB실손", "2021-9911-0304", "2021-01-15", "20년납", "김영수", "580214-1568013", "010-1234-5678",
     "김영수", "580214-1568013", "010-1234-5678", "42,700원", "17", "국민은행 012-34-5678901", "갱신형"],
    ["DB생명", "무배당 암보험", "2019-1111-0001", "2019-05-06", "20년납", "이정숙", "560907-2345678", "010-2345-6789",
     "배우자", "", "", "9,900", "25", "", ""],
]

# 피보험자 기준 시험용 (계약자와 피보험자가 다름)
INSURED_HEADER = ["보험사", "상품명", "증권번호", "계약일자", "납입기간", "계약자", "계약자연락처",
                  "피보험자", "피보험자연락처", "보험료"]
INSURED_ROWS = [
    ["흥국화재", "자녀보험", "2026-0001", "2026-01-02", "20년납", "보호자일", "010-1111-2222", "자녀가", "010-3333-4444", "7,000"],
    ["흥국화재", "자녀보험2", "2026-0002", "2026-01-03", "20년납", "보호자일", "010-1111-2222", "자녀나", "010-4444-5555", "8,000"],
]


def write_cp949(path):
    with open(path, "w", encoding="cp949", newline="") as f:
        w = csv.writer(f, lineterminator="\r\n")
        w.writerow(CP949_HEADER)
        w.writerows(CP949_ROWS)
    return path


def write_utf8_bom(path):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\r\n")
        w.writerow(UTF8_HEADER)
        w.writerows(UTF8_ROWS)
    return path


def write_insured(path, encoding="utf-8-sig"):
    with open(path, "w", encoding=encoding, newline="") as f:
        w = csv.writer(f, lineterminator="\r\n")
        w.writerow(INSURED_HEADER)
        w.writerows(INSURED_ROWS)
    return path


SEED = """() => {
  localStorage.setItem('customerLedger.v1', JSON.stringify({ version: 1, rev: 3, deleted: {}, fileIds: {},
    customers: [
      { id: 'c1', name: '김영수', birth: '1958-02-14', phone: '010-1234-5678', carrier: 'SKT',
        address: '부산 사하구 당리동', memo: '기존 메모', createdAt: '2026-01-01T00:00:00.000Z',
        files: [{ id: 'f1', name: '증권사본.pdf', type: 'application/pdf', size: 1200 }],
        insurances: [{ id: 'old1', company: '흥국생명', product: '옛 보험', monthlyFee: 50000, payDay: '5', status: '정상' }] },
      { id: 'c2', name: '이정숙', birth: '', phone: '', memo: '', insurances: [], files: [] },
      { id: 'c3', name: '박명자', rrn: '710101-2345678', phone: '010-3456-7890', memo: '언니', insurances: [], files: [] },
      { id: 'c4', name: '박명자', rrn: '800202-2345678', phone: '010-3456-9999', memo: '동생', insurances: [], files: [] }
    ] }));
}"""


def seed(pg, goto=True):
    pg.evaluate(SEED)
    if goto:
        pg.reload(wait_until="load")
    pg.wait_for_timeout(1200)


def customers(pg):
    return pg.evaluate("() => JSON.parse(JSON.stringify(window.__ledger.db.customers))")


def by_name(data, name, memo=None):
    out = [c for c in data if c.get("name") == name and (memo is None or c.get("memo") == memo)]
    return out[0] if out else None


def stat_boxes(pg):
    return pg.evaluate("""() => [...document.querySelectorAll('#ciStat .ci-s')].map(s => ({
        n: (s.querySelector('b') || {}).textContent, l: (s.querySelector('span') || {}).textContent }))""")


def open_preview(pg, path):
    pg.set_input_files("#csvImportFile", path)
    pg.wait_for_timeout(1000)


def mobile_flow(browser, shots, fixtures):
    ctx, pg, errs = new_page(browser)
    pg.goto(BASE + "/", wait_until="load")
    pg.wait_for_timeout(1500)
    check("앱 버전 v" + VERSION, pg.evaluate("() => window.__ledger.version") == VERSION,
          pg.evaluate("() => window.__ledger.version"))

    # ── 메뉴·설정에 단추가 있는지 ───────────────────────────────
    menu_btn = pg.query_selector('.menu-tools [data-menu="csvimport"]')
    check("상단 메뉴: 📄 CSV 가져오기 단추", bool(menu_btn) and "CSV" in menu_btn.inner_text(), menu_btn and menu_btn.inner_text())
    if menu_btn:
        box = menu_btn.bounding_box()
        check("상단 메뉴: 단추가 화면 안에 있음", bool(box) and box["width"] > 60 and box["x"] >= 0
              and box["x"] + box["width"] <= 391, box)
    check("파일 선택 칸(.csv)이 준비됨",
          pg.evaluate("""() => { const el = document.getElementById('csvImportFile');
              return !!el && /csv/.test(el.accept) && el.type === 'file'; }"""), "")
    pg.click("#btnSettings")
    pg.wait_for_timeout(700)
    check("설정: 보유계약 CSV 가져오기 항목", bool(pg.query_selector("#sCsvImport")),
          pg.inner_text("#modalBody")[:200])
    pg.screenshot(path=f"{shots}/mobile-settings-csv.png")
    pg.click("#modalClose")
    pg.wait_for_timeout(300)

    # ── CP949 파일 읽기 → 미리보기 ──────────────────────────────
    seed(pg, goto=True)
    open_preview(pg, fixtures["cp949"])
    check("미리보기: 창이 열림", pg.evaluate("() => !document.getElementById('modal').hidden")
          and "CSV" in pg.inner_text("#modalTitle"), pg.inner_text("#modalTitle"))
    meta = pg.inner_text(".ci-file .ci-meta")
    check("CP949 파일: 인코딩을 알아봄", "CP949" in meta or "EUC-KR" in meta, meta)
    check("CP949 파일: 7줄 읽음", "7줄" in meta, meta)
    boxes = stat_boxes(pg)
    check("미리보기: 계약 6건", boxes and boxes[0]["n"] == "6", boxes)
    check("미리보기: 기존 고객 4명", boxes and len(boxes) > 1 and boxes[1]["n"] == "4", boxes)
    check("미리보기: 신규 고객 2명", boxes and len(boxes) > 2 and boxes[2]["n"] == "2", boxes)
    lines = pg.inner_text("#ciStat")
    check("미리보기: 초기화 안내(기존 보험 1건)", "1건을 지우고" in lines and "6건" in lines, lines)
    check("미리보기: 이름 없는 줄 1건 건너뜀", "이름이 비어 있는" in lines and "1건" in lines, lines)
    check("옵션 기본값: 초기화 ON · 계약자 기준 · 자동 등록 ON",
          pg.is_checked("#ciReset") and pg.is_checked("#ciCreate")
          and pg.evaluate("() => document.querySelector('input[name=\"ciBasis\"]:checked').value") == "contractor", "")
    rows = pg.evaluate("""() => [...document.querySelectorAll('.ci-row')].map(r => r.innerText)""")
    check("미리보기: 앞 5건 보임", len(rows) == 5, len(rows))
    check("미리보기: 쉼표 든 보험료 '31,013'", "31,013" in rows[0], rows[0] if rows else "")
    check("미리보기: 고객센터 자동 번호(한화생명 1588-6363)", "1588-6363" in rows[0], rows[0] if rows else "")
    check("미리보기: 기존 고객/신규 고객 표시", "기존 고객" in rows[0] and "신규 고객" in rows[1], rows[:2])
    # 파일을 고르는 것만으로는 저장되지 않음
    check("미리보기 단계에서는 저장되지 않음", len(customers(pg)) == 4
          and (by_name(customers(pg), "김영수") or {}).get("insurances")[0]["id"] == "old1", customers(pg))
    pg.screenshot(path=f"{shots}/mobile-csv-preview.png")

    # ── 실행 ────────────────────────────────────────────────
    pg.click("#ciRun")
    pg.wait_for_timeout(1200)
    toast = pg.inner_text("#toastMsg")
    check("실행: 결과 요약 알림", "6건 등록 완료" in toast and "기존 고객 4명" in toast and "신규 고객 2명" in toast, toast)
    check("실행: 알림에 ‘되돌리기’", pg.is_visible("#toastAction") and pg.inner_text("#toastAction") == "되돌리기",
          pg.inner_text("#toastAction"))
    data = customers(pg)
    check("실행: 고객 4명 → 6명", len(data) == 6, [c["name"] for c in data])
    kim = by_name(data, "김영수")
    check("초기화: 옛 보험 사라짐", [i["id"] for i in (kim or {}).get("insurances", [])] != ["old1"]
          and len((kim or {}).get("insurances") or []) == 1, (kim or {}).get("insurances"))
    check("초기화: 고객 기본정보·메모·첨부는 그대로",
          kim and kim.get("memo") == "기존 메모" and kim.get("carrier") == "SKT"
          and len(kim.get("files") or []) == 1 and kim.get("address") == "부산 사하구 당리동", kim)
    ins = (kim or {}).get("insurances") or [{}]
    i0 = ins[0] if ins else {}
    check("저장: 보험사·상품명·증권번호",
          i0.get("company") == "한화생명" and i0.get("product") == "간편가입암보험_202309"
          and i0.get("policyNo") == "223110189320", i0)
    check("저장: 계약일자·납입기간·보험료(31,013)",
          i0.get("startDate") == "2023-11-22" and i0.get("payTerm") == "20년갱신" and i0.get("monthlyFee") == 31013, i0)
    check("저장: 계약자·피보험자(이름·주민번호·휴대전화)",
          i0.get("contractor") == "김영수" and i0.get("contractorRrn") == "580214-1568013"
          and i0.get("contractorPhone") == "010-1234-5678" and i0.get("insured") == "김영수", i0)
    check("저장: 고객센터 자동 입력(한화생명 1588-6363)", i0.get("callCenter") == "1588-6363", i0)
    check("저장: 유지상태 기본 '정상'", i0.get("status") == "정상", i0)

    lee = by_name(data, "이정숙")
    check("빈 고객 정보 보완: 휴대전화·주민번호·생년월일",
          lee and lee.get("phone") == "010-2345-6789" and lee.get("rrn") == "560907-2345678"
          and lee.get("birth") == "1956-09-07", lee)
    leeins = (lee or {}).get("insurances") or [{}]
    check("계약일자 '2020.03.02' → 2020-03-02", (leeins[0] or {}).get("startDate") == "2020-03-02", leeins[0])
    check("CSV에 적힌 고객센터는 그대로", (leeins[0] or {}).get("callCenter") == "1588-5114", leeins[0])

    a = by_name(data, "박명자", memo="언니")
    b = by_name(data, "박명자", memo="동생")
    check("동명이인: 주민번호로 가림(언니 88,000)",
          a and len(a.get("insurances") or []) == 1 and a["insurances"][0]["monthlyFee"] == 88000, a)
    check("동명이인: 휴대전화로 가림(동생 12,000)",
          b and len(b.get("insurances") or []) == 1 and b["insurances"][0]["monthlyFee"] == 12000, b)

    new1 = by_name(data, "새고객아")
    check("신규 고객 자동 등록: 이름·주민번호·생년월일·휴대전화",
          new1 and new1.get("rrn") == "900101-1234567" and new1.get("birth") == "1990-01-01"
          and new1.get("phone") == "010-9999-8888", new1)
    n1 = (new1 or {}).get("insurances") or [{}]
    check("신규 고객 보험 1건(116,996 · 농협손해 고객센터 1644-9000)",
          len(n1) == 1 and n1[0].get("monthlyFee") == 116996 and n1[0].get("callCenter") == "1644-9000", n1)

    new2 = by_name(data, "신규둘")
    n2 = (new2 or {}).get("insurances") or [{}]
    check("피보험자가 다른 계약도 그대로 저장",
          n2 and n2[0].get("contractor") == "신규둘" and n2[0].get("insured") == "자녀"
          and n2[0].get("insuredRrn") == "150505-3111111", n2)
    check("출금일 '5일' → '5'", (n2[0] or {}).get("payDay") == "5", n2[0])
    check("이름 없는 줄은 등록 안 함", by_name(data, "") is None and len(data) == 6, "")

    total = sum(len(c.get("insurances") or []) for c in data)
    check("가입보험현황 합계 6건", total == 6, total)

    # 목록 카드 · 검색에도 반영
    card = pg.evaluate("""() => {
        const el = [...document.querySelectorAll('.card')].find(c => c.textContent.includes('김영수'));
        return el ? el.innerText : '';
    }""")
    check("목록 카드에 새 보험 표시", "1건" in card and "31,013" in card, card)

    # ── 되돌리기 ────────────────────────────────────────────────
    pg.click("#toastAction")
    pg.wait_for_timeout(900)
    back = customers(pg)
    kim2 = by_name(back, "김영수")
    check("되돌리기: 고객 4명으로", len(back) == 4, [c["name"] for c in back])
    check("되돌리기: 옛 보험 되살아남",
          kim2 and len(kim2.get("insurances") or []) == 1 and kim2["insurances"][0]["id"] == "old1", kim2)

    # ── UTF-8(BOM) + 다른 열 이름 ──────────────────────────────
    open_preview(pg, fixtures["utf8"])
    meta = pg.inner_text(".ci-file .ci-meta")
    check("UTF-8(BOM) 파일: 인코딩을 알아봄", "UTF-8" in meta, meta)
    boxes = stat_boxes(pg)
    check("UTF-8 파일: 계약 2건 · 기존 고객 2명 · 신규 0명",
          boxes and boxes[0]["n"] == "2" and boxes[1]["n"] == "2" and boxes[2]["n"] == "0", boxes)
    check("UTF-8 파일: 모르는 열 없음(15열 모두 인식)", "15개 가운데 15개" in meta, meta)
    pg.click("#ciRun")
    pg.wait_for_timeout(1100)
    data = customers(pg)
    kim = by_name(data, "김영수")
    ki = (kim or {}).get("insurances") or [{}]
    check("UTF-8 파일: 원수사명→보험사 · 보험료 '42,700원'→42700",
          ki[0].get("company") == "KB손해" and ki[0].get("monthlyFee") == 42700
          and ki[0].get("callCenter") == "1544-0114", ki[0])
    check("UTF-8 파일: 출금일 '17' · 출금계좌 · 비고",
          ki[0].get("payDay") == "17" and ki[0].get("withdrawAccount") == "국민은행 012-34-5678901"
          and ki[0].get("memo") == "갱신형", ki[0])
    lee = by_name(data, "이정숙")
    check("UTF-8 파일: 피보험자 '배우자' 그대로",
          (lee or {}).get("insurances") and lee["insurances"][0]["insured"] == "배우자", lee)

    # ── 자동 등록 끄기 ──────────────────────────────────────────
    seed(pg, goto=True)
    open_preview(pg, fixtures["cp949"])
    pg.uncheck("#ciCreate")
    pg.wait_for_timeout(400)
    boxes = stat_boxes(pg)
    check("자동 등록 끄기: 신규 고객 0명으로 표시", boxes and boxes[2]["n"] == "0", boxes)
    check("자동 등록 끄기: 건너뛴 계약 안내", "등록하지 않습니다" in pg.inner_text("#ciStat"), pg.inner_text("#ciStat"))
    check("자동 등록 끄기: 실행 단추는 계약 6건", "6건" in pg.inner_text("#ciRun"), pg.inner_text("#ciRun"))
    pg.click("#ciRun")
    pg.wait_for_timeout(1000)
    data = customers(pg)
    check("자동 등록 끄기: 고객 수 그대로 4명", len(data) == 4, [c["name"] for c in data])
    check("자동 등록 끄기: 기존 고객 보험은 들어감",
          len((by_name(data, "김영수") or {}).get("insurances") or []) == 1, by_name(data, "김영수"))
    total = sum(len(c.get("insurances") or []) for c in data)
    check("자동 등록 끄기: 신규 2명 몫(2건)은 빠지고 4건", total == 4, total)

    # ── 초기화 끄기 ─────────────────────────────────────────────
    seed(pg, goto=True)
    open_preview(pg, fixtures["utf8"])
    pg.uncheck("#ciReset")
    pg.wait_for_timeout(400)
    check("초기화 끄기: 더한다는 안내", "더합니다" in pg.inner_text("#ciStat"), pg.inner_text("#ciStat"))
    pg.click("#ciRun")
    pg.wait_for_timeout(1000)
    kim = by_name(customers(pg), "김영수")
    ids = [i["id"] for i in (kim or {}).get("insurances") or []]
    check("초기화 끄기: 옛 보험 + 새 보험 = 2건", "old1" in ids and len(ids) == 2, ids)

    # ── 매칭 기준: 피보험자 ─────────────────────────────────────
    pg.evaluate("""() => {
        localStorage.setItem('customerLedger.v1', JSON.stringify({ version: 1, rev: 9, deleted: {}, fileIds: {},
          customers: [
            { id: 'p1', name: '자녀가', birth: '2015-05-05', phone: '010-3333-4444', memo: '자녀가', insurances: [], files: [] },
            { id: 'p2', name: '보호자일', birth: '1980-01-01', phone: '010-1111-2222', memo: '보호자', insurances: [], files: [] }
          ] }));
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(1200)
    open_preview(pg, fixtures["insured"])
    boxes = stat_boxes(pg)
    check("계약자 기준: '보호자일'에 계약 2건 · 기존 1명",
          boxes and boxes[0]["n"] == "2" and boxes[1]["n"] == "1" and boxes[2]["n"] == "0", boxes)
    pg.check('input[name="ciBasis"][value="insured"]')
    pg.wait_for_timeout(400)
    boxes = stat_boxes(pg)
    check("피보험자 기준: 기존 고객 1명 · 신규 1명", boxes and boxes[1]["n"] == "1" and boxes[2]["n"] == "1", boxes)
    rows = pg.evaluate("""() => [...document.querySelectorAll('.ci-row')].map(r => r.innerText)""")
    check("피보험자 기준: 미리보기가 피보험자를 가리킴", any("피보험자 자녀가" in r for r in rows), rows[:2])
    pg.click("#ciRun")
    pg.wait_for_timeout(1100)
    data = customers(pg)
    mom = by_name(data, "보호자일")
    kids = [c for c in data if c.get("name") in ("자녀가", "자녀나")]
    check("피보험자 기준 실행: 보호자일은 보험 0건", mom and len(mom.get("insurances") or []) == 0, mom)
    check("피보험자 기준 실행: 자녀가 고객에 계약", any(c.get("name") == "자녀가" and len(c.get("insurances") or []) == 1 for c in kids), kids)
    check("피보험자 기준 실행: 자녀나 신규 고객으로", any(c.get("name") == "자녀나" for c in data), [c["name"] for c in data])

    # ── 잘못된 파일 ─────────────────────────────────────────────
    bad = os.path.join(os.path.dirname(fixtures["cp949"]), "bad.csv")
    with open(bad, "w", encoding="utf-8-sig", newline="") as f:
        f.write("이름,금액\n홍길동,1000\n")
    seed(pg, goto=True)
    open_preview(pg, bad)
    check("보험사 열이 없으면: 안내 창", pg.is_visible("#ciFailOk")
          and "보험사" in pg.inner_text("#modalBody"), pg.inner_text("#modalBody")[:200])
    check("보험사 열이 없으면: 저장 안 함", len(customers(pg)) == 4, len(customers(pg)))
    pg.click("#ciFailOk")
    pg.wait_for_timeout(300)

    # ── 모바일 390px 가로 넘침 ─────────────────────────────────
    open_preview(pg, fixtures["cp949"])
    over = pg.evaluate("""() => {
        const out = { doc: document.documentElement.scrollWidth, win: window.innerWidth, rows: [] };
        document.querySelectorAll('.ci-row, .ci-opts, .ci-basis, .ci-radios').forEach(el => {
            if (el.scrollWidth > el.clientWidth + 1) out.rows.push([el.className, el.scrollWidth, el.clientWidth]);
        });
        const m = document.querySelector('#modal .modal-sheet');
        out.sheet = m ? [m.getBoundingClientRect().width, m.getBoundingClientRect().left] : null;
        return out;
    }""")
    check("모바일 390px: 가로 넘침 없음", over["doc"] <= over["win"] + 1 and not over["rows"], over)
    check("모바일 390px: 미리보기 창이 화면 안에", over["sheet"] and over["sheet"][0] <= 391 and over["sheet"][1] >= 0, over["sheet"])
    btns = pg.evaluate("""() => ['ciCancel','ciRun'].map(id => {
        const b = document.getElementById(id); const r = b.getBoundingClientRect();
        return [id, Math.round(r.width), Math.round(r.height), Math.round(r.right)];
    })""")
    check("모바일 390px: 아래 단추가 잘리지 않음", all(w > 60 and h >= 40 and right <= 391 for _, w, h, right in btns), btns)
    pg.screenshot(path=f"{shots}/mobile-csv-390.png")
    pg.evaluate("""() => { const el = document.querySelector('.ci-opts'); if (el) el.scrollIntoView({block:'center'}); }""")
    pg.wait_for_timeout(300)
    pg.screenshot(path=f"{shots}/mobile-csv-options.png")

    # ── 드라이브 동기화 자료에 들어가는지 ─────────────────────────
    pg.click("#ciRun")
    pg.wait_for_timeout(1200)
    built = pg.evaluate("""async () => {
        const p = await window.__ledger.driveBuild();
        const c = (p.items || []).find(x => x.name === '김영수');
        return c && c.insurances ? c.insurances.length : null;
    }""")
    check("드라이브 동기화 자료에 가져온 보험 포함", built == 1, built)

    # ── 서비스 워커 새 캐시 ────────────────────────────────────
    pg.wait_for_timeout(500)
    pg.reload(wait_until="load")
    pg.wait_for_timeout(1400)
    caches = pg.evaluate("async () => await caches.keys()")
    check("서비스 워커: v" + VERSION + " 새 캐시", any(VERSION in c for c in caches), caches)

    new_errs = [e for e in errs if "favicon" not in e]
    check("모바일: 콘솔·페이지 오류 0건", len(new_errs) == 0, new_errs[:3])
    ctx.close()


def desktop_flow(browser, shots, fixtures):
    ctx, pg, errs = new_page(browser, 1280, 900)
    pg.goto(BASE + "/", wait_until="load")
    pg.wait_for_timeout(1500)
    heights = pg.evaluate("""() => [...document.querySelectorAll('.menu-tools > button')].map(b => ({
        t: b.textContent.trim(), h: Math.round(b.getBoundingClientRect().height),
        w: Math.round(b.getBoundingClientRect().width), sw: b.scrollWidth, cw: b.clientWidth }))""")
    check("PC: 메뉴 단추 8개", len(heights) == 8, [h["t"] for h in heights])
    check("PC: 단추 글자가 잘리지 않음", all(h["h"] <= 60 for h in heights) and all(h["sw"] <= h["cw"] + 1 for h in heights),
          heights)
    pg.screenshot(path=f"{shots}/pc-menu-csv.png")

    seed(pg, goto=True)
    open_preview(pg, fixtures["cp949"])
    over = pg.evaluate("""() => ({ doc: document.documentElement.scrollWidth, win: window.innerWidth })""")
    check("PC: 가로 넘침 없음", over["doc"] <= over["win"] + 1, over)
    pg.screenshot(path=f"{shots}/pc-csv-preview.png")
    pg.click("#ciRun")
    pg.wait_for_timeout(1100)
    data = customers(pg)
    check("PC: 실행도 같게 동작(6건)", sum(len(c.get("insurances") or []) for c in data) == 6,
          sum(len(c.get("insurances") or []) for c in data))
    new_errs = [e for e in errs if "favicon" not in e]
    check("PC: 콘솔·페이지 오류 0건", len(new_errs) == 0, new_errs[:3])
    ctx.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--shots", default=os.path.join("/workspace", "artifacts", "yw-ledger-csv"))
    args = ap.parse_args()
    os.makedirs(args.shots, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="yw-csv-")
    fixtures = {
        "cp949": write_cp949(os.path.join(tmp, "보유계약_시험_cp949.csv")),
        "utf8": write_utf8_bom(os.path.join(tmp, "보유계약_시험_utf8.csv")),
        "insured": write_insured(os.path.join(tmp, "보유계약_시험_피보험자.csv")),
    }
    srv = serve(os.path.abspath(args.root))
    t0 = time.time()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox"])
            mobile_flow(browser, args.shots, fixtures)
            desktop_flow(browser, args.shots, fixtures)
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
