#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YW고객관리대장 v1.9.1 — '가입보험현황' 항목 개편 검증

    python3 test/insurance-fields-test.py [--root <저장소 경로>] [--shots <사진 폴더>]

- 항목 순서: 보험사 · 상품명 · 증권번호 · 계약일자 · 납입기간 · 보험료 ·
            계약자(이름·주민등록번호·휴대전화) · 피보험자(이름·주민등록번호·휴대전화) ·
            출금계좌 · 출금일 · 고객센터 · 비고
- 보험사를 고르면 고객센터 번호가 자동 입력 (직접 고친 번호는 유지)
- 계약자·피보험자 '고객 정보 넣기', 주민등록번호 자동 하이픈, 휴대전화 하이픈
- 저장 → 목록/상세/PC 패널 → 미리보기(A4)·인쇄 → CSV·XLSX·JSON·드라이브 동기화
- 옛 자료(이름 한 칸짜리 계약자·피보험자) 호환과 기존 값 보존
- 모바일 390px 가로 넘침 없음 · PC 1280px · 콘솔 오류 0건
"""
import os
import sys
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
PORT = 8891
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


def find_customer(pg, name):
    return pg.evaluate("""(n) => {
        const c = (window.__ledger.db.customers || []).find(x => x.name === n);
        return c ? JSON.parse(JSON.stringify(c)) : null;
    }""", name)


BLOCK_LABELS_JS = """() => {
    const b = document.querySelector('.ins-block');
    if (!b) return null;
    return [...b.querySelectorAll('label.field > .label')].map(l => l.textContent.trim());
}"""


def mobile_flow(browser, shots):
    ctx, pg, errs = new_page(browser)
    pg.goto(BASE + "/", wait_until="load")
    pg.wait_for_timeout(1600)
    check("앱 버전 v" + VERSION, pg.evaluate("() => window.__ledger.version") == VERSION,
          pg.evaluate("() => window.__ledger.version"))

    # ── 고객센터 자동 입력표: 주요 보험사 번호 확인 ────────────────
    table = {
        "삼성생명": "1588-3114", "한화생명": "1588-6363", "교보생명": "1588-1001",
        "신한라이프": "1588-5580", "NH농협생명": "1544-4000", "미래에셋생명": "1588-0220",
        "동양생명": "1577-1004", "흥국생명": "1588-2288", "KB라이프": "1588-3374",
        "DB생명": "1588-3131", "ABL생명": "1588-6500", "AIA생명": "1588-9898",
        "메트라이프생명": "1588-9600", "라이나생명": "1588-0058", "KDB생명": "1588-4040",
        "처브라이프": "1599-4600", "iM라이프": "1588-4770", "푸본현대생명": "1577-3311",
        "하나생명": "1577-1112", "BNP파리바카디프생명": "1688-1118",
        "삼성화재": "1588-5114", "현대해상": "1588-5656", "DB손해보험": "1588-0100",
        "KB손해보험": "1544-0114", "메리츠화재": "1566-7711", "한화손해보험": "1566-8000",
        "롯데손해보험": "1588-3344", "흥국화재": "1688-1688", "NH농협손해보험": "1644-9000",
        "MG손해보험": "1588-5959", "AIG손해보험": "1544-2792", "악사손해보험(AXA)": "1566-1566",
        "하나손해보험": "1566-3000", "신한EZ손해보험": "1544-2580",
        "카카오페이손해보험": "1544-0022", "우체국보험": "1599-0100",
        "수협보험": "1588-4119", "신협공제": "1544-3030", "새마을금고공제": "1599-9010",
    }
    got = pg.evaluate("(names) => names.map(n => [n, window.__ledger.callCenter(n)])", list(table.keys()))
    bad = [[n, v, table[n]] for n, v in got if v != table[n]]
    check("고객센터 표: 주요 보험사 %d곳 번호 일치" % len(table), not bad, bad[:6])
    alias = pg.evaluate("""() => ({
        old: window.__ledger.callCenter('농협생명'),
        orange: window.__ledger.callCenter('오렌지라이프'),
        pru: window.__ledger.callCenter('푸르덴셜생명'),
        carr: window.__ledger.callCenter('캐롯손해보험'),
        dgb: window.__ledger.callCenter('DGB생명'),
        space: window.__ledger.callCenter('삼성 생명'),
        amb: window.__ledger.callCenter('삼성'),
        unknown: window.__ledger.callCenter('없는보험사')
    })""")
    check("고객센터 표: 옛 이름·띄어쓰기로도 찾음",
          alias["old"] == "1544-4000" and alias["orange"] == "1588-5580" and alias["pru"] == "1588-5580"
          and alias["carr"] == "1566-3000" and alias["dgb"] == "1588-4770" and alias["space"] == "1588-3114", alias)
    check("고객센터 표: 여럿이 걸리는 이름('삼성')과 모르는 이름은 비움",
          alias["amb"] == "" and alias["unknown"] == "", alias)

    # ── 고객 추가 폼: 항목 순서 ────────────────────────────────
    pg.click("#btnAdd")
    pg.wait_for_timeout(800)
    labels = pg.evaluate(BLOCK_LABELS_JS)
    run_head = [l for l in (labels or []) if l in ("보험사", "상품명", "증권번호", "계약일자", "납입기간", "보험료(원)",
                                              "출금계좌", "출금일(매월)", "유지상태", "고객센터", "비고")]
    check("폼: 항목 11개 이름과 순서",
          run_head == ["보험사", "상품명", "증권번호", "계약일자", "납입기간", "보험료(원)",
                       "출금계좌", "출금일(매월)", "유지상태", "고객센터", "비고"], run_head)
    groups = pg.evaluate("""() => [...document.querySelectorAll('.ins-block .ins-group')].map(g => ({
        title: g.querySelector('.gr-title').textContent.trim(),
        subs: [...g.querySelectorAll('label.field > .label')].map(l => l.textContent.trim()),
        hasFill: !!g.querySelector('[data-act="fillCust"]')
    }))""")
    check("폼: 계약자·피보험자 묶음이 차례대로 있음",
          [g["title"] for g in groups] == ["계약자", "피보험자"], groups)
    check("폼: 묶음마다 이름·주민등록번호·휴대전화",
          all(g["subs"] == ["이름", "주민등록번호", "휴대전화"] for g in groups), groups)
    check("폼: '고객 정보 넣기' 단추", all(g["hasFill"] for g in groups), groups)
    terms = pg.evaluate("""() => {
        const el = document.querySelector('[data-f="payTerm"]');
        return { tag: el.tagName, list: el.getAttribute('list'),
                 opts: [...document.querySelectorAll('#insPayTerms option')].map(o => o.value) };
    }""")
    check("폼: 납입기간 칸 + 자주 쓰는 기간 목록", "20년납" in terms["opts"] and "전기납" in terms["opts"], terms)

    # 항목 순서를 화면 세로 위치로도 확인 (계약자 → 피보험자 → 출금계좌 → 출금일 → 고객센터)
    order_ok = pg.evaluate("""() => {
        const y = (sel) => { const e = document.querySelector(sel); return e ? e.getBoundingClientRect().top : null; };
        const b = document.querySelector('.ins-block');
        const top = (label) => {
            const l = [...b.querySelectorAll('label.field > .label')].find(x => x.textContent.trim() === label);
            return l ? l.getBoundingClientRect().top : null;
        };
        const seq = ['보험사','상품명','증권번호','계약일자','납입기간','보험료(원)','출금계좌','출금일(매월)','고객센터','비고'].map(top);
        const grp = [...b.querySelectorAll('.ins-group .gr-title')].map(g => g.getBoundingClientRect().top);
        const all = seq.concat(grp);
        if (all.some(v => v === null)) return false;
        // 계약자 묶음은 보험료와 출금계좌 사이, 피보험자는 그 다음
        const fee = top('보험료(원)'), acc = top('출금계좌');
        const okOrder = seq[0] < seq[1] < seq[2] < seq[3] < seq[4] < seq[5] && fee < grp[0] < grp[1] < acc && acc < top('출금일(매월)');
        return okOrder;
    }""")
    check("폼: 화면에 놓인 순서가 요청 순서와 같음", order_ok, "")
    pg.screenshot(path=f"{shots}/mobile-form-ins.png")

    # ── 보험사 입력 → 고객센터 자동 입력 ─────────────────────
    company = pg.query_selector('.ins-block [data-f="company"]')
    company.scroll_into_view_if_needed()
    company.click()
    company.type("삼성생명", delay=90)
    pg.wait_for_timeout(350)
    check("자동: '삼성생명' → 고객센터 1588-3114",
          pg.input_value('.ins-block [data-f="callCenter"]') == "1588-3114",
          pg.input_value('.ins-block [data-f="callCenter"]'))
    company.fill("")
    company.type("DB손해보험", delay=70)
    pg.wait_for_timeout(350)
    check("자동: 보험사를 바꾸면 번호도 바뀜(1588-0100)",
          pg.input_value('.ins-block [data-f="callCenter"]') == "1588-0100",
          pg.input_value('.ins-block [data-f="callCenter"]'))
    # 손으로 고친 번호는 보험사를 바꿔도 그대로
    pg.fill('.ins-block [data-f="callCenter"]', "051-123-4567")
    company.fill("")
    company.type("교보생명", delay=70)
    pg.wait_for_timeout(350)
    check("자동: 직접 고친 번호는 덮어쓰지 않음",
          pg.input_value('.ins-block [data-f="callCenter"]') == "051-123-4567",
          pg.input_value('.ins-block [data-f="callCenter"]'))
    # 지우고 다시 고르면 자동 번호가 다시 들어감
    pg.fill('.ins-block [data-f="callCenter"]', "")
    company.fill("")
    company.type("흥국생명", delay=70)
    pg.wait_for_timeout(350)
    check("자동: 비운 뒤 보험사를 다시 고르면 채워짐",
          pg.input_value('.ins-block [data-f="callCenter"]') == "1588-2288",
          pg.input_value('.ins-block [data-f="callCenter"]'))

    # ── '고객 정보 넣기' ────────────────────────────────────
    pg.fill("#f_name", "정하늘")
    pg.fill("#f_rrn", "6512061234567")
    pg.fill("#f_phone", "01098765432")
    pg.wait_for_timeout(200)
    check("폼: 고객 주민등록번호 자동 하이픈", pg.input_value("#f_rrn") == "651206-1234567", pg.input_value("#f_rrn"))
    fills = pg.query_selector_all('.ins-block [data-act="fillCust"]')
    fills[0].click()
    pg.wait_for_timeout(300)
    got_ct = pg.evaluate("""() => {
        const b = document.querySelector('.ins-block');
        const v = (f) => { const el = b.querySelector('[data-f="'+f+'"]'); return el ? el.value : null; };
        return { name: v('contractor'), rrn: v('contractorRrn'), tel: v('contractorPhone') };
    }""")
    check("계약자: 고객 정보 넣기 (이름·주민번호·휴대전화)",
          got_ct["name"] == "정하늘" and got_ct["rrn"] == "651206-1234567" and got_ct["tel"] == "010-9876-5432", got_ct)
    fills[1].click()
    pg.wait_for_timeout(300)
    got_in = pg.evaluate("""() => {
        const b = document.querySelector('.ins-block');
        const v = (f) => { const el = b.querySelector('[data-f="'+f+'"]'); return el ? el.value : null; };
        return { name: v('insured'), rrn: v('insuredRrn'), tel: v('insuredPhone') };
    }""")
    check("피보험자: 고객 정보 넣기", got_in["name"] == "정하늘" and got_in["rrn"] == "651206-1234567", got_in)

    # 피보험자는 배우자로 바꾸고 주민번호는 6자리만 (짧게 아는 경우)
    pg.fill('.ins-block [data-f="insured"]', "배우자")
    pg.fill('.ins-block [data-f="insuredRrn"]', "700101-2")
    pg.fill('.ins-block [data-f="insuredPhone"]', "")
    pg.wait_for_timeout(200)
    check("피보험자: 주민등록번호 자동 하이픈", pg.input_value('.ins-block [data-f="insuredRrn"]') == "700101-2",
          pg.input_value('.ins-block [data-f="insuredRrn"]'))

    # ── 나머지 항목 채우고 저장 ─────────────────────────────
    pg.fill('.ins-block [data-f="product"]', "무배당 실손의료비보험")
    pg.fill('.ins-block [data-f="policyNo"]', "2026-1111-2222")
    pg.fill('.ins-block [data-f="startDate"]', "2026-01-15")
    pg.fill('.ins-block [data-f="endDate"]', "2046-01-15")
    pg.fill('.ins-block [data-f="payTerm"]', "20년납")
    pg.fill('.ins-block [data-f="monthlyFee"]', "52000")
    pg.fill('.ins-block [data-f="withdrawAccount"]', "국민은행 012-34-5678901")
    pg.fill('.ins-block [data-f="payDay"]', "17")
    pg.fill('.ins-block [data-f="memo"]', "특약 2개 · 갱신형")
    pg.wait_for_timeout(200)
    check("폼: 보험료 자릿수 표시", pg.input_value('.ins-block [data-f="monthlyFee"]') == "52,000",
          pg.input_value('.ins-block [data-f="monthlyFee"]'))
    pg.screenshot(path=f"{shots}/mobile-form-ins-filled.png")
    pg.click("#fSave")
    pg.wait_for_timeout(1000)
    saved = find_customer(pg, "정하늘")
    ins = (saved or {}).get("insurances") or []
    one = ins[0] if ins else {}
    check("저장: 보험사·상품명·증권번호",
          one.get("company") == "흥국생명" and one.get("product") == "무배당 실손의료비보험" and one.get("policyNo") == "2026-1111-2222", one)
    check("저장: 계약일자·납입기간·보험료",
          one.get("startDate") == "2026-01-15" and one.get("payTerm") == "20년납" and one.get("monthlyFee") == 52000, one)
    check("저장: 계약자 3항목",
          one.get("contractor") == "정하늘" and one.get("contractorRrn") == "651206-1234567"
          and one.get("contractorPhone") == "010-9876-5432", one)
    check("저장: 피보험자 3항목",
          one.get("insured") == "배우자" and one.get("insuredRrn") == "700101-2" and one.get("insuredPhone") == "", one)
    check("저장: 출금계좌·출금일·고객센터·비고",
          one.get("withdrawAccount") == "국민은행 012-34-5678901" and one.get("payDay") == "17"
          and one.get("callCenter") == "1588-2288" and one.get("memo") == "특약 2개 · 갱신형", one)

    # ── 목록 카드 · 상세 ────────────────────────────────────
    card = pg.evaluate("""() => {
        const el = [...document.querySelectorAll('.card')].find(c => c.textContent.includes('정하늘'));
        return el ? el.innerText : '';
    }""")
    check("목록 카드: 보험·금액 표시", "1건" in card and "52,000" in card, card)
    pg.evaluate("""() => { [...document.querySelectorAll('.card')].find(c => c.textContent.includes('정하늘')).click(); }""")
    pg.wait_for_timeout(700)
    check("카드 클릭: 수정 화면", pg.inner_text("#modalTitle") == "고객 수정", pg.inner_text("#modalTitle"))
    check("수정: 계약자 값 유지", pg.input_value('.ins-block [data-f="contractor"]') == "정하늘",
          pg.input_value('.ins-block [data-f="contractor"]'))
    check("수정: 납입기간·출금계좌 유지",
          pg.input_value('.ins-block [data-f="payTerm"]') == "20년납"
          and pg.input_value('.ins-block [data-f="withdrawAccount"]') == "국민은행 012-34-5678901", "")
    pg.screenshot(path=f"{shots}/mobile-edit-ins.png")
    pg.click("#fDetail")
    pg.wait_for_timeout(700)
    detail = pg.inner_text("#modalBody")
    for need in ["계약자", "정하늘", "651206-1234567", "010-9876-5432", "피보험자", "배우자",
                 "출금계좌", "국민은행 012-34-5678901", "출금일 매월 17일", "납입 20년납", "1588-2288", "특약 2개"]:
        check("상세: '" + need + "'", need in detail, detail[:400])
    tel = pg.evaluate("""() => [...document.querySelectorAll('#modalBody a[href^="tel:"]')].map(a => a.getAttribute('href'))""")
    check("상세: 계약자 휴대전화·고객센터 바로걸기", "tel:01098765432" in tel and "tel:15882288" in tel, tel)
    pg.screenshot(path=f"{shots}/mobile-detail-ins.png")

    # ── 가입보험현황 미리보기(A4·PDF) ─────────────────────────
    pg.click("#dInsPrev")
    pg.wait_for_timeout(700)
    sheet = pg.inner_text("#insPrevBody")
    for need in ["보험사", "흥국생명", "납입기간", "20년납", "계약자", "피보험자", "출금계좌",
                 "국민은행 012-34-5678901", "출금일", "매월 17일", "고객센터", "1588-2288"]:
        check("미리보기: '" + need + "'", need in sheet, sheet[:500])
    check("미리보기: 주민등록번호·휴대전화는 넣지 않음",
          "651206-1234567" not in sheet and "010-9876-5432" not in sheet
          and "주민등록번호" in sheet[-160:] and "넣지 않습니다" in sheet[-160:], sheet[-200:])
    pg.screenshot(path=f"{shots}/mobile-insprev.png")
    pg.click("#insPrevClose")
    pg.wait_for_timeout(400)

    # ── 전체 인쇄(A4) ────────────────────────────────────
    pg.evaluate("""() => {
        const c = window.__ledger.db.customers.find(x => x.name === '정하늘');
        window.__ledger.openPrint([c], '정하늘 1명');
    }""")
    pg.wait_for_timeout(800)
    full = pg.inner_text("#sheet")
    for need in ["납입기간", "20년납", "출금일", "출금계좌", "고객센터", "1588-2288", "계약자", "피보험자"]:
        check("인쇄: '" + need + "'", need in full, full[:500])
    pg.click("#btnPreviewClose")
    pg.wait_for_timeout(400)

    # ── 보험 2건 이상 추가·삭제, 해지 건 합계 제외 ─────────────
    pg.evaluate("""() => { [...document.querySelectorAll('.card')].find(c => c.textContent.includes('정하늘')).click(); }""")
    pg.wait_for_timeout(700)
    pg.click("#btnAddIns")
    pg.wait_for_timeout(500)
    blocks = pg.query_selector_all(".ins-block")
    check("보험 추가: 칸이 2개", len(blocks) == 2, len(blocks))
    second = blocks[1]
    second.query_selector('[data-f="company"]').fill("메리츠화재")
    second.query_selector('[data-f="monthlyFee"]').fill("30000")
    second.query_selector('[data-f="payDay"]').fill("5")
    pg.wait_for_timeout(300)
    check("보험 추가: 둘째 칸 고객센터 자동 입력",
          second.query_selector('[data-f="callCenter"]').input_value() == "1566-7711",
          second.query_selector('[data-f="callCenter"]').input_value())
    total = pg.inner_text("#insTotal")
    check("합계: 52,000 + 30,000", total.replace("원", "").replace(",", "") == "82000", total)
    second.query_selector('[data-f="status"]').select_option("해지")
    pg.wait_for_timeout(300)
    check("합계: '해지' 건은 빼고 계산", pg.inner_text("#insTotal").replace("원", "").replace(",", "") == "52000",
          pg.inner_text("#insTotal"))
    pg.click("#fSave")
    pg.wait_for_timeout(900)
    saved2 = find_customer(pg, "정하늘")
    check("저장: 보험 2건", len(saved2.get("insurances") or []) == 2, len(saved2.get("insurances") or []))
    check("저장: 둘째 보험 값", (saved2["insurances"][1].get("company") == "메리츠화재"
                             and saved2["insurances"][1].get("monthlyFee") == 30000
                             and saved2["insurances"][1].get("status") == "해지"), saved2["insurances"][1])

    # 삭제
    pg.evaluate("""() => { [...document.querySelectorAll('.card')].find(c => c.textContent.includes('정하늘')).click(); }""")
    pg.wait_for_timeout(700)
    pg.query_selector_all(".ins-block [data-act='delIns']")[1].click()
    pg.wait_for_timeout(400)
    check("보험 삭제: 다시 1건", len(pg.query_selector_all(".ins-block")) == 1, len(pg.query_selector_all(".ins-block")))
    check("보험 삭제: 머리 번호 다시 매김", "보험 1" in pg.inner_text(".ins-block"), "")
    pg.click("#fSave")
    pg.wait_for_timeout(900)
    check("보험 삭제 저장", len((find_customer(pg, "정하늘") or {}).get("insurances") or []) == 1, "")

    # ── 검색: 계약자·피보험자·출금계좌·보험사 ────────────────────
    for q, label, expect in [("배우자", "피보험자 이름", 1), ("국민은행", "출금계좌", 1),
                             ("흥국생명", "보험사", 1), ("1588-2288", "고객센터 번호", 1),
                             ("없는보험사", "없는 말", 0)]:
        pg.fill("#search", "")
        pg.fill("#search", q)
        pg.wait_for_timeout(450)
        n = pg.evaluate("() => document.querySelectorAll('.card').length")
        check(f"검색: {label}('{q}')", n == expect, n)
    pg.fill("#search", "")
    pg.wait_for_timeout(300)

    # ── CSV · XLSX · JSON · 드라이브 ───────────────────────────
    pg.click("#btnSettings")
    pg.wait_for_timeout(700)
    with pg.expect_download() as dl:
        pg.click("#sCsv")
        pg.wait_for_timeout(400)
    with open(dl.value.path(), "r", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    head = rows[0]
    want = ["보험사", "상품명", "증권번호", "계약일자", "만기일자", "납입기간", "보험료",
            "계약자", "계약자주민등록번호", "계약자휴대전화", "피보험자", "피보험자주민등록번호",
            "피보험자휴대전화", "출금계좌", "출금일", "유지상태", "고객센터", "보험비고"]
    check("CSV: 보험 항목 열 머리글", all(w in head for w in want), [w for w in want if w not in head])
    row = next((r for r in rows[1:] if r and r[0] == "정하늘"), None)
    def cell(k):
        return row[head.index(k)] if row and k in head else None
    check("CSV: 계약자·피보험자 값",
          cell("계약자") == "정하늘" and cell("계약자주민등록번호") == "651206-1234567"
          and cell("계약자휴대전화") == "010-9876-5432" and cell("피보험자") == "배우자", row)
    check("CSV: 납입기간·출금계좌·출금일·고객센터",
          cell("납입기간") == "20년납" and cell("출금계좌") == "국민은행 012-34-5678901"
          and cell("출금일") == "17" and cell("고객센터") == "1588-2288", row)

    with pg.expect_download() as dl2:
        pg.click("#sXlsx")
        pg.wait_for_timeout(700)
    xlsx_path = dl2.value.path()
    try:
        from openpyxl import load_workbook
        wb = load_workbook(xlsx_path)
        ws = wb["가입보험현황"]
        hdr = [c.value for c in ws[1]]
        crow = None
        for r in ws.iter_rows(min_row=2, values_only=True):
            if r[1] == "정하늘":
                crow = r
                break
        check("XLSX: 가입보험현황 열 머리글", all(w in hdr for w in want), [w for w in want if w not in hdr])
        def xcell(k):
            return crow[hdr.index(k)] if crow and k in hdr else None
        check("XLSX: 계약자·피보험자·출금계좌 값",
              xcell("계약자") == "정하늘" and xcell("피보험자") == "배우자"
              and xcell("출금계좌") == "국민은행 012-34-5678901" and xcell("납입기간") == "20년납", crow)
        check("XLSX: 출금일·고객센터", xcell("출금일") == "매월 17일" and xcell("고객센터") == "1588-2288", crow)
    except Exception as e:
        z = zipfile.ZipFile(xlsx_path)
        xml = z.read("xl/worksheets/sheet2.xml").decode("utf-8")
        check("XLSX: 가입보험현황 열 머리글", "납입기간" in xml and "출금계좌" in xml, str(e)[:200])
        check("XLSX: 계약자·출금계좌 값", "정하늘" in xml and "국민은행" in xml, str(e)[:200])

    with pg.expect_download() as dl3:
        pg.click("#sJson")
        pg.wait_for_timeout(500)
    with open(dl3.value.path(), "r", encoding="utf-8") as f:
        backup = json.load(f)
    items = backup.get("customers") or backup.get("items") or []
    bj = next((c for c in items if c.get("name") == "정하늘"), None)
    bins = (bj or {}).get("insurances") or [{}]
    check("JSON 백업: 새 항목 모두 저장",
          bins[0].get("payTerm") == "20년납" and bins[0].get("contractorRrn") == "651206-1234567"
          and bins[0].get("withdrawAccount") == "국민은행 012-34-5678901", bins[0])

    import shutil
    restore_path = "/tmp/ledger-restore-ins.json"
    shutil.copy(dl3.value.path(), restore_path)
    pg.set_input_files("#importFile", restore_path)
    pg.wait_for_timeout(800)
    pg.click("#confirmActions button:has-text('전부 바꾸기')")
    pg.wait_for_timeout(1100)
    restored = find_customer(pg, "정하늘")
    rins = (restored or {}).get("insurances") or [{}]
    check("JSON 복원: 새 항목 유지",
          rins[0].get("payTerm") == "20년납" and rins[0].get("contractorPhone") == "010-9876-5432"
          and rins[0].get("withdrawAccount") == "국민은행 012-34-5678901", rins[0])
    pg.evaluate("() => { var b = document.getElementById('modalClose'); if (b) b.click(); }")
    pg.wait_for_timeout(300)

    built = pg.evaluate("""async () => {
        const p = await window.__ledger.driveBuild();
        const c = (p.items || []).find(x => x.name === '정하늘');
        return c ? c.insurances[0] : null;
    }""")
    check("드라이브 동기화: 새 항목 포함",
          built and built.get("payTerm") == "20년납" and built.get("contractorRrn") == "651206-1234567", built)

    # ── 모바일 가로 넘침 ────────────────────────────────────
    over = pg.evaluate("""() => {
        const out = { doc: document.documentElement.scrollWidth, win: window.innerWidth, blocks: [] };
        document.querySelectorAll('.ins-block').forEach((b, i) => {
            if (b.scrollWidth > b.clientWidth + 1) out.blocks.push([i, b.scrollWidth, b.clientWidth]);
        });
        const wide = [...document.querySelectorAll('#custForm input, #custForm select')]
            .filter(el => el.getBoundingClientRect().width > window.innerWidth)
            .map(el => el.getAttribute('data-f') || el.id);
        out.wide = wide;
        return out;
    }""")
    check("모바일 390px: 보험 칸 가로 넘침 없음", not over["blocks"], over)
    check("모바일 390px: 화면 밖으로 나간 입력칸 없음", not over["wide"], over)
    pg.evaluate("""() => { const b = document.querySelector('.ins-block'); if (b) b.scrollIntoView({block:'center'}); }""")
    pg.wait_for_timeout(400)
    pg.screenshot(path=f"{shots}/mobile-ins-390.png")

    # ── 옛 자료 호환 (이름 한 칸짜리 계약자·피보험자 · 고객센터 없음) ──
    pg.evaluate("""() => {
        localStorage.setItem('customerLedger.v1', JSON.stringify({version:1, rev:5, deleted:{}, fileIds:{},
          customers: [{ id: 'oldc1', name: '옛고객', birth: '1955-03-04', phone: '010-1111-2222',
                       address: '부산 사하구', memo: '예전 자료',
                       insurances: [{ id: 'oldi1', company: '삼성화재', product: '무배당 암보험',
                                      policyNo: '2015-9999', startDate: '2015-05-05', endDate: '2035-05-05',
                                      contractor: '옛고객', insured: '아들', monthlyFee: 45000,
                                      payDay: '12', status: '정상', memo: '옛 비고' }] }]}));
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(1500)
    old = find_customer(pg, "옛고객")
    oi = (old or {}).get("insurances") or [{}]
    check("옛 자료: 값이 그대로 살아 있음",
          oi[0].get("company") == "삼성화재" and oi[0].get("product") == "무배당 암보험"
          and oi[0].get("monthlyFee") == 45000 and oi[0].get("payDay") == "12"
          and oi[0].get("policyNo") == "2015-9999" and oi[0].get("memo") == "옛 비고", oi[0])
    check("옛 자료: 이름 한 칸이 계약자·피보험자 이름으로 이어짐",
          oi[0].get("contractor") == "옛고객" and oi[0].get("insured") == "아들", oi[0])
    pg.evaluate("""() => { [...document.querySelectorAll('.card')].find(c => c.textContent.includes('옛고객')).click(); }""")
    pg.wait_for_timeout(700)
    check("옛 자료: 수정 화면 계약자 이름", pg.input_value('.ins-block [data-f="contractor"]') == "옛고객", "")
    check("옛 자료: 새 칸은 비어 있음",
          pg.input_value('.ins-block [data-f="contractorRrn"]') == ""
          and pg.input_value('.ins-block [data-f="withdrawAccount"]') == ""
          and pg.input_value('.ins-block [data-f="payTerm"]') == "", "")
    check("옛 자료: 고객센터는 보험사로 자동 보완",
          pg.input_value('.ins-block [data-f="callCenter"]') == "1588-5114",
          pg.input_value('.ins-block [data-f="callCenter"]'))
    pg.screenshot(path=f"{shots}/mobile-ins-old.png")
    pg.click("#fDetail")
    pg.wait_for_timeout(600)
    od = pg.inner_text("#modalBody")
    check("옛 자료: 상세에 계약자·고객센터 표시",
          "옛고객" in od and "아들" in od and "1588-5114" in od, od[:400])
    pg.click("#dEdit")
    pg.wait_for_timeout(700)
    pg.click("#fSave")
    pg.wait_for_timeout(900)
    osaved = find_customer(pg, "옛고객")
    oi2 = (osaved or {}).get("insurances") or [{}]
    check("옛 자료: 저장해도 기존 값 그대로",
          oi2[0].get("company") == "삼성화재" and oi2[0].get("contractor") == "옛고객"
          and oi2[0].get("insured") == "아들" and oi2[0].get("monthlyFee") == 45000
          and oi2[0].get("payTerm") == "", oi2[0])
    check("옛 자료: 저장하면 자동으로 채운 고객센터가 기록됨", oi2[0].get("callCenter") == "1588-5114", oi2[0])

    # 보험 없는 고객도 그대로
    pg.evaluate("""() => {
        localStorage.setItem('customerLedger.v1', JSON.stringify({version:1, rev:6, deleted:{}, fileIds:{},
          customers: [{ id: 'noc1', name: '무보험', birth: '1960-01-01', phone: '010-0000-0000', insurances: [] }]}));
    }""")
    pg.reload(wait_until="load")
    pg.wait_for_timeout(1400)
    pg.evaluate("""() => { [...document.querySelectorAll('.card')].find(c => c.textContent.includes('무보험')).click(); }""")
    pg.wait_for_timeout(700)
    check("보험 없는 고객: 빈 칸 하나로 열림", len(pg.query_selector_all(".ins-block")) == 1, "")
    pg.click("#fSave")
    pg.wait_for_timeout(800)
    check("보험 없는 고객: 그대로 저장(빈 보험 안 남음)",
          len((find_customer(pg, "무보험") or {}).get("insurances") or []) == 0, find_customer(pg, "무보험"))

    # ── 서비스 워커 새 캐시 ──────────────────────────────────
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
    pg.wait_for_timeout(1600)
    pg.click("#btnSettings")
    pg.wait_for_timeout(600)
    pg.click("#sSample")
    pg.wait_for_timeout(1000)
    card = pg.evaluate("""() => {
        const el = [...document.querySelectorAll('.card')].find(c => c.textContent.includes('김영수'));
        return el ? el.innerText : '';
    }""")
    check("PC: 샘플 카드에 보험 표시", "보험 1건" in card and "38,500원" in card, card)
    pg.evaluate("""() => {
        const el = [...document.querySelectorAll('.card')].find(c => c.textContent.includes('김영수'));
        window.__ledger.selectPanel(el.getAttribute('data-id'));
    }""")
    pg.wait_for_timeout(600)
    panel = pg.inner_text("#selBody")
    check("PC 패널: 계약자·출금계좌·출금일",
          "계약자 김영수" in panel and "국민은행 012-34-5678901" in panel and "출금일 매월 26일" in panel, panel[:500])
    check("PC 패널: 샘플 고객센터 자동 표시", "1588-2288" in panel, panel[:400])
    pg.screenshot(path=f"{shots}/pc-panel-ins.png")

    pg.evaluate("() => { document.getElementById('btnAddTop').click(); }")
    pg.wait_for_timeout(800)
    pg.evaluate("document.querySelector('.ins-block').scrollIntoView({block:'start'})")
    pg.wait_for_timeout(400)
    pg.screenshot(path=f"{shots}/pc-form-ins.png")
    over = pg.evaluate("""() => {
        const b = document.querySelector('.ins-block');
        const groups = [...document.querySelectorAll('.ins-group')];
        return { block: b ? b.scrollWidth - b.clientWidth : 0,
                 grp: groups.map(g => g.scrollWidth - g.clientWidth) };
    }""")
    check("PC: 보험 칸 넘침 없음", over["block"] <= 1 and all(v <= 1 for v in over["grp"]), over)
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(400)
    new_errs = [e for e in errs if "favicon" not in e]
    check("PC: 콘솔·페이지 오류 0건", len(new_errs) == 0, new_errs[:3])
    ctx.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--shots", default=os.path.join("/workspace", "artifacts", "yw-ledger-ins"))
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
