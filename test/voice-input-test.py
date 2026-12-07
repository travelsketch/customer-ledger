#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YW 음성 입력 공통 모듈(shared/yw-voice-input) 검증 — 12개 앱 전체.

    python3 test/voice-input-test.py [--root <저장소 경로>] [--shots <사진 저장 폴더>]

- 12개 앱: 모듈·스타일 로드, 오류 0건(모듈 없이 열었을 때와 비교), 입력칸별 🎤 버튼,
  뺄 칸(날짜·시간·파일·체크박스) 제외, 서비스 워커 등록까지 확인
- 주요 앱: 🎤 클릭 → 음성 인식(모의) → 입력칸 반영 → input·change 이벤트 → 앱 기능 반영
- 숫자 칸(금액·우편번호·인원)은 숫자만, 메모는 이어 붙이기, 취소는 되돌리기
- 모바일 390px / PC 1280px 화면에서 겹침 확인용 스크린샷 저장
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
PORT = 8877
BASE = f"http://127.0.0.1:{PORT}"

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append((name, detail))
    line = ("  통과 " if ok else "  실패 ") + name
    if not ok and detail:
        line += "  → " + str(detail)[:400]
    print(line, flush=True)


# ── 음성 인식 모의 객체 ─────────────────────────────────────────────
MOCK = r"""
window.__rec = { started: 0, stopped: 0, text: '', mode: 'final', error: '', parts: [] };
window.SpeechRecognition = window.webkitSpeechRecognition = function () {
  var rec = this;
  rec.lang = ''; rec.continuous = false; rec.interimResults = false; rec.maxAlternatives = 1;
  rec.start = function () {
    window.__rec.started++;
    var cfg = window.__rec;
    setTimeout(function () { if (rec.onstart) rec.onstart(); }, 0);
    var mode = cfg.mode, text = cfg.text;
    if (mode === 'error') {
      setTimeout(function () {
        if (rec.onerror) rec.onerror({ error: cfg.error || 'not-allowed' });
        if (rec.onend) rec.onend();
      }, 20);
      return;
    }
    if (mode === 'interim') {
      setTimeout(function () {
        if (rec.onresult) rec.onresult({ resultIndex: 0, results: [{ 0: { transcript: cfg.parts[0] || text }, isFinal: false, length: 1 }] });
      }, 20);
    }
    setTimeout(function () {
      var parts = (cfg.parts && cfg.parts.length) ? cfg.parts : [text];
      var results = parts.map(function (t) { return { 0: { transcript: t }, isFinal: true, length: 1 }; });
      if (rec.onresult) rec.onresult({ resultIndex: 0, results: results });
    }, 90);
  };
  rec.stop = function () {
    window.__rec.stopped++;
    setTimeout(function () { if (rec.onend) rec.onend(); }, 10);
  };
  rec.abort = function () {
    window.__rec.stopped++;
    setTimeout(function () { if (rec.onend) rec.onend(); }, 5);
  };
};
"""

APPS = [
    ("/", "ledger", "YW고객관리대장"),
    ("/yongwoo-schedule/", "schedule", "YW일정표2.0"),
    ("/yongwoo-cashbook/", "cashbook", "YW입출금관리대장"),
    ("/seolcheon-cashbook/", "seolcheon", "재부설천면향우회 입출금관리"),
    ("/yongwoo-note/", "note", "YW노트"),
    ("/yw-minutes/", "minutes", "YW회의록"),
    ("/yongwoo-planner/", "planner", "YW웹앱기획"),
    ("/yongwoo-consult/", "consult", "보험 상담 도우미"),
    ("/yongwoo-disease/", "disease", "예외질환 검색기"),
    ("/yongwoo-ga-checklist/", "ga", "GA 업무 체크리스트"),
    ("/yongwoo-route/", "route", "YW트랭글"),
    ("/yongwoo-transfer/", "transfer", "YW 전송함"),
]

