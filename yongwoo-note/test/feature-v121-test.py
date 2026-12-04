"""
YW노트 v1.2.1 신규 기능 자동 검증 (Playwright + 로컬 HTTP 서버, 모바일 412x915)
- 공구줄에 취소선(S) 버튼: 밑줄 바로 옆 배치, 제목·aria-label, 가로 스크롤, 첫 화면에 B/I/U/S 보임
- 취소선 적용·한 번 더 눌러 해제, 커서만 두고 눌러 이어 적기
- 굵게·기울임·밑줄·취소선의 켜짐 상태(.on · aria-pressed)가 커서·선택 위치에 따라 바뀜
- 저장 후 다시 열기·새로고침 후에도 본문 서식과 버튼 상태 유지
- cleanBody·sanitizeHTML 이 <b>/<u>/<s>/<strike>/style 서식을 보존
- 인쇄 미리보기에서 취소선이 그대로 보임, 콘솔 오류 0건
실행: python3 apps/yongwoo-note/test/feature-v121-test.py
"""
import socketserver
import threading
from http.server import SimpleHTTPRequestHandler
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PORT = 8817
BASE = f"http://127.0.0.1:{PORT}"
ART = ROOT / ".test-artifacts"
ART.mkdir(exist_ok=True)

results = []
errors = []


def check(name, cond, detail=""):
    ok = bool(cond)
    results.append((ok, name, detail))
    if not ok:
        errors.append(f"{name} :: {detail}")
    print(("  ✅ " if ok else "  ❌ ") + name + (f" — {detail}" if detail else ""))


class QuietHandler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT), **kw)

    def log_message(self, *a):
        pass


def serve():
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), QuietHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


# 글자 선택(사용자가 손가락으로 선택한 것과 같은 범위) / 커서 두기
SELECT_TEXT = """(needle) => {
  const body = document.querySelector('#edBody');
  body.focus();
  const w = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = w.nextNode())) {
    const i = n.textContent.indexOf(needle);
    if (i >= 0) {
      const r = document.createRange();
      r.setStart(n, i); r.setEnd(n, i + needle.length);
      const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
      return n.parentNode.nodeName + ':' + n.textContent;
    }
  }
  return '';
}"""

CARET_AT = """(needle) => {
  const body = document.querySelector('#edBody');
  body.focus();
  const w = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = w.nextNode())) {
    const i = n.textContent.indexOf(needle);
    if (i >= 0) {
      const r = document.createRange();
      r.setStart(n, i + needle.length); r.collapse(true);
      const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
      return n.parentNode.nodeName + ':' + n.textContent;
    }
  }
  return '';
}"""

# 본문에서 그 글자를 담은 요소의 실제(text-decoration) 상태
DECO = """(needle) => {
  const body = document.querySelector('#edBody');
  const out = [];
  body.querySelectorAll('*').forEach(el => {
    if (el.children.length === 0 && el.textContent.indexOf(needle) >= 0) {
      const cs = getComputedStyle(el);
      out.push({tag: el.tagName, deco: cs.textDecorationLine, weight: cs.fontWeight});
    }
  });
  return out;
}"""

TOOL_STATE = """() => ['tbBold','tbItalic','tbUnder','tbStrike'].reduce((o, id) => {
  const el = document.getElementById(id);
  o[id] = {on: el.classList.contains('on'), pressed: el.getAttribute('aria-pressed')};
  return o;
}, {})"""


def deco_has(page, needle, want):
    for row in page.evaluate(DECO, needle):
        if want in (row["deco"] or ""):
            return True
    return False


