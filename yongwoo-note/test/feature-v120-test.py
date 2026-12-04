"""
YW노트 v1.2.0 신규 기능 자동 검증 (Playwright + 로컬 HTTP 서버, 모바일 412x915)
- 폴더 관리: 모든 폴더(기본 4개 + 사용자 폴더) 표시, 노트 개수, '개인' = 기본 폴더 뱃지
- 폴더 이름 수정: 수정 버튼 → 입력창 → Enter 저장, 칩·관리 목록·저장소 반영, updatedAt 갱신
- 유효성: 빈 이름, 16자 제한, 중복 이름, 취소(Esc·취소 버튼)
- 폴더 삭제: 확인 창 문구, 노트가 '개인' 폴더로 자동 이동, 보던 폴더면 개인으로 화면 전환,
             편집 중이던 노트도 개인으로 안전 전환, '개인' 폴더 삭제 차단
- 폴더 칩 0.5초 길게 누르기·오른쪽 클릭 메뉴(이름 수정·삭제, 개인은 수정만)
- 새로고침 후 유지, 버전·캐시(1.2.1), 콘솔 오류 0건
실행: python3 apps/yongwoo-note/test/feature-v120-test.py
"""
import socketserver
import threading
from http.server import SimpleHTTPRequestHandler
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PORT = 8816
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


SEED = """async () => {
  const now = Date.now();
  const mk = (id, title, f) => ({id, title, body: '<div>본문 ' + title + '</div>', folderId: f,
    tags: [], pinned: false, starred: false, style: 'white',
    createdAt: now, updatedAt: now, deletedAt: 0, sample: false});
  const arr = [mk('t1', '업무 노트', 'f-work'), mk('t2', '고객 노트', 'f-cust'),
               mk('t3', '농장 노트', 'f-farm'), mk('t4', '개인 노트', 'f-me')];
  for (const n of arr) await dbPut('notes', n);
  return arr.length;
}"""


def add_note_in_folder(page, nid, title, folder):
    page.evaluate(
        """(o) => {
      const n = {id: o.id, title: o.title, body: '<div>본문</div>', folderId: o.folder,
        tags: [], pinned: false, starred: false, style: 'white',
        createdAt: Date.now(), updatedAt: Date.now(), deletedAt: 0, sample: false};
      S.notes.push(n); return dbPut('notes', n);
    }""",
        {"id": nid, "title": title, "folder": folder},
    )