# 입력칸에 붙은 🎤 버튼 위치·클릭 도우미 (페이지 안에서 실행)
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
  return { x: q.x + q.width / 2, y: q.y + q.height / 2, w: q.width, h: q.height, dist: bd,
           topAtPoint: (document.elementFromPoint(q.x + q.width / 2, q.y + q.height / 2) || {}).tagName };
}
"""


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class Server(ThreadingHTTPServer):
    def handle_error(self, *a):      # 앱이 요청을 끊어도(파일 이동 등) 조용히 넘어감
        pass


def serve(root):
    srv = Server(("127.0.0.1", PORT), functools.partial(Quiet, directory=root))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def new_page(browser, w=390, h=844, block_voice=False):
    ctx = browser.new_context(viewport={"width": w, "height": h}, is_mobile=(w < 600), has_touch=(w < 600),
                              locale="ko-KR", device_scale_factor=2)
    ctx.add_init_script(MOCK)
    if block_voice:
        ctx.route("**/shared/yw-voice-input.js", lambda route: route.abort())
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    pg.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
    return ctx, pg, errs


def errkey(e):
    return e.split("\n")[0][:160]


def dictation(pg, selector, text, mode="final", parts=None, click=True, keep=False):
    """입력칸 옆 🎤 를 눌러 말하고 결과가 들어오기를 기다린다."""
    pg.evaluate("""(args) => {
        window.__rec.started = 0; window.__rec.stopped = 0;
        window.__rec.text = args.t; window.__rec.mode = args.m; window.__rec.parts = args.p || [];
    }""", {"t": text, "m": mode, "p": parts or []})
    if click:
        box = pg.evaluate(JS_CHIP_FOR, selector)
        if not isinstance(box, dict) or "x" not in box:
            return {"ok": False, "reason": box}
        pg.mouse.click(box["x"], box["y"])
        pg.wait_for_timeout(280)
        if not keep:
            stop_listening(pg)
        return {"ok": True, "box": box}
    return {"ok": True}


def stop_listening(pg):
    if pg.evaluate("() => { var b = document.getElementById('ywvBar'); return b && !b.hidden; }"):
        pg.click("#ywvBar .ywv-stop")
        pg.wait_for_timeout(220)


# ══════════════════════════════════════════════════════════════════
# 1) 12개 앱 공통 점검
# ══════════════════════════════════════════════════════════════════
def common_checks(browser, path, name, label):
    ctx0, pg0, err0 = new_page(browser, block_voice=True)
    pg0.goto(BASE + path, wait_until="load")
    pg0.wait_for_timeout(1200)
    base = set(errkey(e) for e in err0)
    ctx0.close()

    ctx, pg, errs = new_page(browser)
    pg.goto(BASE + path, wait_until="load")
    pg.wait_for_timeout(1400)
    now = set(errkey(e) for e in errs)

    check(f"{label}: 공통 모듈 로드", pg.evaluate("() => !!(window.YWVoice && window.YWVoice.version === '1.0.0')"),
          pg.evaluate("() => window.YWVoice && window.YWVoice.version"))
    check(f"{label}: 새 오류 0건", len(now - base) == 0, list(now - base)[:3])

    info = pg.evaluate("""() => {
        const chips = [...document.querySelectorAll('.ywv-chip')];
        const fields = window.YWVoice.fields();
        return { chips: chips.length, fields: fields.length,
                 uniq: new Set(fields).size,
                 dupes: chips.length !== fields.length,
                 bad: chips.filter(c => !c.classList.contains('ywv-chip')).length,
                 layer: !!document.getElementById('ywvLayer'),
                 bar: !!document.getElementById('ywvBar'),
                 css: (function(){ const c = chips[0]; if (!c) return 'no-chip';
                        const s = getComputedStyle(c); return s.borderRadius + '|' + s.position; })() };
    }""")
    check(f"{label}: 입력칸마다 🎤 버튼 1개", info["layer"] and info["bar"] and info["chips"] == info["fields"] and info["uniq"] == info["fields"],
          info)
    if info["chips"]:
        check(f"{label}: 버튼 스타일 적용", "50%" in info["css"] or "14px" in info["css"], info["css"])

    # 한글 기본 입력 힌트 — <html lang="ko"> · 글자 칸 lang="ko" · inputmode="text"
    lang_info = pg.evaluate("""() => {
        const root = document.documentElement.lang;
        const isKo = (e) => e.tagName === 'TEXTAREA' ||
            ['text', 'search', ''].includes((e.getAttribute('type') || 'text').toLowerCase());
        const flds = [...document.querySelectorAll('input,textarea')].filter(isKo)
                       .filter(e => e.getAttribute('data-lang') !== 'en');
        const notKo = flds.filter(e => e.getAttribute('lang') !== 'ko');
        const noIm = flds.filter(e => e.getAttribute('inputmode') !== 'text');
        return { root, n: flds.length, notKo: notKo.map(e => e.id || e.getAttribute('placeholder')),
                 noIm: noIm.map(e => e.id || e.getAttribute('placeholder')) };
    }""")
    check(f"{label}: <html lang=\"ko\">", lang_info["root"] == "ko", lang_info["root"])
    check(f"{label}: 글자 칸 lang=\"ko\"", not lang_info["notKo"], lang_info)

    # 뺄 칸(날짜·시간·파일·체크박스)에는 붙지 않음
    bad = pg.evaluate("""() => {
        const skip = ['date','time','month','week','file','checkbox','radio','password','color','range','hidden','datetime-local'];
        const fields = new Set(window.YWVoice.fields());
        return [...document.querySelectorAll('input')].filter(i => skip.includes((i.type||'text')) && fields.has(i))
                 .map(i => i.id + ':' + i.type);
    }""")
    check(f"{label}: 날짜·시간·파일·체크박스 제외", len(bad) == 0, bad)

    # 전용 칸(숫자·전화)의 키패드 속성은 그대로
    keep = pg.evaluate("""() => {
        const out = {};
        for (const id of ['f_phone', 'f_zip', 'f_count', 'f_date', 'searchInput', 'q']) {
            const e = document.getElementById(id);
            if (e) out[id] = [e.getAttribute('type'), e.getAttribute('inputmode'), e.getAttribute('lang')];
        }
        return out;
    }""")
    bad_keep = {k: v for k, v in keep.items() if v[0] in ('number', 'date', 'time') and v[2] == 'ko'}
    check(f"{label}: 숫자·날짜 칸은 건드리지 않음", not bad_keep, keep)

    # 인쇄에는 버튼이 나오지 않음
    pg.emulate_media(media="print")
    disp = pg.evaluate("() => getComputedStyle(document.getElementById('ywvLayer')).display")
    pg.emulate_media(media="screen")
    check(f"{label}: 인쇄·PDF에서 버튼 숨김", disp == "none", disp)

    # 서비스 워커(새 캐시) 등록
    pg.wait_for_timeout(600)
    pg.reload(wait_until="load")
    pg.wait_for_timeout(1500)
    sw = pg.evaluate("""async () => {
        if (!('serviceWorker' in navigator)) return 'none';
        const rs = await navigator.serviceWorker.getRegistrations();
        return { n: rs.length, active: rs.filter(r => r.active).length, controlled: !!navigator.serviceWorker.controller };
    }""")
    check(f"{label}: 서비스 워커 등록", isinstance(sw, dict) and sw["n"] >= 1 and sw["active"] >= 1, sw)

    return ctx, pg, errs


# ══════════════════════════════════════════════════════════════════
# 2) 앱별 실제 입력
# ══════════════════════════════════════════════════════════════════
def test_schedule(browser, shots):
    ctx, pg, errs = common_checks(browser, "/yongwoo-schedule/", "schedule", "YW일정표2.0")
    pg.evaluate("document.getElementById('dly-evText').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(500)

    # (1) 이날의 스케줄 — 말해서 일정 추가
    r = dictation(pg, "#dly-evText", "오후 세 시 치과 예약", keep=True)
    check("일정표2.0: 🎤 클릭으로 인식 시작", r["ok"] and pg.evaluate("() => window.__rec.started") == 1, r)
    check("일정표2.0: 일정 내용에 글이 들어감", pg.input_value("#dly-evText") == "오후 세 시 치과 예약", pg.input_value("#dly-evText"))
    check("일정표2.0: 듣는 중 표시줄", pg.evaluate("() => !document.getElementById('ywvBar').hidden"))
    pg.screenshot(path=f"{shots}/schedule-listening.png")
    stop_listening(pg)
    check("일정표2.0: 중지하면 표시줄이 사라짐", pg.evaluate("() => document.getElementById('ywvBar').hidden"))

    pg.evaluate("() => { window.__evs = []; const el = document.getElementById('dly-evText'); el.addEventListener('input', () => window.__evs.push('input')); el.addEventListener('change', () => window.__evs.push('change')); }")
    dictation(pg, "#dly-evText", "저녁 일곱 시 가족 식사")
    evs = pg.evaluate("() => window.__evs")
    check("일정표2.0: input·change 이벤트 발생", "input" in evs and "change" in evs, evs)

    # 앱 저장 동작까지 (추가 버튼)
    pg.click("#dly-evForm .add-btn")
    pg.wait_for_timeout(400)
    check("일정표2.0: 말한 일정이 목록에 저장", "저녁 일곱 시 가족 식사" in pg.inner_text("#dly-eventList"), pg.inner_text("#dly-eventList")[:120])

    # (2) 루틴 추가 (inline-add 줄)
    pg.evaluate("document.querySelector('[data-act=\"routine-open\"]').click()")
    pg.wait_for_timeout(300)
    pg.evaluate("document.getElementById('dly-routineInput').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(400)
    w_before = pg.evaluate("() => document.getElementById('dly-routineInput').getBoundingClientRect().width")
    dictation(pg, "#dly-routineInput", "아침 스트레칭 영상")
    w_after = pg.evaluate("() => document.getElementById('dly-routineInput').getBoundingClientRect().width")
    check("일정표2.0: 루틴 이름에 글이 들어감", pg.input_value("#dly-routineInput") == "아침 스트레칭 영상", pg.input_value("#dly-routineInput"))
    check("일정표2.0: .inline-add 줄 배치 유지", abs(w_before - w_after) <= 1, (w_before, w_after))
    pg.screenshot(path=f"{shots}/schedule-routine.png")
    pg.evaluate("document.querySelector('[data-act=\"routine-save\"]').click()")
    pg.wait_for_timeout(400)
    check("일정표2.0: 말한 루틴이 목록에 저장", "아침 스트레칭 영상" in pg.inner_text("#dly-routineList"), pg.inner_text("#dly-routineList")[:120])

    # (3) 검색 — 말해서 찾기 (기록 있는 화면)
    pg.evaluate("document.getElementById('dly-todoText').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(300)
    dictation(pg, "#dly-todoText", "치과 진료비 청구")
    check("일정표2.0: 할 일 칸에도 들어감", pg.input_value("#dly-todoText") == "치과 진료비 청구", pg.input_value("#dly-todoText"))
    stop_listening(pg)

    # (4) 취소 되돌리기
    pg.fill("#dly-todoText", "원래 내용")
    dictation(pg, "#dly-todoText", "지워질 말", keep=True)
    changed = pg.input_value("#dly-todoText")
    pg.click("#ywvBar .ywv-cancel")
    pg.wait_for_timeout(400)
    check("일정표2.0: 취소하면 원래 내용으로", changed == "원래 내용 지워질 말" and pg.input_value("#dly-todoText") == "원래 내용",
          (changed, pg.input_value("#dly-todoText")))

    # (5) 마이크 권한 거부 안내
    pg.evaluate("document.getElementById('dly-todoText').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(200)
    pg.evaluate("() => { window.__rec.started = 0; window.__rec.mode = 'error'; window.__rec.error = 'not-allowed'; }")
    box = pg.evaluate(JS_CHIP_FOR, "#dly-todoText")
    pg.mouse.click(box["x"], box["y"])
    pg.wait_for_timeout(320)
    t = pg.inner_text("#ywvToast") if pg.evaluate("() => document.getElementById('ywvToast').classList.contains('ywv-show')") else ""
    check("일정표2.0: 마이크 거부 안내 표시", "마이크" in t and "허용" in t, t)

    # (6) 음성 인식 없는 브라우저 안내
    pg.evaluate("() => { delete window.SpeechRecognition; delete window.webkitSpeechRecognition; }")
    pg.evaluate("document.getElementById('dly-todoText').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(200)
    box = pg.evaluate(JS_CHIP_FOR, "#dly-todoText")
    pg.mouse.click(box["x"], box["y"])
    pg.wait_for_timeout(250)
    t = pg.inner_text("#ywvToast")
    check("일정표2.0: 미지원 브라우저 안내", "음성 입력을 쓸 수 없습니다" in t, t)
    pg.screenshot(path=f"{shots}/schedule-toast.png")
    ctx.close()


def test_ledger(browser, shots):
    ctx, pg, errs = common_checks(browser, "/", "ledger", "YW고객관리대장")
    # 검색 칸 (type=search → 새 말로 바꿔 넣기)
    pg.fill("#search", "전에 찾던 말")
    # 지우기(✕) 버튼이 나타나면 🎤 가 그 왼쪽으로 자리를 옮깁니다 — 자리가 잡힌 뒤 누릅니다.
    pg.wait_for_timeout(300)
    dictation(pg, "#search", "김 사장")
    check("고객관리대장: 검색 칸에 말이 들어감", pg.input_value("#search") == "김 사장", pg.input_value("#search"))
    stop_listening(pg)

    # 고객 추가 폼
    pg.click("#btnAdd")
    pg.wait_for_timeout(600)
    pg.evaluate("document.getElementById('f_name').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(400)
    pg.screenshot(path=f"{shots}/ledger-form.png")

    dictation(pg, "#f_name", "김영수")
    check("고객관리대장: 이름 칸", pg.input_value("#f_name") == "김영수", pg.input_value("#f_name"))
    stop_listening(pg)

    pg.evaluate("document.getElementById('f_phone').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(300)
    dictation(pg, "#f_phone", "010-2345-6789")
    check("고객관리대장: 전화번호 칸", pg.input_value("#f_phone") == "010-2345-6789", pg.input_value("#f_phone"))
    stop_listening(pg)

    # 우편번호(숫자만 받는 칸, maxlength 5)
    pg.evaluate("document.getElementById('f_zip').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(300)
    dictation(pg, "#f_zip", "사팔공오팔")
    check("고객관리대장: 우편번호는 숫자만(사팔공오팔→48058)", pg.input_value("#f_zip") == "48058", pg.input_value("#f_zip"))
    stop_listening(pg)

    # 메모: 기존 글 뒤에 줄바꿈으로 이어 붙이기
    pg.evaluate("document.getElementById('f_memo').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(300)
    pg.fill("#f_memo", "첫 상담: 암보험 문의")
    pg.click("#f_memo")
    pg.evaluate("() => { const t = document.getElementById('f_memo'); t.setSelectionRange(t.value.length, t.value.length); }")
    dictation(pg, "#f_memo", "다음 주에 보장 분석표 전달")
    v = pg.input_value("#f_memo")
    check("고객관리대장: 메모는 기존 글 뒤에 줄바꿈으로 이어짐", v == "첫 상담: 암보험 문의\n다음 주에 보장 분석표 전달", repr(v))
    dictation(pg, "#f_memo", "가족력 확인 필요")
    v = pg.input_value("#f_memo")
    check("고객관리대장: 메모 두 번째 말도 이어짐", v.endswith("\n가족력 확인 필요") and v.count("\n") == 2, repr(v))
    stop_listening(pg)
    pg.screenshot(path=f"{shots}/ledger-memo.png")
    ctx.close()


def test_cashbook(browser, shots, path, label, prefix):
    ctx, pg, errs = common_checks(browser, path, prefix, label)
    pg.click("#btnAdd")
    pg.wait_for_timeout(700)
    pg.evaluate("document.getElementById('f_amount').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(400)
    pg.screenshot(path=f"{shots}/{prefix}-form.png")
    dictation(pg, "#f_amount", "삼만 오천 원")
    pg.wait_for_timeout(250)
    amt = pg.input_value("#f_amount")
    digits = "".join(ch for ch in amt if ch.isdigit())
    check(f"{label}: 금액 칸 숫자 처리(삼만 오천 원→35,000)", digits == "35000", amt)
    stop_listening(pg)

    pg.evaluate("document.getElementById('f_party').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(300)
    dictation(pg, "#f_party", "남해수산")
    check(f"{label}: 거래처 칸", pg.input_value("#f_party") == "남해수산", pg.input_value("#f_party"))
    stop_listening(pg)
    ctx.close()


def test_note(browser, shots):
    ctx, pg, errs = common_checks(browser, "/yongwoo-note/", "note", "YW노트")
    pg.click("#fab")
    pg.wait_for_timeout(700)
    pg.screenshot(path=f"{shots}/note-editor.png")

    dictation(pg, "#edTitle", "12월 둘째 주 할 일")
    check("YW노트: 제목 칸", pg.input_value("#edTitle") == "12월 둘째 주 할 일", pg.input_value("#edTitle"))
    stop_listening(pg)

    # 본문(메모장 본문 — contenteditable)
    pg.evaluate("document.getElementById('edBody').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(300)
    r = dictation(pg, "#edBody", "김장 재료 목록을 정리한다")
    body = pg.inner_text("#edBody")
    check("YW노트: 본문(메모장)에 말이 들어감", "김장 재료 목록을 정리한다" in body, repr(body[:80]))
    dictation(pg, "#edBody", "다음 주 화요일 시장 가기")
    body = pg.inner_text("#edBody")
    check("YW노트: 본문에 이어서 들어감", "다음 주 화요일 시장 가기" in body, repr(body[:120]))
    stop_listening(pg)
    pg.wait_for_timeout(400)
    pg.screenshot(path=f"{shots}/note-body.png")
    ctx.close()


def test_minutes(browser, shots):
    ctx, pg, errs = common_checks(browser, "/yw-minutes/", "minutes", "YW회의록")
    pg.click("#newBtn")
    pg.wait_for_timeout(700)
    pg.screenshot(path=f"{shots}/minutes-form.png")
    dictation(pg, "#f_title", "12월 운영위원회")
    check("YW회의록: 회의명 칸", pg.input_value("#f_title") == "12월 운영위원회", pg.input_value("#f_title"))
    stop_listening(pg)
    dictation(pg, "#f_attendees", "김영수, 이철호")
    check("YW회의록: 참석자 칸", "김영수" in pg.input_value("#f_attendees"), pg.input_value("#f_attendees"))
    stop_listening(pg)
    dictation(pg, "#f_count", "십이")
    check("YW회의록: 인원수는 숫자만(십이→12)", pg.input_value("#f_count") == "12", pg.input_value("#f_count"))
    stop_listening(pg)
    ctx.close()


def test_ga(browser, shots):
    ctx, pg, errs = common_checks(browser, "/yongwoo-ga-checklist/", "ga", "GA 업무 체크리스트")
    pg.evaluate("document.getElementById('routineInput').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(400)
    dictation(pg, "#routineInput", "주간 실적 정리")
    check("GA 체크리스트: 루틴 입력", pg.input_value("#routineInput") == "주간 실적 정리", pg.input_value("#routineInput"))
    stop_listening(pg)
    pg.evaluate("document.getElementById('todoInput').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(300)
    dictation(pg, "#todoInput", "갱신 고객 전화")
    check("GA 체크리스트: 할 일 입력", pg.input_value("#todoInput") == "갱신 고객 전화", pg.input_value("#todoInput"))
    stop_listening(pg)
    pg.screenshot(path=f"{shots}/ga-input.png")
    ctx.close()


def test_disease(browser, shots):
    ctx, pg, errs = common_checks(browser, "/yongwoo-disease/", "disease", "예외질환 검색기")
    before = pg.evaluate("() => document.body.innerText.length")
    dictation(pg, "#q", "대장용종")
    pg.wait_for_timeout(400)
    check("예외질환 검색기: 검색 칸", pg.input_value("#q") == "대장용종", pg.input_value("#q"))
    stop_listening(pg)
    pg.wait_for_timeout(300)
    txt = pg.inner_text("body")
    check("예외질환 검색기: 말한 병명으로 결과가 걸러짐", "대장용종" in txt, txt[:80])
    pg.screenshot(path=f"{shots}/disease-search.png")
    ctx.close()


def test_consult(browser, shots):
    ctx, pg, errs = common_checks(browser, "/yongwoo-consult/", "consult", "보험 상담 도우미")
    pg.evaluate("() => { const t = [...document.querySelectorAll('button')].find(b => b.textContent.includes('상담 요약')); if (t) t.click(); }")
    pg.wait_for_timeout(500)
    pg.evaluate("document.getElementById('memoInput').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(300)
    dictation(pg, "#memoInput", "다음 상담 때 보장 분석표를 챙긴다")
    v = pg.input_value("#memoInput")
    check("보험 상담 도우미: 상담 메모", "보장 분석표" in v, v)
    stop_listening(pg)
    pg.screenshot(path=f"{shots}/consult-memo.png")
    ctx.close()


def test_planner(browser, shots):
    ctx, pg, errs = common_checks(browser, "/yongwoo-planner/", "planner", "YW웹앱기획")
    pg.evaluate("() => { const t = document.getElementById('tabShelf'); if (t) t.click(); }")
    pg.wait_for_timeout(500)
    pg.evaluate("document.getElementById('shelfQ').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(300)
    dictation(pg, "#shelfQ", "트랭글")
    check("YW웹앱기획: 보관함 검색", pg.input_value("#shelfQ") == "트랭글", pg.input_value("#shelfQ"))
    stop_listening(pg)
    pg.evaluate("() => { const t = document.getElementById('tabPlan'); if (t) t.click(); }")
    pg.wait_for_timeout(400)
    pg.evaluate("() => { const t = document.getElementById('composeToggle'); if (t && t.getAttribute('aria-expanded') === 'false') t.click(); }")
    pg.wait_for_timeout(500)
    sel = pg.evaluate("""() => {
        const f = [...document.querySelectorAll('input[type=text],textarea')].filter(e => e.getBoundingClientRect().width > 60);
        return f.length ? (f[0].id ? '#' + f[0].id : null) : null;
    }""")
    if sel:
        pg.evaluate(f"document.querySelector('{sel}').scrollIntoView({{block:'center'}})")
        pg.wait_for_timeout(300)
        dictation(pg, sel, "겨울 농장 일지 앱")
        check("YW웹앱기획: 기획서 입력칸", pg.input_value(sel).endswith("겨울 농장 일지 앱"), pg.input_value(sel))
        stop_listening(pg)
    else:
        check("YW웹앱기획: 기획서 입력칸", False, "입력칸을 찾지 못함")
    pg.screenshot(path=f"{shots}/planner.png")
    ctx.close()


def test_route(browser, shots):
    ctx, pg, errs = common_checks(browser, "/yongwoo-route/", "route", "YW트랭글")
    pg.evaluate("() => document.getElementById('btnSettings').click()")
    pg.wait_for_timeout(600)
    sel = "#setVKey" if pg.evaluate("() => !!document.getElementById('setVKey')") else None
    if sel:
        pg.evaluate(f"document.querySelector('{sel}').scrollIntoView({{block:'center'}})")
        pg.wait_for_timeout(700)
        box = pg.evaluate(JS_CHIP_FOR, sel)
        check("YW트랭글: 설정 입력칸에 🎤 표시", isinstance(box, dict) and "x" in box, box)
        hint = pg.evaluate("""() => { const e = document.getElementById('setVKey');
            return [e.getAttribute('lang'), e.getAttribute('inputmode')]; }""")
        check("YW트랭글: 설정 칸에 한글 힌트", hint == ["ko", "text"], hint)
        # 설정 시트가 휴대폰 화면보다 넓게 그려지는 앱(기존 배치)이라 화면 밖 좌표는
        # 시험 환경에서 누를 수 없다. 같은 동작을 공개 API 로 확인한다.
        ok = pg.evaluate("() => { const el = document.getElementById('setVKey'); window.__rec.text = '설정 확인'; window.__rec.started = 0; return window.YWVoice.start(el); }")
        pg.wait_for_timeout(320)
        check("YW트랭글: 설정 입력칸에 말이 들어감", bool(ok) and "설정 확인" in pg.input_value(sel), (ok, pg.input_value(sel)))
        pg.evaluate("() => window.YWVoice.stop()")

    else:
        check("YW트랭글: 설정 입력칸", False, "입력칸을 찾지 못함")
    pg.screenshot(path=f"{shots}/route.png")
    ctx.close()


def test_transfer(browser, shots):
    ctx, pg, errs = new_page(browser)
    pg.goto(BASE + "/yongwoo-transfer/", wait_until="load")
    pg.wait_for_timeout(1300)
    check("YW 전송함: 공통 모듈 로드", pg.evaluate("() => !!window.YWVoice"), "")
    check("YW 전송함: 글자 입력칸 없음 → 🎤 없음", pg.evaluate("() => document.querySelectorAll('.ywv-chip').length") == 0,
          pg.evaluate("() => document.querySelectorAll('.ywv-chip').length"))
    # 나중에 생기는 입력칸에도 자동으로 붙는지 (MutationObserver) — 화면에 없는 칸을 잠깐 넣어 확인
    pg.evaluate("""() => {
        const d = document.createElement('div');
        d.id = 'ywvTestBox'; d.style.cssText = 'position:fixed;left:20px;top:120px;width:300px;z-index:5';
        d.innerHTML = '<input id="ywvTestField" type="text" placeholder="잠깐 확인용" style="width:100%;height:48px">';
        document.body.appendChild(d);
    }""")
    pg.wait_for_timeout(600)
    box = pg.evaluate(JS_CHIP_FOR, "#ywvTestField")
    check("YW 전송함: 나중에 생긴 칸에도 🎤 자동 표시", isinstance(box, dict) and "x" in box, box)
    hint = pg.evaluate("""() => { const e = document.getElementById('ywvTestField');
        return [e.getAttribute('lang'), e.getAttribute('inputmode')]; }""")
    check("YW 전송함: 나중에 생긴 칸에 한글 힌트(lang·inputmode)", hint == ["ko", "text"], hint)
    if isinstance(box, dict) and "x" in box:
        pg.evaluate("() => { window.__rec.started = 0; window.__rec.text = '새 전송함 칸'; }")
        pg.mouse.click(box["x"], box["y"])
        pg.wait_for_timeout(260)
        check("YW 전송함: 나중에 생긴 칸에 글이 들어감", pg.input_value("#ywvTestField") == "새 전송함 칸", pg.input_value("#ywvTestField"))
        stop_listening(pg)
    pg.evaluate("() => document.getElementById('ywvTestBox').remove()")
    pg.wait_for_timeout(300)
    pg.screenshot(path=f"{shots}/transfer.png")
    ctx.close()


# ══════════════════════════════════════════════════════════════════
# 3) 옵션 · 숫자 처리 · PC 화면
# ══════════════════════════════════════════════════════════════════
def test_options(browser, shots):
    ctx, pg, errs = new_page(browser)
    pg.goto(BASE + "/yongwoo-ga-checklist/", wait_until="load")
    pg.wait_for_timeout(1200)
    # data-voice="off"
    pg.evaluate("""() => {
        const d = document.createElement('div');
        d.innerHTML = '<input id="offField" type="text" data-voice="off" style="width:300px;height:44px;margin:8px">'
                    + '<div data-voice="off"><input id="offField2" type="text" style="width:300px;height:44px;margin:8px"></div>'
                    + '<input id="numberField" type="number" style="width:200px;height:44px;margin:8px">';
        document.body.insertBefore(d, document.body.firstChild);
    }""")
    pg.wait_for_timeout(700)
    off = pg.evaluate("""() => {
        const chips = [...document.querySelectorAll('.ywv-chip')].filter(c => !c.hidden);
        function near(id) {
            const el = document.getElementById(id); const r = el.getBoundingClientRect();
            return chips.some(c => { const q = c.getBoundingClientRect();
                return Math.abs((q.y + q.height/2) - (r.top + 22)) < 26 && Math.abs((q.x + q.width/2) - (r.right - 15)) < 40; });
        }
        return { off: near('offField'), off2: near('offField2'), num: near('numberField') };
    }""")
    check("옵션: data-voice=\"off\" 칸은 제외", not off["off"], off)
    check("옵션: 상자에 data-voice=\"off\"면 안쪽도 제외", not off["off2"], off)
    check("옵션: 숫자 칸에도 🎤 표시", off["num"], off)

    # data-lang="en" 칸은 한글 힌트 제외
    pg.evaluate("""() => {
        const d = document.createElement('div');
        d.innerHTML = '<input id="enField" type="text" data-lang="en" style="width:300px;height:44px;margin:8px">';
        document.body.insertBefore(d, document.body.firstChild);
    }""")
    pg.wait_for_timeout(600)
    en = pg.evaluate("""() => { const e = document.getElementById('enField');
        return {lang: e.getAttribute('lang'), im: e.getAttribute('inputmode')}; }""")
    check("옵션: data-lang=\"en\" 칸은 한글 힌트 제외", en["lang"] is None and en["im"] is None, en)

    # 숫자 말 → 숫자만
    pg.evaluate("document.getElementById('numberField').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(300)
    cases = [("이천육", "2006"), ("삼만오천", "35000"), ("십오", "15"), ("3천5백", "3500"), ("12", "12")]
    okall, detail = True, []
    for said, want in cases:
        pg.fill("#numberField", "")
        dictation(pg, "#numberField", said)
        got = pg.input_value("#numberField")
        detail.append((said, got))
        if got != want:
            okall = False
        stop_listening(pg)
    check("옵션: 숫자 칸은 숫자만(한국어 수사 포함)", okall, detail)

    # 말이 끊겨도 이어 듣기(자동 재시작)
    pg.evaluate("document.getElementById('offField').scrollIntoView({block:'center'})")
    ctx.close()


def test_pc(browser, shots):
    ctx, pg, errs = new_page(browser, 1280, 900)
    pg.goto(BASE + "/yongwoo-schedule/", wait_until="load")
    pg.wait_for_timeout(1500)
    pg.evaluate("document.getElementById('dly-evText').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(600)
    dictation(pg, "#dly-evText", "PC에서 말로 넣은 일정")
    check("PC: 일정표2.0 🎤 동작", pg.input_value("#dly-evText") == "PC에서 말로 넣은 일정", pg.input_value("#dly-evText"))
    stop_listening(pg)
    pg.screenshot(path=f"{shots}/pc-schedule.png", full_page=False)
    pg.goto(BASE + "/", wait_until="load")
    pg.wait_for_timeout(1400)
    pg.evaluate("() => { const t = document.getElementById('btnAddTop'); const b = (t && t.offsetParent) ? t : document.getElementById('btnAdd'); b.click(); }")
    pg.wait_for_timeout(700)
    pg.evaluate("document.getElementById('f_name').scrollIntoView({block:'center'})")
    pg.wait_for_timeout(400)
    dictation(pg, "#f_name", "박정호")
    check("PC: 고객관리대장 🎤 동작", pg.input_value("#f_name") == "박정호", pg.input_value("#f_name"))
    stop_listening(pg)
    pg.screenshot(path=f"{shots}/pc-ledger.png")
    ctx.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--shots", default=os.path.join(os.getcwd(), "artifacts", "yw-voice-input"))
    args = ap.parse_args()
    os.makedirs(args.shots, exist_ok=True)
    srv = serve(os.path.abspath(args.root))
    t0 = time.time()
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        test_schedule(browser, args.shots)
        test_ledger(browser, args.shots)
        test_cashbook(browser, args.shots, "/yongwoo-cashbook/", "YW입출금관리대장", "cashbook")
        test_cashbook(browser, args.shots, "/seolcheon-cashbook/", "재부설천면향우회 입출금관리", "seolcheon")
        test_note(browser, args.shots)
        test_minutes(browser, args.shots)
        test_planner(browser, args.shots)
        test_consult(browser, args.shots)
        test_disease(browser, args.shots)
        test_ga(browser, args.shots)
        test_route(browser, args.shots)
        test_transfer(browser, args.shots)
        test_options(browser, args.shots)
        test_pc(browser, args.shots)
        browser.close()

    print("\n%s" % ("─" * 60))
    print(f"통과 {len(PASS)} · 실패 {len(FAIL)}  ({time.time() - t0:.1f}초)")
    if FAIL:
        print("실패 목록:")
        for n, d in FAIL:
            print(" -", n, "→", str(d)[:300])
    srv.shutdown()
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
