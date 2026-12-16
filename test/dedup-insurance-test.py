#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YW고객관리대장 v1.9.3 — 🧹 중복 보험 정리 검증

    python3 test/dedup-insurance-test.py [--root <저장소 경로>] [--shots <사진 폴더>]

- 같은 고객의 가입보험현황에서 ‘보험사 + 증권번호’가 모두 있고 같은 중복 탐지
  (증권번호 공백·하이픈 차이, 영문 대소문자, 보험사 띄어쓰기·옛 이름 별칭 정규화)
- 다른 고객·보험사가 빈 건·증권번호가 빈 건은 오탐하지 않음
  (증권번호가 빈 건은 보험사·상품명·계약일자·보험료·피보험자가 모두 같을 때만 보조 판정)
- 중복 묶음에서 입력 항목이 가장 충실한 1건 보존(동점이면 첫 번째 건)
- 모달: 중복 건수 · 정리 후 남는 건수 · 제외될 중복 월 보험료 합계 · 중복 항목 목록
- [중복 N건 정리] 실행: 해당 중복 건만 제거 · 저장 · DriveSync.markChange ·
  결과 토스트 + 8초 ‘되돌리기’(복구) · 8초 뒤 자동 닫힘
- 현재 열려 있는 고객 상세 화면 즉시 다시 그리기
- 중복 0건이면 “중복으로 입력된 보험이 없습니다.” 안내
- 모바일 390px 가로 넘침 없음 · PC 1280px · 콘솔 오류 0건