def long_press(page, selector, ms=700):
    page.evaluate(
        "(sel) => { const el = document.querySelector(sel); if (el && el.scrollIntoView) el.scrollIntoView({block: 'nearest', inline: 'center'}); }",
        selector,
    )
    page.wait_for_timeout(250)
    box = page.locator(selector).first.bounding_box()
    assert box, selector
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    if not (0 <= x <= 412 and 0 <= y <= 915):
        raise AssertionError(f"{selector} 화면 밖 ({x:.0f},{y:.0f})")
    page.mouse.move(x, y)
    page.mouse.down()
    page.wait_for_timeout(ms)
    page.mouse.up()
    page.wait_for_timeout(350)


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

        page.goto(f"{BASE}/index.html", wait_until="load")
        page.wait_for_timeout(500)
        page.evaluate(SEED)
        page.reload(wait_until="load")
        page.wait_for_timeout(800)

        print("\n[1] 버전 · 캐시")
        check("APP_VERSION 1.2.1", page.evaluate("APP_VERSION") == "1.2.1", page.evaluate("APP_VERSION"))
        check("서비스 워커 캐시 v1.2.1-r2",
              page.evaluate("fetch('./sw.js').then(r=>r.text()).then(t=>t.indexOf('yongwoo-note-v1.2.1-r4')>=0)"))
        page.evaluate("openAbout()")
        page.wait_for_timeout(300)
        check("앱 정보에 v1.2.1", "v1.2.1" in page.locator("#sheetBody").inner_text(), page.locator("#sheetBody").inner_text()[:60])
        page.click("#sheetClose")
        page.wait_for_timeout(300)
        check("노트 4개 준비", page.locator("#noteList .card-note").count() == 4, str(page.locator("#noteList .card-note").count()))

        print("\n[2] 폴더 관리 — 모든 폴더가 노트 개수와 함께 나온다")
        page.click("#btnMenu")
        page.wait_for_timeout(300)
        check("메뉴 설명에 이름 수정 포함", "이름 수정" in page.locator("[data-m='folders']").inner_text(),
              page.locator("[data-m='folders']").inner_text())
        page.click("[data-m='folders']")
        page.wait_for_timeout(450)
        check("폴더 관리 시트", page.locator("#sheetTitle").inner_text() == "폴더 관리")
        check("새 폴더 이름 입력칸이 넓게 보임", page.evaluate("document.getElementById('newFolderName').getBoundingClientRect().width") > 120,
              str(page.evaluate("document.getElementById('newFolderName').getBoundingClientRect().width")))
        rows = page.locator("#sheetBody .sheet-row[data-frow]")
        check("모든 폴더 4개 표시", rows.count() == 4, str(rows.count()))
        txt = page.locator("#sheetBody").inner_text()
        check("기본 폴더 이름 모두 표시", all(n in txt for n in ["업무", "고객", "농장", "개인"]), txt[:120].replace("\n", " | "))
        work_row = page.locator("[data-frow='f-work']")
        check("폴더별 노트 개수 표시", "· 1개" in work_row.inner_text(), work_row.inner_text().replace("\n", " | "))
        me_row = page.locator("[data-frow='f-me']")
        check("‘개인’에 기본 폴더 뱃지", me_row.locator(".fld-badge").count() == 1 and "기본 폴더" in me_row.inner_text(),
              me_row.inner_text().replace("\n", " | "))
        check("‘개인’은 삭제 버튼 없음", page.locator("#sheetBody [data-delfolder='f-me']").count() == 0)
        check("다른 폴더에는 삭제 버튼", page.locator("#sheetBody [data-delfolder='f-work']").count() == 1)
        check("모든 폴더에 수정 버튼", page.locator("#sheetBody [data-renfolder]").count() == 4,
              str(page.locator("#sheetBody [data-renfolder]").count()))
        check("＋폴더 칩으로도 같은 관리 화면",
              page.evaluate("openFolderManage(); S.sheetKind") == "folder")

        print("\n[3] 폴더 이름 수정 — 업무 → 업무일지 (Enter 저장)")
        before_upd = page.evaluate("S.folders.find(f=>f.id==='f-work').updatedAt")
        page.click("[data-renfolder='f-work']")
        page.wait_for_timeout(350)
        check("이름 입력창 열림", page.locator("#renameFolderInput").count() == 1)
        check("지금 이름이 채워짐", page.input_value("#renameFolderInput") == "업무", page.input_value("#renameFolderInput"))
        check("16자 제한", page.get_attribute("#renameFolderInput", "maxlength") == "16")
        page.fill("#renameFolderInput", "업무일지")
        page.press("#renameFolderInput", "Enter")
        page.wait_for_timeout(600)
        check("폴더 이름 변경됨", page.evaluate("S.folders.find(f=>f.id==='f-work').name") == "업무일지",
              page.evaluate("S.folders.find(f=>f.id==='f-work').name"))
        check("수정 시각 갱신", page.evaluate("S.folders.find(f=>f.id==='f-work').updatedAt") > before_upd)
        check("노트는 그대로 그 폴더", page.evaluate("S.notes.find(n=>n.id==='t1').folderId") == "f-work")
        check("변경 토스트", "업무일지" in page.locator("#toast").inner_text() and "변경했습니다" in page.locator("#toast").inner_text(),
              page.locator("#toast").inner_text())
        chips = page.locator("#folderBar .fchip").all_inner_texts()
        check("폴더 칩 새 이름", "업무일지" in chips and "업무" not in chips, str(chips))
        check("관리 목록 유지(새 이름)", "업무일지" in page.locator("[data-frow='f-work']").inner_text())
        check("입력창 닫힘", page.locator("#renameFolderInput").count() == 0)

        print("\n[4] 이름 검사 — 빈 이름 · 중복 · 16자 · 취소")
        page.click("[data-renfolder='f-cust']")
        page.wait_for_timeout(300)
        page.fill("#renameFolderInput", "   ")
        page.press("#renameFolderInput", "Enter")
        page.wait_for_timeout(350)
        check("빈 이름 거부", "폴더 이름을 적어 주세요" in page.locator("#toast").inner_text(), page.locator("#toast").inner_text())
        check("빈 이름이면 이름 그대로", page.evaluate("S.folders.find(f=>f.id==='f-cust').name") == "고객")
        check("입력창 남아 있음", page.locator("#renameFolderInput").count() == 1)
        page.fill("#renameFolderInput", "업무일지")
        page.press("#renameFolderInput", "Enter")
        page.wait_for_timeout(350)
        check("중복 이름 거부", "같은 이름의 폴더가 있습니다" in page.locator("#toast").inner_text(), page.locator("#toast").inner_text())
        check("중복이면 이름 그대로", page.evaluate("S.folders.find(f=>f.id==='f-cust').name") == "고객")
        page.evaluate("renameFolder('f-cust', '가나다라마바사아자차카타파하가나다라')")
        page.wait_for_timeout(350)
        check("16자 초과 거부", "16자" in page.locator("#toast").inner_text(), page.locator("#toast").inner_text())
        check("16자 초과면 이름 그대로", page.evaluate("S.folders.find(f=>f.id==='f-cust').name") == "고객")
        page.fill("#renameFolderInput", "거래처")
        page.press("#renameFolderInput", "Escape")
        page.wait_for_timeout(350)
        check("Esc 로 취소", page.locator("#renameFolderInput").count() == 0 and
              page.evaluate("S.folders.find(f=>f.id==='f-cust').name") == "고객")
        page.click("[data-renfolder='f-cust']")
        page.wait_for_timeout(300)
        page.fill("#renameFolderInput", "거래처")
        page.click("[data-rencancel]")
        page.wait_for_timeout(350)
        check("취소 버튼", page.locator("#renameFolderInput").count() == 0 and
              page.evaluate("S.folders.find(f=>f.id==='f-cust').name") == "고객")
        page.click("#sheetClose")
        page.wait_for_timeout(300)

        print("\n[5] 폴더 삭제 — 노트는 ‘개인’ 폴더로 자동 이동")
        page.evaluate("addFolder('임시')")
        page.wait_for_timeout(500)
        tmp = page.evaluate("(S.folders.find(f=>f.name==='임시')||{}).id")
        check("임시 폴더 생성", bool(tmp), str(tmp))
        page.evaluate("moveNotesToFolder(['t3'], '%s')" % tmp)
        page.wait_for_timeout(500)
        add_note_in_folder(page, "t5", "임시 노트2", tmp)
        page.evaluate("renderAll()")
        page.wait_for_timeout(200)
        page.click(f"#folderBar [data-folder='{tmp}']")
        page.wait_for_timeout(350)
        check("삭제할 폴더로 화면 전환", page.evaluate("S.folder") == tmp)
        check("그 폴더에 노트 2개", page.locator("#noteList .card-note").count() == 2,
              str(page.locator("#noteList .card-note").count()))
        page.click("#folderBar [data-folder='__add']")
        page.wait_for_timeout(400)
        check("＋폴더에서도 임시 폴더가 목록에", page.locator(f"[data-frow='{tmp}']").count() == 1)
        check("임시 폴더 노트 개수 2개", "· 2개" in page.locator(f"[data-frow='{tmp}']").inner_text(),
              page.locator(f"[data-frow='{tmp}']").inner_text().replace("\n", " | "))
        page.click(f"[data-delfolder='{tmp}']")
        page.wait_for_timeout(400)
        ctext = page.locator("#confirmText").inner_text()
        check("삭제 확인 창", page.locator("#confirmModal").is_visible())
        check("확인 문구 — 폴더 삭제", "‘임시’ 폴더를 삭제할까요?" in ctext, ctext.replace("\n", " | "))
        check("확인 문구 — 노트 2개 개인 이동", "노트 2개는 ‘개인’ 폴더로 자동 이동됩니다." in ctext, ctext.replace("\n", " | "))
        page.click("#confirmNo")
        page.wait_for_timeout(350)
        check("취소하면 폴더 유지", page.evaluate("S.folders.some(f=>f.id==='%s')" % tmp))
        page.click(f"[data-delfolder='{tmp}']")
        page.wait_for_timeout(350)
        page.click("#confirmYes")
        page.wait_for_timeout(900)
        check("폴더 목록에서 사라짐", not page.evaluate("S.folders.some(f=>f.id==='%s')" % tmp))
        check("폴더 칩에서 사라짐", "임시" not in page.locator("#folderBar").inner_text())
        check("노트는 ‘개인’으로 이동", page.evaluate("S.notes.filter(n=>['t3','t5'].includes(n.id)).every(n=>n.folderId==='f-me')"))
        check("노트가 지워지지 않음", page.evaluate("S.notes.filter(n=>['t3','t5'].includes(n.id)).length") == 2)
        check("보던 폴더면 ‘개인’으로 화면 전환", page.evaluate("S.folder") == "f-me", page.evaluate("S.folder"))
        check("옮겨진 노트가 바로 보임", page.locator("#noteList .card-note").count() == 3,
              str(page.locator("#noteList .card-note").count()))
        check("삭제 토스트", "‘임시’ 폴더를 삭제했습니다" in page.locator("#toast").inner_text() and
              "노트 2개를 ‘개인’ 폴더로 이동했습니다" in page.locator("#toast").inner_text(),
              page.locator("#toast").inner_text())
        check("관리 시트 닫힘", page.locator("#sheetModal").is_hidden())

        print("\n[6] ‘개인’ 폴더는 지울 수 없다")
        page.evaluate("deleteFolder('f-me')")
        page.wait_for_timeout(400)
        check("삭제 차단 안내", "기본 폴더라 지울 수 없습니다" in page.locator("#toast").inner_text(), page.locator("#toast").inner_text())
        check("확인 창이 뜨지 않음", page.locator("#confirmModal").is_hidden())
        check("‘개인’ 폴더 그대로", page.evaluate("S.folders.some(f=>f.id==='f-me')"))
        page.evaluate("openFolderManage('main')")
        page.wait_for_timeout(350)
        check("관리 화면에도 삭제 버튼 없음", page.locator("#sheetBody [data-delfolder='f-me']").count() == 0)
        check("관리 화면에 수정 버튼은 있음", page.locator("#sheetBody [data-renfolder='f-me']").count() == 1)
        page.click("#sheetClose")
        page.wait_for_timeout(300)

        print("\n[7] 편집 중 폴더를 지우면 편집기도 ‘개인’으로")
        page.evaluate("addFolder('편집용')")
        page.wait_for_timeout(500)
        ef = page.evaluate("(S.folders.find(f=>f.name==='편집용')||{}).id")
        add_note_in_folder(page, "t6", "편집 중 노트", ef)
        page.evaluate("openEditor(noteById('t6'), false)")
        page.wait_for_timeout(400)
        check("편집기 폴더 표시", page.locator("#edFolderName").inner_text() == "편집용", page.locator("#edFolderName").inner_text())
        page.evaluate("deleteFolder('%s')" % ef)
        page.wait_for_timeout(350)
        check("편집 중 폴더 삭제 확인 창", page.locator("#confirmModal").is_visible())
        page.click("#confirmYes")
        page.wait_for_timeout(1200)
        check("편집기 폴더가 ‘개인’으로", page.evaluate("S.ed && S.ed.folderId") == "f-me", str(page.evaluate("S.ed && S.ed.folderId")))
        check("편집기 폴더 이름도 ‘개인’", page.locator("#edFolderName").inner_text() == "개인", page.locator("#edFolderName").inner_text())
        check("노트도 ‘개인’에 저장", page.evaluate("S.notes.find(n=>n.id==='t6').folderId") == "f-me")
        page.click("#edBack")
        page.wait_for_timeout(700)

        print("\n[8] 폴더 칩 길게 누르기 · 오른쪽 클릭")
        page.click("#folderBar [data-folder='all']")
        page.wait_for_timeout(300)
        before_folder = page.evaluate("S.folder")
        long_press(page, "#folderBar [data-folder='f-cust']", 700)
        check("길게 누르면 메뉴 열림", page.locator("#sheetModal").is_visible() and page.evaluate("S.sheetKind") == "folderctx",
              str(page.evaluate("S.sheetKind")))
        mtext = page.locator("#sheetBody").inner_text()
        check("메뉴에 폴더 이름·노트 개수", "고객" in mtext and "노트 1개" in mtext, mtext.replace("\n", " | "))
        check("메뉴에 ‘이름 수정’", page.locator("#sheetBody [data-renfolder='f-cust']").count() == 1)
        check("메뉴에 ‘폴더 삭제’", page.locator("#sheetBody [data-delfolder='f-cust']").count() == 1)
        check("길게 눌러도 폴더 전환은 안 됨", page.evaluate("S.folder") == before_folder, page.evaluate("S.folder"))
        page.click("[data-renfolder='f-cust']")
        page.wait_for_timeout(400)
        check("메뉴에서 이름 수정 → 관리 화면", page.locator("#renameFolderInput").count() == 1 and
              page.locator("#sheetTitle").inner_text() == "폴더 관리")
        page.fill("#renameFolderInput", "거래처")
        page.press("#renameFolderInput", "Enter")
        page.wait_for_timeout(600)
        check("메뉴에서 바꾼 이름 적용", page.evaluate("S.folders.find(f=>f.id==='f-cust').name") == "거래처" and
              "거래처" in page.locator("#folderBar").inner_text())
        page.click("#sheetClose")
        page.wait_for_timeout(300)

        long_press(page, "#folderBar [data-folder='f-me']", 700)
        check("‘개인’ 길게 누르면 메뉴", page.locator("#sheetModal").is_visible() and page.evaluate("S.sheetKind") == "folderctx")
        check("‘개인’ 메뉴에 삭제 없음", page.locator("#sheetBody [data-delfolder]").count() == 0)
        check("‘개인’ 메뉴에 수정만", page.locator("#sheetBody [data-renfolder='f-me']").count() == 1)
        check("‘개인’ 삭제 불가 안내", "지울 수 없습니다" in page.locator("#sheetBody").inner_text(),
              page.locator("#sheetBody").inner_text().replace("\n", " | "))
        page.click("#sheetClose")
        page.wait_for_timeout(350)

        page.locator("#folderBar [data-folder='f-farm']").dispatch_event("contextmenu")
        page.wait_for_timeout(350)
        check("오른쪽 클릭으로도 메뉴", page.locator("#sheetModal").is_visible() and page.evaluate("S.sheetKind") == "folderctx")
        page.click("#sheetClose")
        page.wait_for_timeout(350)

        page.click("#folderBar [data-folder='all']")
        page.wait_for_timeout(350)
        check("메뉴를 닫은 뒤 칩 누르기는 그대로", page.evaluate("S.folder") == "all" and page.locator("#sheetModal").is_hidden(),
              page.evaluate("S.folder"))

        print("\n[9] 글머리표 자동 잇기 — 체크리스트(☑) · 글머리 기호(•)")
        page.evaluate("newNote()")
        page.wait_for_timeout(500)
        page.click("#edBody")
        page.wait_for_timeout(200)
        page.click("#tbTodo")
        page.wait_for_timeout(350)
        check("☑ 로 체크리스트 한 줄", page.locator("#edBody .todo").count() == 1,
              str(page.locator("#edBody .todo").count()))
        page.keyboard.type("첫째 항목", delay=25)
        page.wait_for_timeout(200)
        page.keyboard.press("Enter")
        page.wait_for_timeout(300)
        check("Enter 로 다음 체크리스트 자동 생성", page.locator("#edBody .todo").count() == 2,
              str(page.locator("#edBody .todo").count()))
        check("새 체크리스트는 비어 있음",
              page.evaluate("(() => { const t = document.querySelectorAll('#edBody .todo .tx'); return t.length === 2 && !t[1].textContent.replace(/[\\s\\u200b\\u00a0]/g,''); })()"))
        check("커서가 새 체크리스트 안", page.evaluate(
            """() => { const s = window.getSelection(); if (!s || !s.rangeCount) return false;
              const n = s.getRangeAt(0).startContainer; const el = n.nodeType === 1 ? n : n.parentNode;
              const all = document.querySelectorAll('#edBody .todo'); return !!(all.length && all[all.length-1].contains(el)); }"""))
        page.keyboard.type("둘째 항목", delay=25)
        page.wait_for_timeout(250)
        check("이어서 적은 내용이 새 항목에", page.evaluate("document.querySelectorAll('#edBody .todo .tx')[1].textContent") == "둘째 항목",
              page.evaluate("document.querySelectorAll('#edBody .todo .tx')[1].textContent"))
        page.keyboard.press("Enter")
        page.wait_for_timeout(300)
        check("한 번 더 Enter 로 세 번째 체크리스트", page.locator("#edBody .todo").count() == 3)
        page.keyboard.press("Enter")
        page.wait_for_timeout(350)
        check("빈 체크리스트에서 Enter → 체크리스트 벗어남", page.locator("#edBody .todo").count() == 2,
              str(page.locator("#edBody .todo").count()))
        check("빠져나온 자리는 일반 빈 줄", page.evaluate(
            """() => { const s = window.getSelection(); if (!s || !s.rangeCount) return false;
              let el = s.getRangeAt(0).startContainer; el = el.nodeType === 1 ? el : el.parentNode;
              return !!(el && el.closest('#edBody') && !el.closest('.todo') && !el.closest('li')); }"""))
        page.keyboard.type("일반 줄", delay=25)
        page.wait_for_timeout(200)
        check("빠져나온 줄에 그대로 적힘", "일반 줄" in page.locator("#edBody").inner_text() and
              page.locator("#edBody .todo").count() == 2)

        page.keyboard.press("Enter")
        page.wait_for_timeout(250)
        page.click("#tbTodo")
        page.wait_for_timeout(350)
        check("새 체크리스트 한 줄 추가", page.locator("#edBody .todo").count() == 3)
        page.keyboard.press("Backspace")
        page.wait_for_timeout(350)
        check("빈 체크리스트에서 Backspace → 일반 줄로", page.locator("#edBody .todo").count() == 2,
              str(page.locator("#edBody .todo").count()))
        page.keyboard.type("지운 자리", delay=25)
        page.wait_for_timeout(200)
        check("Backspace 뒤에도 그 자리에 적힘", "지운 자리" in page.locator("#edBody").inner_text())

        page.keyboard.press("Enter")
        page.wait_for_timeout(250)
        page.click("#tbBullet")
        page.wait_for_timeout(350)
        check("• 로 글머리 기호 한 줄", page.locator("#edBody li").count() == 1,
              str(page.locator("#edBody li").count()))
        page.keyboard.type("사과", delay=25)
        page.wait_for_timeout(200)
        page.keyboard.press("Enter")
        page.wait_for_timeout(300)
        check("Enter 로 다음 글머리 기호 자동 생성", page.locator("#edBody li").count() == 2,
              str(page.locator("#edBody li").count()))
        page.keyboard.type("배", delay=25)
        page.wait_for_timeout(250)
        check("이어서 적은 내용이 둘째 항목에", page.evaluate("document.querySelectorAll('#edBody li')[1].textContent") == "배",
              page.evaluate("document.querySelectorAll('#edBody li')[1].textContent"))
        page.keyboard.press("Enter")
        page.wait_for_timeout(300)
        page.keyboard.press("Enter")
        page.wait_for_timeout(350)
        check("빈 글머리 기호에서 Enter → 목록 벗어남", page.locator("#edBody li").count() == 2,
              str(page.locator("#edBody li").count()))
        page.keyboard.type("목록 밖 줄", delay=25)
        page.wait_for_timeout(250)
        check("목록을 벗어난 줄에 적힘", "목록 밖 줄" in page.locator("#edBody").inner_text() and
              page.locator("#edBody li").count() == 2)
        page.wait_for_timeout(1200)
        check("저장된 본문에 체크리스트·글머리 기호",
              page.evaluate("(S.notes.find(n=>n.id===S.ed.id)||{}).body||''").count('class="todo"') >= 2 and
              "<li>" in page.evaluate("(S.notes.find(n=>n.id===S.ed.id)||{}).body||''"))
        body_shot = ART / "v120-bullets.png"
        page.screenshot(path=str(body_shot))
        page.click("#edBack")
        page.wait_for_timeout(800)

        print("\n[10] 폴더 간 노트 이동 — 세 가지 길")
        page.click("#folderBar [data-folder='all']")
        page.wait_for_timeout(350)
        page.click("#btnSelect")
        page.wait_for_timeout(250)
        page.locator("#noteList .card-note").nth(0).click()
        page.locator("#noteList .card-note").nth(1).click()
        page.wait_for_timeout(300)
        sel_ids = page.evaluate("Object.keys(S.selected)")
        check("여러 노트 선택", len(sel_ids) == 2, str(sel_ids))
        before_upd = page.evaluate("(ids) => ids.map(i => noteById(i).updatedAt)", sel_ids)
        page.click("#selMove")
        page.wait_for_timeout(400)
        check("선택 이동 → 폴더 고르기", page.evaluate("S.sheetKind") == "movefolder" and
              page.locator("#sheetBody [data-move-folder='f-farm']").count() == 1)
        page.click("#sheetBody [data-move-folder='f-farm']")
        page.wait_for_timeout(800)
        check("일괄 이동됨", page.evaluate("(ids) => ids.every(i => noteById(i).folderId === 'f-farm')", sel_ids))
        check("이동 시각 갱신", page.evaluate("(ids) => ids.every((i,k) => noteById(i).updatedAt > %s[k])" % before_upd, sel_ids))
        check("일괄 이동 토스트", "2개 노트를 ‘농장’으로 이동했습니다" in page.locator("#toast").inner_text(),
              page.locator("#toast").inner_text())
        check("이동 후 선택 종료", page.locator("#selBar").is_hidden() and page.evaluate("!S.selecting"))

        page.click("#folderBar [data-folder='all']")
        page.wait_for_timeout(350)
        card_id = page.evaluate("visibleNotes().find(n => n.folderId !== 'f-me').id")
        long_press(page, "#noteList [data-note-id='%s']" % card_id, 700)
        check("카드 길게 누르면 노트 메뉴", page.evaluate("S.sheetKind") == "notemenu", str(page.evaluate("S.sheetKind")))
        check("메뉴에 ‘다른 폴더로 이동’", page.locator("#sheetBody [data-notemove]").count() == 1 and
              "다른 폴더로 이동" in page.locator("#sheetBody").inner_text())
        page.click("#sheetBody [data-notemove]")
        page.wait_for_timeout(400)
        check("노트 하나 이동 — 폴더 목록", page.evaluate("S.sheetKind") == "notemove" and
              page.locator("#sheetBody [data-note-to-folder='f-me']").count() == 1)
        page.click("#sheetBody [data-note-to-folder='f-me']")
        page.wait_for_timeout(800)
        check("카드 메뉴로 바로 이동", page.evaluate("(id) => noteById(id).folderId", card_id) == "f-me",
              str(page.evaluate("(id) => noteById(id).folderId", card_id)))
        check("한 개 이동 토스트", "‘개인’으로 이동했습니다" in page.locator("#toast").inner_text(),
              page.locator("#toast").inner_text())

        page.wait_for_timeout(300)
        card2 = page.evaluate("visibleNotes()[0].id")
        long_press(page, "#noteList .card-note", 700)
        page.click("#sheetBody [data-notemove]")
        page.wait_for_timeout(400)
        page.click("#sheetBody [data-note-to-folder='__new']")
        page.wait_for_timeout(450)
        check("이동 중 새 폴더 입력창", page.locator("#newFolderName").count() == 1 and
              "바로 옮겨집니다" in page.locator("#sheetBody").inner_text())
        page.fill("#newFolderName", "급한일")
        page.press("#newFolderName", "Enter")
        page.wait_for_timeout(900)
        urgent = page.evaluate("(S.folders.find(f=>f.name==='급한일')||{}).id")
        check("새 폴더 생성 + 바로 이동", bool(urgent) and page.evaluate("(id) => noteById(id).folderId", card2) == urgent,
              str(urgent))
        check("새 폴더 이동 토스트", "급한일" in page.locator("#toast").inner_text(), page.locator("#toast").inner_text())

        page.wait_for_timeout(300)
        page.click("#folderBar [data-folder='all']")
        page.wait_for_timeout(350)
        page.locator("#noteList .card-note").nth(0).click()
        page.wait_for_timeout(500)
        ed_id = page.evaluate("S.ed && S.ed.id")
        check("편집기 열림", bool(ed_id), str(ed_id))
        before_name = page.locator("#edFolderName").inner_text()
        page.click("#edFolderName")
        page.wait_for_timeout(350)
        check("편집기 폴더 이름 탭 → 폴더 선택", page.evaluate("S.sheetKind") == "folderpick")
        page.click("[data-pick-folder='f-cust']")
        page.wait_for_timeout(700)
        check("편집기에서 폴더 이동", page.locator("#edFolderName").inner_text() == "거래처",
              before_name + " → " + page.locator("#edFolderName").inner_text())
        check("편집기 이동 토스트", "‘거래처’로 옮겼습니다" in page.locator("#toast").inner_text(), page.locator("#toast").inner_text())
        page.click("#edMenu")
        page.wait_for_timeout(350)
        check("노트 메뉴에 폴더 바꾸기", page.locator("[data-e='folder']").count() == 1 and
              "폴더 바꾸기" in page.locator("[data-e='folder']").inner_text())
        page.click("[data-e='folder']")
        page.wait_for_timeout(350)
        page.click("[data-pick-folder='f-farm']")
        page.wait_for_timeout(900)
        check("메뉴에서 폴더 이동", page.locator("#edFolderName").inner_text() == "농장")
        page.wait_for_timeout(1200)
        check("편집기 이동이 저장됨", page.evaluate("(id) => noteById(id).folderId", ed_id) == "f-farm",
              str(page.evaluate("(id) => noteById(id).folderId", ed_id)))
        page.click("#edBack")
        page.wait_for_timeout(800)

        print("\n[11] 새로고침 후에도 유지")
        page.reload(wait_until="load")
        page.wait_for_timeout(900)
        names = page.evaluate("S.folders.map(f=>f.name)")
        check("바꾼 이름 유지", "업무일지" in names and "거래처" in names, str(names))
        check("지운 폴더는 다시 생기지 않음", "임시" not in names and "편집용" not in names, str(names))
        check("기본 폴더 + 새 폴더 유지", len(names) == 5 and all(n in names for n in ["업무일지", "거래처", "농장", "개인", "급한일"]), str(names))
        check("옮긴 노트 폴더도 유지",
              page.evaluate("(ids) => ids.every(i => noteById(i).folderId === 'f-farm')", sel_ids) and
              page.evaluate("(id) => noteById(id).folderId", card_id) == "f-me" and
              page.evaluate("(id) => noteById(id).folderId", card2) == urgent,
              str([page.evaluate("(id) => noteById(id).folderId", card_id),
                   page.evaluate("(id) => noteById(id).folderId", card2)]))

        print("\n[12] 폴더 관리 시트 화면")
        page.evaluate("openFolderManage('main')")
        page.wait_for_timeout(400)
        page.screenshot(path=str(ART / "v120-folder-manage.png"))
        page.evaluate("startRenameFolder('f-farm')")
        page.wait_for_timeout(400)
        page.screenshot(path=str(ART / "v120-folder-rename.png"))
        page.evaluate("cancelRenameFolder(); closeSheet()")
        page.wait_for_timeout(300)

        errs = [m for m in console if m[0] in ("error", "pageerror")]
        check("콘솔 오류 0건", len(errs) == 0, str(errs[:4]))

        page.screenshot(path=str(ART / "v120-folder-list.png"))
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