def main():
    httpd = serve()
    console = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(
            viewport={"width": 412, "height": 915},
            device_scale_factor=2,
            has_touch=True,
            locale="ko-KR",
            timezone_id="Asia/Seoul",
        )
        page = ctx.new_page()
        page.on("console", lambda m: console.append((m.type, m.text)))
        page.on("pageerror", lambda e: console.append(("pageerror", str(e))))
        page.on("response", lambda r: console.append(("http" + str(r.status), r.url)) if r.status >= 400 else None)

        page.goto(f"{BASE}/index.html", wait_until="load")
        page.wait_for_timeout(600)

        print("\n[1] 버전 · 캐시")
        check("APP_VERSION 1.2.1", page.evaluate("APP_VERSION") == "1.2.1", page.evaluate("APP_VERSION"))
        check("서비스 워커 캐시 v1.2.1-r2",
              page.evaluate("fetch('./sw.js').then(r=>r.text()).then(t=>t.indexOf('yongwoo-note-v1.2.1-r4')>=0)"))
        page.evaluate("openAbout()")
        page.wait_for_timeout(350)
        check("앱 정보에 v1.2.1", "v1.2.1" in page.locator("#sheetBody").inner_text(),
              page.locator("#sheetBody").inner_text()[:60])
        page.click("#sheetClose")
        page.wait_for_timeout(300)

        print("\n[2] 공구줄 — 취소선 버튼 배치")
        check("취소선 버튼 있음", page.locator("#edTools #tbStrike").count() == 1)
        order = page.evaluate("Array.from(document.querySelectorAll('#edTools .tbtn')).map(b=>b.id).slice(0,5)")
        check("첫 다섯: B·I·U·S·형광펜", order == ["tbBold", "tbItalic", "tbUnder", "tbStrike", "tbHl"], str(order))
        check("밑줄 바로 옆", page.evaluate(
            "document.getElementById('tbUnder').nextElementSibling.id") == "tbStrike")
        check("취소선 버튼 모양 <s>S</s>", page.evaluate(
            "document.getElementById('tbStrike').innerHTML.replace(/\\s/g,'')") == "<s>S</s>",
            page.evaluate("document.getElementById('tbStrike').innerHTML"))
        check("이름표·설명·눌림 표시", page.get_attribute("#tbStrike", "aria-label") == "취소선" and
              page.get_attribute("#tbStrike", "title") == "취소선" and
              page.get_attribute("#tbStrike", "aria-pressed") == "false")
        check("공구줄 가로 스크롤", page.evaluate("getComputedStyle(document.getElementById('edTools')).overflowX") == "auto")
        style_on = page.evaluate("""() => {
            const el = document.getElementById('tbStrike');
            el.classList.add('on');
            const cs = getComputedStyle(el);
            const out = {bg: cs.backgroundColor, color: cs.color,
                         border: parseFloat(cs.borderTopWidth), borderColor: cs.borderTopColor};
            el.classList.remove('on');
            return out;
        }""")
        check("켜짐 스타일이 배경·테두리·글자색으로 구분됨",
              style_on["bg"] == "rgb(244, 236, 255)" and style_on["color"] == "rgb(109, 40, 217)" and
              style_on["border"] >= 1 and style_on["borderColor"] == "rgb(227, 211, 250)", str(style_on))

        print("\n[3] 취소선 적용 · 한 번 더 누르면 해제")
        page.evaluate("newNote()")
        page.wait_for_timeout(450)
        page.fill("#edTitle", "서식 확인 노트")
        page.click("#edBody")
        page.wait_for_timeout(200)
        page.evaluate("document.getElementById('edTools').scrollLeft = 0")
        page.wait_for_timeout(200)
        boxes = page.evaluate("""() => ['tbBold','tbItalic','tbUnder','tbStrike'].map(id => {
            const r = document.getElementById(id).getBoundingClientRect();
            return {id, x: r.x, right: r.right, w: r.width, h: r.height};
        })""")
        check("412 화면에서 B·I·U·S 가 스크롤 없이 모두 보임",
              all(b["w"] > 0 and b["x"] >= 0 and b["right"] <= 412 for b in boxes),
              str([(b["id"], round(b["x"]), round(b["right"])) for b in boxes]))
        check("공구줄이 화면보다 길면 가로로 밀린다",
              page.evaluate("(() => { const t = document.getElementById('edTools'); return t.scrollWidth >= t.clientWidth; })()"),
              str(page.evaluate("(() => { const t = document.getElementById('edTools'); return [t.scrollWidth, t.clientWidth]; })()")))
        page.keyboard.type("보통줄", delay=20)
        page.keyboard.press("Enter")
        page.keyboard.type("취소선글", delay=20)
        page.keyboard.press("Enter")
        page.keyboard.type("밑줄글", delay=20)
        page.keyboard.press("Enter")
        page.keyboard.type("굵은글", delay=20)
        page.wait_for_timeout(250)
        page.evaluate(SELECT_TEXT, "취소선글")
        page.wait_for_timeout(250)
        page.click("#tbStrike")
        page.wait_for_timeout(300)
        check("선택한 글자에 취소선", deco_has(page, "취소선글", "line-through"), str(page.evaluate(DECO, "취소선글")))
        check("다른 줄은 그대로", not deco_has(page, "보통줄", "line-through"), str(page.evaluate(DECO, "보통줄")))
        st = page.evaluate(TOOL_STATE)
        check("취소선 버튼이 켜짐 표시", st["tbStrike"]["on"] and st["tbStrike"]["pressed"] == "true", str(st["tbStrike"]))
        check("다른 서식 버튼은 꺼짐", not st["tbBold"]["on"] and not st["tbUnder"]["on"] and not st["tbItalic"]["on"], str(st))

        page.click("#tbStrike")
        page.wait_for_timeout(300)
        check("한 번 더 누르면 취소선 해제", not deco_has(page, "취소선글", "line-through"),
              str(page.evaluate(DECO, "취소선글")))
        check("해제하면 버튼도 꺼짐", not page.evaluate("document.getElementById('tbStrike').classList.contains('on')"))

        page.evaluate(CARET_AT, "보통줄")
        page.wait_for_timeout(200)
        page.click("#tbStrike")
        page.wait_for_timeout(250)
        check("커서만 두고 눌러도 켜짐", page.evaluate("document.getElementById('tbStrike').classList.contains('on')"))
        page.keyboard.type("이어적음", delay=20)
        page.wait_for_timeout(300)
        check("이어 적은 글자도 취소선", deco_has(page, "이어적음", "line-through"),
              str(page.evaluate(DECO, "이어적음")))
        page.click("#tbStrike")
        page.wait_for_timeout(250)
        check("다시 누르면 이어 적기도 보통 글자", not page.evaluate("document.getElementById('tbStrike').classList.contains('on')"))

        print("\n[4] 굵게 · 밑줄 — 적용과 켜짐 표시")
        page.evaluate(SELECT_TEXT, "밑줄글")
        page.wait_for_timeout(250)
        page.click("#tbUnder")
        page.wait_for_timeout(300)
        check("밑줄 적용", deco_has(page, "밑줄글", "underline"), str(page.evaluate(DECO, "밑줄글")))
        st = page.evaluate(TOOL_STATE)
        check("밑줄 버튼 켜짐", st["tbUnder"]["on"] and st["tbUnder"]["pressed"] == "true", str(st["tbUnder"]))
        check("굵게·취소선 버튼은 꺼짐", not st["tbBold"]["on"] and not st["tbStrike"]["on"], str(st))

        page.evaluate(SELECT_TEXT, "굵은글")
        page.wait_for_timeout(250)
        page.click("#tbBold")
        page.wait_for_timeout(300)
        weights = [r["weight"] for r in page.evaluate(DECO, "굵은글")]
        check("굵게 적용", any(w in ("700", "800", "900", "bold", "bolder") for w in weights), str(weights))
        st = page.evaluate(TOOL_STATE)
        check("굵게 버튼 켜짐", st["tbBold"]["on"] and st["tbBold"]["pressed"] == "true", str(st["tbBold"]))
        check("밑줄 버튼은 꺼짐(다른 글자)", not st["tbUnder"]["on"], str(st))

        print("\n[5] 커서를 옮기면 켜짐 표시가 따라 바뀐다")
        page.evaluate(CARET_AT, "굵은글")
        page.wait_for_timeout(250)
        st = page.evaluate(TOOL_STATE)
        check("굵은 글자 안 → 굵게 켜짐", st["tbBold"]["on"], str(st["tbBold"]))
        page.evaluate(CARET_AT, "보통줄")
        page.wait_for_timeout(250)
        st = page.evaluate(TOOL_STATE)
        check("보통 글자로 옮기면 모두 꺼짐",
              not st["tbBold"]["on"] and not st["tbItalic"]["on"] and not st["tbUnder"]["on"] and not st["tbStrike"]["on"],
              str(st))
        page.evaluate(CARET_AT, "밑줄글")
        page.wait_for_timeout(250)
        check("밑줄 글자 안 → 밑줄 켜짐", page.evaluate("document.getElementById('tbUnder').classList.contains('on')"))
        page.evaluate(SELECT_TEXT, "밑줄글")
        page.wait_for_timeout(250)
        check("선택만 해도 상태 표시", page.evaluate("document.getElementById('tbUnder').classList.contains('on')"))

        print("\n[6] 굵게·밑줄·취소선을 함께")
        page.evaluate(SELECT_TEXT, "굵은글")
        page.wait_for_timeout(200)
        page.click("#tbStrike")
        page.wait_for_timeout(250)
        st = page.evaluate(TOOL_STATE)
        check("한 글자에 굵게+취소선 동시 표시", st["tbBold"]["on"] and st["tbStrike"]["on"], str(st))
        check("본문에 두 서식 모두", deco_has(page, "굵은글", "line-through") and
              any(r["weight"] in ("700", "800", "900", "bold", "bolder") for r in page.evaluate(DECO, "굵은글")),
              str(page.evaluate(DECO, "굵은글")))

        print("\n[7] 저장 후 다시 열어도 그대로")
        page.wait_for_timeout(1300)
        body = page.evaluate("(S.notes.find(n=>n.id===S.ed.id)||{}).body||''")
        check("저장된 본문에 취소선", "line-through" in body or "<s>" in body or "<strike>" in body, body[:160])
        check("저장된 본문에 밑줄·굵게", ("underline" in body or "<u>" in body) and
              ("font-weight" in body or "<b>" in body or "<strong>" in body), body[:160])
        note_id = page.evaluate("S.ed && S.ed.id")
        page.click("#edSave")
        page.wait_for_timeout(700)
        page.click("#edBack")
        page.wait_for_timeout(800)
        page.evaluate("openEditor(noteById('%s'), false)" % note_id)
        page.wait_for_timeout(600)
        check("다시 열어도 취소선", deco_has(page, "굵은글", "line-through"), str(page.evaluate(DECO, "굵은글")))
        page.evaluate(CARET_AT, "굵은글")
        page.wait_for_timeout(250)
        st = page.evaluate(TOOL_STATE)
        check("다시 열어도 버튼 상태 표시", st["tbBold"]["on"] and st["tbStrike"]["on"], str(st))
        page.wait_for_timeout(400)
        page.screenshot(path=str(ART / "v121-toolbar-on.png"))
        page.click("#edBack")
        page.wait_for_timeout(700)

        page.reload(wait_until="load")
        page.wait_for_timeout(900)
        page.evaluate("openEditor(S.notes.find(n=>n.title==='서식 확인 노트'), false)")
        page.wait_for_timeout(600)
        check("새로고침 뒤에도 취소선", deco_has(page, "굵은글", "line-through"), str(page.evaluate(DECO, "굵은글")))
        check("새로고침 뒤에도 밑줄", deco_has(page, "밑줄글", "underline"), str(page.evaluate(DECO, "밑줄글")))

        print("\n[8] 저장 정리(cleanBody)·정화(sanitizeHTML)가 서식을 지우지 않는다")
        cleaned = page.evaluate("""() => cleanBody('<div><b>굵게</b> <strong>굵게2</strong> <u>밑줄</u> <s>취소</s> ' +
            '<strike>취소2</strike> <span style="text-decoration: line-through">CSS취소</span> ' +
            '<span style="font-weight: bold">CSS굵게</span> <span style="text-decoration: underline">CSS밑줄</span></div>')""")
        base = cleaned.replace(" ", "")
        for token, label in [("<b>", "<b>"), ("<strong>", "<strong>"), ("<u>", "<u>"), ("<s>", "<s>"),
                             ("<strike>", "<strike>"), ("line-through", "line-through 스타일"),
                             ("font-weight", "font-weight 스타일"), ("underline", "underline 스타일")]:
            check(f"보존: {label}", token in base, cleaned[:180])
        evil = page.evaluate("""() => sanitizeHTML('<div><span onclick="x()" style="text-decoration: line-through">글</span>' +
            '<a href="javascript:alert(1)">링크</a><script>alert(1)</script><style>body{}</style></div>')""")
        check("위험한 속성·태그는 그대로 걸러짐",
              "onclick" not in evil and "javascript:" not in evil and "<script" not in evil and "<style" not in evil, evil)
        check("서식 스타일은 남음", "line-through" in evil, evil)

        print("\n[9] 인쇄 미리보기에도 취소선")
        page.evaluate("openPrint([noteById('%s')])" % note_id)
        page.wait_for_timeout(800)
        phtml = page.evaluate("document.getElementById('previewPaper').innerHTML")
        check("미리보기에 취소선 표시", "line-through" in phtml or "<s>" in phtml or "<strike>" in phtml, phtml[:160])
        printed = page.evaluate("""() => {
            const out = [];
            document.querySelectorAll('#previewPaper .pn-body *').forEach(el => {
              if (el.children.length === 0 && el.textContent.indexOf('굵은글') >= 0) {
                out.push(getComputedStyle(el).textDecorationLine);
              }
            });
            return out;
          }""")
        check("미리보기에서 실제로 줄이 그어짐", any("line-through" in (d or "") for d in printed), str(printed))
        page.screenshot(path=str(ART / "v121-print.png"))
        page.click("#printClose")
        page.wait_for_timeout(400)

        print("\n[10] 기존 서식·기능 무영향")
        page.click("#edBody")
        page.wait_for_timeout(200)
        page.keyboard.press("Control+End")
        page.keyboard.press("Enter")
        page.evaluate("execFmt('hiliteColor', '#ffe066')")
        page.keyboard.type("형광글", delay=20)
        page.wait_for_timeout(300)
        check("형광펜 그대로 동작", page.evaluate(
            "!!document.querySelector('#edBody span[style*=\"background-color\"]')"),
            page.evaluate("document.getElementById('edBody').innerHTML")[:160])
        check("글자 크기 시트 그대로", page.evaluate("(openSizePick(), true)") and
              page.locator("[data-size]").count() == 4)
        page.evaluate("closeSheet()")
        page.wait_for_timeout(250)

        errs = [m for m in console if m[0] in ("error", "pageerror")]
        check("콘솔 오류 0건", len(errs) == 0, str(errs[:4]))
        missing = [m[1] for m in console if m[0].startswith("http")]
        check("404 없음", len(missing) == 0, str(missing[:4]))

        page.screenshot(path=str(ART / "v121-editor.png"))
        ctx.close()
        browser.close()
    httpd.shutdown()

    print("\n" + "=" * 60)
    ok_n = sum(1 for r in results if r[0])
    print(f"결과: {ok_n}/{len(results)} 통과")
    if errors:
        print("실패 항목:")
        for e in errors:
            print("  -", e)
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