※ 시험 자료는 이 파일에 적어 둔 가짜 이름·번호입니다. 실제 고객 자료는 들어 있지 않습니다.
"""
import os
import sys
import json
import time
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
PORT = 8893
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
# 시험용 가짜 자료 (실제 고객 아님)
#   a1·a2  : 같은 고객, 보험사 띄어쓰기 + 증권번호 하이픈/공백/대소문자 차이 → a2(충실) 보존, a1 제거
#   a3·a4  : 옛 이름 별칭(농협생명 ↔ NH농협생명) + 증권번호 대소문자 차이 → a4 보존, a3 제거
#   a5     : 정상 1건
#   a6·a7  : 증권번호 없음 · 보조 판정(5개 항목 모두 같음) → a7 보존, a6 제거
#   a8     : 증권번호 없음 · 상품이 달라 보조 판정 아님
#   a9     : 보험사가 비어 있어 중복 아님
#   b1     : 다른 고객의 같은 증권번호 → 고객이 달라 중복 아님
#   b2·b3  : 충실도 동점 → 첫 번째(b2, 연금보험A) 보존, b3 제거
#   b4     : 증권번호 없는 단일 건
#   총 13건 · 중복 묶음 4개 · 제거 4건 · 남는 9건 · 제외될 월 보험료 87,000원
# ────────────────────────────────────────────────────────────
SEED = {
    "version": 1, "rev": 5, "deleted": {}, "fileIds": {},
    "customers": [
        {
            "id": "c1", "name": "홍길동", "birth": "1980-01-01", "phone": "010-0000-0001",
            "memo": "가상 고객 1", "createdAt": "2026-01-01T00:00:00.000Z",
            "insurances": [
                {"id": "a1", "company": "삼성생명", "product": "종신보험", "policyNo": "POL-1001",
                 "startDate": "2020-01-01", "monthlyFee": 30000, "insured": "홍길동", "status": "정상"},
                {"id": "a2", "company": "삼성 생명", "product": "종신보험", "policyNo": "pol 1001",
                 "startDate": "2020-01-01", "payTerm": "20년납", "monthlyFee": 30000,
                 "contractor": "홍길동", "insured": "홍길동", "insuredRrn": "800101-1234567",
                 "insuredPhone": "010-1111-2222", "withdrawAccount": "국민은행 111-22-333",
                 "payDay": "15", "callCenter": "1588-3114", "memo": "대표 계약", "status": "정상"},
                {"id": "a3", "company": "농협생명", "product": "암보험", "policyNo": "NH-2002",
                 "startDate": "2021-05-05", "monthlyFee": 20000, "insured": "홍길동", "status": "정상"},
                {"id": "a4", "company": "NH농협생명", "product": "암보험", "policyNo": "nh2002",
                 "startDate": "2021-05-05", "monthlyFee": 20000, "insured": "홍길동",
                 "withdrawAccount": "농협 222-33", "payDay": "20", "memo": "별칭 중복", "status": "정상"},
                {"id": "a5", "company": "KB손해보험", "product": "실손의료비", "policyNo": "KB-3003",
                 "startDate": "2022-02-02", "monthlyFee": 15000, "insured": "홍길동", "status": "정상"},
                {"id": "a6", "company": "현대해상", "product": "운전자보험", "policyNo": "",
                 "startDate": "2023-03-03", "monthlyFee": 12000, "insured": "홍길동", "status": "정상"},
                {"id": "a7", "company": "현대해상", "product": "운전자보험", "policyNo": "",
                 "startDate": "2023-03-03", "payTerm": "10년납", "monthlyFee": 12000, "insured": "홍길동",
                 "withdrawAccount": "현대카드", "payDay": "3", "memo": "보조 판정 대표", "status": "정상"},
                {"id": "a8", "company": "현대해상", "product": "가족보험", "policyNo": "",
                 "startDate": "2023-04-04", "monthlyFee": 19000, "insured": "홍길동", "status": "정상"},
                {"id": "a9", "company": "", "product": "보험사 없는 보험", "policyNo": "POL-1001",
                 "startDate": "2020-01-01", "monthlyFee": 1000, "insured": "홍길동", "status": "정상"},
            ],
        },
        {
            "id": "c2", "name": "김가상", "birth": "1975-07-07", "phone": "010-0000-0002",
            "memo": "가상 고객 2", "createdAt": "2026-01-02T00:00:00.000Z",
            "insurances": [
                {"id": "b1", "company": "삼성생명", "product": "종신보험", "policyNo": "POL-1001",
                 "startDate": "2020-01-01", "monthlyFee": 30000, "insured": "김가상", "status": "정상"},
                {"id": "b2", "company": "한화생명", "product": "연금보험A", "policyNo": "HW-4004",
                 "startDate": "2019-09-09", "monthlyFee": 25000, "insured": "김가상", "status": "정상"},
                {"id": "b3", "company": "한화생명", "product": "연금보험B", "policyNo": "hw4004",
                 "startDate": "2019-09-09", "monthlyFee": 25000, "insured": "김가상", "status": "정상"},
                {"id": "b4", "company": "DB생명", "product": "암보험", "policyNo": "",
                 "startDate": "2020-01-01", "monthlyFee": 9000, "insured": "김가상", "status": "정상"},
            ],
        },
    ],
}

SEED_JS = "() => { localStorage.setItem('customerLedger.v1', " + json.dumps(json.dumps(SEED)) + "); }"


def seed(pg):
    pg.evaluate(SEED_JS)
    pg.reload(wait_until="load")
    pg.wait_for_timeout(1300)


def customers(pg):
    return pg.evaluate("() => JSON.parse(JSON.stringify(window.__ledger.db.customers))")


def by_id(data, cid):
    return [c for c in data if c["id"] == cid][0]


def ins_ids(data, cid):
    return [i["id"] for i in by_id(data, cid)["insurances"]]


def stored(pg):
    raw = pg.evaluate("() => localStorage.getItem('customerLedger.v1')")
    return json.loads(raw) if raw else {"customers": []}


def modal_rows(pg):
    return pg.evaluate("""() => [...document.querySelectorAll('#ddList .dd-row')].map(r => r.innerText)""")


def wait_toast(pg, want_text=None, timeout=2500):
    end = time.time() + timeout / 1000.0
    while time.time() < end:
        info = pg.evaluate("""() => { const t = document.getElementById('toast');
            return { hidden: t.hidden, msg: document.getElementById('toastMsg').textContent,
                     action: document.getElementById('toastAction').hidden ? '' : document.getElementById('toastAction').textContent }; }""")
        if not info["hidden"] and (want_text is None or want_text in info["msg"]):
            return info
        pg.wait_for_timeout(100)
    return pg.evaluate("""() => { const t = document.getElementById('toast');
        return { hidden: t.hidden, msg: document.getElementById('toastMsg').textContent,
                 action: document.getElementById('toastAction').hidden ? '' : document.getElementById('toastAction').textContent }; }""")


def toast_state(pg):
    return pg.evaluate("""() => { const t = document.getElementById('toast');
        return { hidden: t.hidden, msg: document.getElementById('toastMsg').textContent,
                 action: document.getElementById('toastAction').hidden ? '' : document.getElementById('toastAction').textContent }; }""")


def modal_title(pg):
    return pg.evaluate("() => document.getElementById('modalTitle').textContent")


def modal_hidden(pg):
    return pg.evaluate("() => document.getElementById('modal').hidden")


def seed_and_serve_ok(pg, errs, label):
    check(label + ": 앱 버전 v" + VERSION, pg.evaluate("() => window.__ledger.version") == VERSION,
          pg.evaluate("() => window.__ledger.version"))


def mobile_flow(browser, shots):
    ctx, pg, errs = new_page(browser)
    pg.goto(BASE + "/", wait_until="load")
    pg.wait_for_timeout(1500)
    seed(pg)
    seed_and_serve_ok(pg, errs, "모바일")

    # ── 정규화 도우미 ───────────────────────────────────────────
    keys = pg.evaluate("""() => ({
        compSpace: [window.__ledger.dedup.companyKey('삼성 생명'), window.__ledger.dedup.companyKey('삼성생명')],
        compAlias: [window.__ledger.dedup.companyKey('농협생명'), window.__ledger.dedup.companyKey('NH농협생명')],
        compOld: [window.__ledger.dedup.companyKey('오렌지라이프'), window.__ledger.dedup.companyKey('신한라이프')],
        polDash: [window.__ledger.dedup.policyKey('POL-1001'), window.__ledger.dedup.policyKey('pol 1001')],
        polLower: [window.__ledger.dedup.policyKey('hw4004'), window.__ledger.dedup.policyKey('HW-4004')],
        polEmpty: [window.__ledger.dedup.policyKey(''), window.__ledger.dedup.policyKey(' - ')]
    })""")
    check("정규화: 보험사 띄어쓰기 무시", keys["compSpace"][0] == keys["compSpace"][1] and keys["compSpace"][0],
          keys["compSpace"])
    check("정규화: 보험사 옛 이름 별칭", keys["compAlias"][0] == keys["compAlias"][1]
          and keys["compOld"][0] == keys["compOld"][1] and keys["compOld"][0], keys["compAlias"])
    check("정규화: 증권번호 하이픈·공백·대소문자 무시",
          keys["polDash"][0] == keys["polDash"][1] and keys["polLower"][0] == keys["polLower"][1]
          and keys["polDash"][0] == "POL1001", keys)
    check("정규화: 빈 증권번호는 빈 키", keys["polEmpty"][0] == "" and keys["polEmpty"][1] == "", keys["polEmpty"])

    # ── 스캔 결과 ───────────────────────────────────────────────
    plan = pg.evaluate("() => { const p = window.__ledger.dedup.scan(); return JSON.parse(JSON.stringify(p)); }")
    check("스캔: 총 13건 중 중복 4건 정리 → 9건 남음", plan["totalCount"] == 13 and plan["removeCount"] == 4
          and plan["remainCount"] == 9, plan)
    check("스캔: 제외될 중복 월 보험료 합계 87,000원", plan["removeFee"] == 87000, plan["removeFee"])
    gs = plan["groups"]
    check("스캔: 중복 묶음 4개 (정책 3 + 보조 1)", len(gs) == 4
          and [g["kind"] for g in gs] == ["policy", "policy", "fallback", "policy"], gs)
    keep_by_key = {g["customerName"] + "|" + g["product"]: (g["kind"], g["policyNo"], g["groupCount"], g["removeCount"], g["monthlyFee"], g["removedFee"]) for g in gs}
    exp = {
        "홍길동|종신보험": ("policy", "pol 1001", 2, 1, 30000, 30000),
        "홍길동|암보험": ("policy", "nh2002", 2, 1, 20000, 20000),
        "홍길동|운전자보험": ("fallback", "", 2, 1, 12000, 12000),
        "김가상|연금보험A": ("policy", "HW-4004", 2, 1, 25000, 25000),
    }
    check("스캔: 충실한 1건 보존 · 동점은 첫 번째(연금보험A) 보존", keep_by_key == exp, keep_by_key)
    check("스캔: 같은 증권번호라도 다른 고객·보험사 빈 건·다른 상품은 제외",
          all("삼성생명|종신보험" not in k for k in keep_by_key)
          and len([g for g in gs if g["customerName"] == "김가상"]) == 1, keep_by_key)

    # ── 진입점 ──────────────────────────────────────────────────
    entry = pg.evaluate("""() => {
        const sum = document.getElementById('sumDedup');
        const menu = document.querySelectorAll('.menu-tools > button');
        return { sum: sum ? sum.innerText : '', menuCount: menu.length,
                 menuCols: getComputedStyle(document.querySelector('.menu-tools')).gridTemplateColumns.split(' ').length };
    }""")
    check("진입점: 현황 요약의 ‘중복 보험 정리’ 버튼", "중복 보험 정리" in entry["sum"], entry)
    check("상단 메뉴 4×2 유지(8개)", entry["menuCount"] == 8, entry)

    pg.click("#btnSettings")
    pg.wait_for_timeout(500)
    s_dedup = pg.query_selector("#sDedup")
    check("진입점: 설정 → 자료 관리 ‘중복 보험 정리’",
          bool(s_dedup) and "중복 보험 정리" in s_dedup.inner_text() and "🧹" in s_dedup.inner_text(),
          s_dedup and s_dedup.inner_text())

    # ── 설정에서 모달 열기 ───────────────────────────────────────
    pg.click("#sDedup")
    pg.wait_for_timeout(500)
    check("모달: 제목 ‘🧹 중복 보험 정리’", modal_title(pg) == "🧹 중복 보험 정리", modal_title(pg))
    stats = pg.evaluate("""() => ({
        dup: document.getElementById('ddDupCount').textContent,
        remain: document.getElementById('ddRemainCount').textContent,
        fee: document.getElementById('ddRemovedFee').textContent,
        labels: [...document.querySelectorAll('.dd-stat .ci-s span')].map(s => s.textContent)
    })""")
    check("모달: 중복 건수 4건 · 정리 후 9건 · 제외될 월 보험료 87,000원",
          stats["dup"] == "4건" and stats["remain"] == "9건" and stats["fee"] == "87,000원", stats)
    rows = modal_rows(pg)
    check("모달: 중복 항목 4줄", len(rows) == 4, rows)
    joined = "\n".join(rows)
    check("모달 목록: 고객명·보험사·상품명·증권번호·보험료·중복 N건",
          "홍길동" in rows[0] and "삼성 생명" in rows[0] and "종신보험" in rows[0]
          and "증권번호 pol 1001" in rows[0] and "보험료 월 30,000원" in rows[0] and "중복 2건" in rows[0], rows[0])
    check("모달 목록: 보조 판정 묶음은 명확히 표시",
          "증권번호 없음 · 보조 판정" in joined and "운전자보험" in joined and "12,000원" in joined, joined)
    check("모달 목록: 동점 묶음은 첫 번째(연금보험A)를 남김으로 표기",
          "연금보험A" in rows[3] and "연금보험B" not in joined, rows[3])

    over = pg.evaluate("""() => {
        const b = document.getElementById('modalBody');
        const rows = [...document.querySelectorAll('#ddList .dd-row')];
        const stats = [...document.querySelectorAll('.dd-stat .ci-s')];
        return { doc: document.documentElement.scrollWidth - window.innerWidth,
                 body: b.scrollWidth - b.clientWidth,
                 rows: rows.map(r => r.scrollWidth - r.clientWidth),
                 stats: stats.map(s => s.scrollWidth - s.clientWidth) };
    }""")
    check("모바일 390px: 모달 가로 넘침 없음",
          over["doc"] <= 1 and over["body"] <= 1 and all(v <= 1 for v in over["rows"]) and all(v <= 1 for v in over["stats"]),
          over)
    pg.screenshot(path=f"{shots}/mobile-dedup-modal.png")

    # ── 닫기: 아무것도 지우지 않음 ──────────────────────────────
    pg.click("#ddCancel")
    pg.wait_for_timeout(300)
    check("모달 닫기: 자료 그대로(13건)", pg.evaluate("() => window.__ledger.dedup.scan().removeCount") == 4
          and len(customers(pg)[0]["insurances"]) == 9, customers(pg)[0]["insurances"])

    # ── 실행 + 되돌리기 ─────────────────────────────────────────
    pg.click("#sumDedup")
    pg.wait_for_timeout(400)
    check("현황 요약 버튼으로도 모달 열림", modal_title(pg) == "🧹 중복 보험 정리", modal_title(pg))
    pg.evaluate("""() => {
        const d = window.__ledger.drive; const orig = d.markChange;
        window.__mcCount = 0;
        d.markChange = function(){ window.__mcCount++; return orig.apply(this, arguments); };
    }""")
    pg.click("#ddRun")
    pg.wait_for_timeout(450)
    t = wait_toast(pg, "정리 완료")
    check("실행: 결과 토스트 ‘중복 보험 4건 정리 완료’ + 되돌리기", "중복 보험 4건 정리 완료" in t["msg"] and t["action"] == "되돌리기", t)
    data = customers(pg)
    check("실행: 홍길동 6건 · 김가상 3건만 남음",
          ins_ids(data, "c1") == ["a2", "a4", "a5", "a7", "a8", "a9"]
          and ins_ids(data, "c2") == ["b1", "b2", "b4"], (ins_ids(data, "c1"), ins_ids(data, "c2")))
    check("실행: 충실한 1건의 내용 보존(대표 계약·보조 판정 대표)",
          "대표 계약" in [i["memo"] for i in by_id(data, "c1")["insurances"]]
          and "보조 판정 대표" in [i["memo"] for i in by_id(data, "c1")["insurances"]], by_id(data, "c1")["insurances"])
    st = stored(pg)
    check("실행: localStorage에 저장됨",
          len(by_id(st["customers"], "c1")["insurances"]) == 6 and len(by_id(st["customers"], "c2")["insurances"]) == 3,
          [(c["id"], len(c["insurances"])) for c in st["customers"]])
    mc = pg.evaluate("() => window.__mcCount")
    check("실행: DriveSync.markChange 호출", mc >= 1, mc)
    check("실행: 목록·요약 즉시 갱신(가입 보험 9건)", pg.inner_text("#sumPolicies").strip() == "9",
          pg.inner_text("#sumPolicies"))
    # 8초 유지 확인(기본 3.2초 토스트와 다름): 4초 지나도 보여야 함
    pg.wait_for_timeout(4000)
    t4 = toast_state(pg)
    check("되돌리기: 실행 4초 뒤에도 토스트 유지(8초)", not t4["hidden"] and t4["action"] == "되돌리기", t4)
    pg.click("#toastAction")
    pg.wait_for_timeout(400)
    restored = customers(pg)
    check("되돌리기: 누르면 원래대로 복구(홍길동 9건 · 김가상 4건)",
          ins_ids(restored, "c1") == ["a1", "a2", "a3", "a4", "a5", "a6", "a7", "a8", "a9"]
          and ins_ids(restored, "c2") == ["b1", "b2", "b3", "b4"], (ins_ids(restored, "c1"), ins_ids(restored, "c2")))
    check("되돌리기: 저장소도 복구", len(by_id(stored(pg)["customers"], "c1")["insurances"]) == 9,
          len(by_id(stored(pg)["customers"], "c1")["insurances"]))
    t2 = wait_toast(pg, "되돌렸")
    check("되돌리기: 안내 토스트", "되돌렸습니다" in t2["msg"], t2)

    pg.wait_for_timeout(3300)   # 되돌리기 안내 토스트가 사라질 때까지

    # ── 상세 화면에서 열기: 닫으면 상세로 복귀, 실행하면 상세 즉시 갱신 ──
    pg.evaluate("""() => {
        const el = [...document.querySelectorAll('.card')].find(c => c.textContent.includes('홍길동'));
        el.click();
    }""")
    pg.wait_for_timeout(700)
    pg.click("#fDetail")
    pg.wait_for_timeout(700)
    check("상세: 홍길동 가입보험현황 9건", modal_title(pg) == "홍길동 고객"
          and pg.locator("#modalBody .ins-card").count() == 9, modal_title(pg))
    d_btn = pg.query_selector("#dDedup")
    check("진입점: 상세 가입보험현황 영역 ‘🧹 중복 보험 정리’",
          bool(d_btn) and "🧹 중복 보험 정리" in d_btn.inner_text(), d_btn and d_btn.inner_text())
    pg.click("#dDedup")
    pg.wait_for_timeout(400)
    check("상세에서 연 모달", modal_title(pg) == "🧹 중복 보험 정리", modal_title(pg))
    pg.click("#ddCancel")
    pg.wait_for_timeout(400)
    check("모달 닫기: 상세 화면으로 복귀", modal_title(pg) == "홍길동 고객"
          and pg.locator("#modalBody .ins-card").count() == 9, (modal_title(pg), pg.locator("#modalBody .ins-card").count()))

    pg.click("#dDedup")
    pg.wait_for_timeout(400)
    pg.click("#ddRun")
    pg.wait_for_timeout(600)
    check("상세에서 실행: 상세 즉시 다시 그림(9건 → 6건, 대표 계약 표시)",
          modal_title(pg) == "홍길동 고객" and pg.locator("#modalBody .ins-card").count() == 6
          and "대표 계약" in pg.inner_text("#modalBody") and "별칭 중복" in pg.inner_text("#modalBody"),
          (modal_title(pg), pg.locator("#modalBody .ins-card").count()))
    t = wait_toast(pg, "정리 완료")
    check("상세에서 실행: 토스트 + 되돌리기", "중복 보험 4건 정리 완료" in t["msg"] and t["action"] == "되돌리기", t)
    # 8초 뒤 토스트 자동 닫힘
    pg.wait_for_timeout(6300)
    t7 = toast_state(pg)
    check("되돌리기: 6.5초 뒤에도 유지", not t7["hidden"], t7)
    pg.wait_for_timeout(1900)
    t8 = toast_state(pg)
    check("되돌리기: 8초 지나면 자동으로 사라짐", t8["hidden"], t8)
    data2 = customers(pg)
    check("8초 뒤: 정리 결과 유지(홍길동 6건 · 김가상 3건)",
          len(by_id(data2, "c1")["insurances"]) == 6 and len(by_id(data2, "c2")["insurances"]) == 3,
          (len(by_id(data2, "c1")["insurances"]), len(by_id(data2, "c2")["insurances"])))

    # 새로 고침해도 정리 결과 유지
    pg.reload(wait_until="load")
    pg.wait_for_timeout(1300)
    data3 = customers(pg)
    check("새로 고침 뒤에도 정리 결과 유지",
          len(by_id(data3, "c1")["insurances"]) == 6 and len(by_id(data3, "c2")["insurances"]) == 3,
          [(len(c["insurances"])) for c in data3])

    # ── 중복 0건 안내 ───────────────────────────────────────────
    pg.click("#btnSettings")
    pg.wait_for_timeout(500)
    pg.click("#sDedup")
    t0 = wait_toast(pg, "중복으로 입력된 보험이 없습니다")
    check("중복 0건: ‘중복으로 입력된 보험이 없습니다.’ 토스트",
          "중복으로 입력된 보험이 없습니다." == t0["msg"], t0)
    check("중복 0건: 설정 화면 그대로(모달 안 바뀜)", modal_title(pg) == "설정", modal_title(pg))

    # 서비스 워커 새 캐시
    pg.wait_for_timeout(600)
    pg.reload(wait_until="load")
    pg.wait_for_timeout(1400)
    caches = pg.evaluate("async () => await caches.keys()")
    check("서비스 워커: v" + VERSION + " 새 캐시", any(VERSION in c for c in caches), caches)

    new_errs = [e for e in errs if "favicon" not in e]
    check("모바일: 콘솔·페이지 오류 0건", len(new_errs) == 0, new_errs[:3])
    ctx.close()


def desktop_flow(browser, shots):
    ctx, pg, errs = new_page(browser, 1280, 900)
    pg.goto(BASE + "/", wait_until="load")
    pg.wait_for_timeout(1400)
    seed(pg)
    seed_and_serve_ok(pg, errs, "PC")

    side = pg.query_selector("#sumDedup")
    box = side.bounding_box() if side else None
    check("PC: 현황 요약에 ‘중복 보험 정리’ 버튼 표시", bool(side) and bool(box) and box["width"] > 80, box)

    pg.click("#btnSettings")
    pg.wait_for_timeout(500)
    pg.click("#sDedup")
    pg.wait_for_timeout(500)
    check("PC 모달: 통계·목록 4줄", modal_title(pg) == "🧹 중복 보험 정리"
          and pg.inner_text("#ddDupCount") == "4건" and pg.inner_text("#ddRemainCount") == "9건"
          and pg.inner_text("#ddRemovedFee") == "87,000원" and pg.locator("#ddList .dd-row").count() == 4,
          (modal_title(pg), pg.inner_text("#ddDupCount")))
    over = pg.evaluate("""() => {
        const b = document.getElementById('modalBody');
        return { doc: document.documentElement.scrollWidth - window.innerWidth, body: b.scrollWidth - b.clientWidth };
    }""")
    check("PC 1280px: 가로 넘침 없음", over["doc"] <= 1 and over["body"] <= 1, over)
    pg.screenshot(path=f"{shots}/pc-dedup-modal.png")
    pg.click("#ddCancel")
    pg.wait_for_timeout(300)

    # PC 패널 → 상세 → 중복 정리 실행 → 상세 즉시 갱신 → 되돌리기
    pg.evaluate("() => window.__ledger.selectPanel('c1')")
    pg.wait_for_timeout(500)
    pg.click('#selBody [data-sel-act="detail"]')
    pg.wait_for_timeout(500)
    check("PC 상세: 가입보험 9건", modal_title(pg) == "홍길동 고객"
          and pg.locator("#modalBody .ins-card").count() == 9, modal_title(pg))
    pg.click("#dDedup")
    pg.wait_for_timeout(400)
    pg.click("#ddRun")
    pg.wait_for_timeout(500)
    check("PC 상세: 실행 후 즉시 6건으로 다시 그림",
          modal_title(pg) == "홍길동 고객" and pg.locator("#modalBody .ins-card").count() == 6,
          (modal_title(pg), pg.locator("#modalBody .ins-card").count()))
    t = wait_toast(pg, "정리 완료")
    check("PC: 토스트 + 되돌리기", "중복 보험 4건 정리 완료" in t["msg"] and t["action"] == "되돌리기", t)
    pg.click("#toastAction")
    pg.wait_for_timeout(500)
    check("PC: 되돌리기 → 상세 9건으로 복구",
          modal_title(pg) == "홍길동 고객" and pg.locator("#modalBody .ins-card").count() == 9
          and len(customers(pg)[0]["insurances"]) == 9,
          (modal_title(pg), pg.locator("#modalBody .ins-card").count()))
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(300)

    new_errs = [e for e in errs if "favicon" not in e]
    check("PC: 콘솔·페이지 오류 0건", len(new_errs) == 0, new_errs[:3])
    ctx.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--shots", default=os.path.join("/workspace", "artifacts", "yw-ledger-dedup"))
    args = ap.parse_args()
    os.makedirs(args.shots, exist_ok=True)
    srv = serve(os.path.abspath(args.root))
    t0 = time.time()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox"])
            mobile_flow(browser, args.shots)
            desktop_flow(browser, args.shots)
            browser.close()
    finally:
        srv.shutdown()
    print("\n" + "─" * 60)
    print(f"통과 {len(PASS)} · 실패 {len(FAIL)}  ({time.time() - t0:.1f}초)")
    if FAIL:
        print("실패 목록:")
        for n, d in FAIL:
            print(" -", n, "→", str(d)[:300])
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
