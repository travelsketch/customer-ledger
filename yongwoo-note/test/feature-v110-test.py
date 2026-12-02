"""
용우노트 v1.1.0 신규 기능 자동 검증 (Playwright + 로컬 HTTP 서버, 모바일 412x915)
- 폴더 추가: Enter 키, 메인 화면 자동 전환, 더보기 메뉴의 '폴더 관리', 편집기에서 새 폴더 적용
- 선택: 목록 보기 선택 표시, 선택/완료 버튼, 전체 선택·해제, 폴더 일괄 이동(기존/새 폴더),
         선택할 노트 0개 안내, 길게 누르기·우클릭(길게 누르기)로 선택 모드
- 버전·캐시(1.1.0), 콘솔 오류 0건
실행: python3 apps/yongwoo-note/test/feature-v110-test.py
"""
import socketserver
import threading
from http.server import SimpleHTTPRequestHandler
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PORT = 8815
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
  const arr = [mk('t1', '보험 상담', 'f-work'), mk('t2', '고객 미팅', 'f-cust'),
               mk('t3', '농장 자재', 'f-farm'), mk('t4', '개인 메모', 'f-me')];
  for (const n of arr) await dbPut('notes', n);
  return arr.length;
}"""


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

        print("\n[1] 버전과 캐시")
        ver = page.evaluate("APP_VERSION")
        check("APP_VERSION 1.1.0 이상", tuple(int(x) for x in ver.split(".")) >= (1, 1, 0), ver)
        page.evaluate("openAbout()")
        page.wait_for_timeout(250)
        check("앱 정보에 버전 표시", ("v" + ver) in page.locator("#sheetBody").inner_text(), ver)
        page.click("#sheetClose")
        page.wait_for_timeout(250)
        check("서비스 워커 캐시가 현재 버전과 같음", page.evaluate("fetch('./sw.js').then(r=>r.text()).then(t=>t.indexOf('yongwoo-note-v' + APP_VERSION + '-r1')>=0)"))
        check("노트 4개 준비", page.locator("#noteList .card-note").count() == 4, str(page.locator("#noteList .card-note").count()))

        print("\n[2] 폴더 추가 — Enter 키와 자동 전환")
        page.click("#folderBar [data-folder='__add']")
        page.wait_for_timeout(300)
        check("Enter 힌트(done)", page.get_attribute("#newFolderName", "enterkeyhint") == "done", page.get_attribute("#newFolderName", "enterkeyhint"))
        page.fill("#newFolderName", "여행")
        page.press("#newFolderName", "Enter")
        page.wait_for_timeout(600)
        travel = page.evaluate("(S.folders.find(f=>f.name==='여행')||{}).id")
        check("Enter 로 폴더 생성", bool(travel), str(travel))
        check("시트 닫힘", page.locator("#sheetModal").is_hidden())
        check("새 폴더로 자동 전환", page.evaluate("S.folder") == travel, page.evaluate("S.folder"))
        check("폴더 칩 활성", page.evaluate("(document.querySelector('#folderBar .fchip.on')||{}).textContent") == "여행",
              page.evaluate("(document.querySelector('#folderBar .fchip.on')||{}).textContent"))
        check("생성 토스트", "여행" in page.locator("#toast").inner_text() and "만들었습니다" in page.locator("#toast").inner_text(),
              page.locator("#toast").inner_text())
        check("빈 폴더 안내", page.locator("#empty").is_visible())

        print("\n[3] 더보기 메뉴 — 폴더 관리")
        page.click("#btnMenu")
        page.wait_for_timeout(300)
        check("메뉴에 폴더 관리", page.locator("[data-m='folders']").count() == 1 and "폴더 관리" in page.locator("[data-m='folders']").inner_text())
        page.click("[data-m='folders']")
        page.wait_for_timeout(400)
        check("폴더 관리 시트", page.locator("#newFolderName").count() == 1 and page.locator("#sheetTitle").inner_text() == "폴더 관리")
        page.fill("#newFolderName", "취미")
        page.click("#newFolderAdd")
        page.wait_for_timeout(600)
        check("메뉴에서 폴더 생성·전환", page.evaluate("(S.folders.find(f=>f.name==='취미')||{}).id === S.folder"))
        page.click("#folderBar [data-folder='all']")
        page.wait_for_timeout(300)

        print("\n[4] 편집기에서 새 폴더 — 지금 노트에 바로 적용")
        page.locator("#noteList .card-note").first.click()
        page.wait_for_timeout(400)
        check("편집기 열림", page.locator("#editor").is_visible())
        page.click("#edFolderName")
        page.wait_for_timeout(300)
        page.click("[data-pick-folder='__new']")
        page.wait_for_timeout(400)
        check("편집기에서 폴더 관리 열림", page.locator("#newFolderName").count() == 1)
        page.fill("#newFolderName", "편집폴더")
        page.press("#newFolderName", "Enter")
        page.wait_for_timeout(700)
        edit_folder = page.evaluate("(S.folders.find(f=>f.name==='편집폴더')||{}).id")
        check("편집기 폴더 자동 지정", page.evaluate("S.ed && S.ed.folderId") == edit_folder, str(page.evaluate("S.ed && S.ed.folderId")))
        check("편집기 폴더 이름 표시", page.locator("#edFolderName").inner_text() == "편집폴더")
        check("시트 닫힘", page.locator("#sheetModal").is_hidden())
        page.wait_for_timeout(1300)  # 자동 저장
        check("노트에 저장됨", page.evaluate("(S.notes.find(n=>n.id===S.ed.id)||{}).folderId") == edit_folder)
        page.click("#edBack")
        page.wait_for_timeout(800)

        print("\n[5] 선택 기능 — 목록 보기 표시와 선택/완료")
        page.click("#btnView")
        page.wait_for_timeout(300)
        check("목록 보기", "list" in (page.locator("#noteList").get_attribute("class") or ""))
        check("선택 버튼 라벨 '선택'", page.locator("#btnSelect").inner_text() == "선택", page.locator("#btnSelect").inner_text())
        page.click("#btnSelect")
        page.wait_for_timeout(250)
        check("선택 모드 진입", page.locator("#selBar").is_visible())
        check("선택 버튼 라벨 '완료'", page.locator("#btnSelect").inner_text() == "완료", page.locator("#btnSelect").inner_text())
        page.locator("#noteList .card-note").first.click()
        page.wait_for_timeout(250)
        card = page.locator("#noteList .card-note").first
        check("목록 보기에서 picked 클래스", "picked" in (card.get_attribute("class") or ""), card.get_attribute("class"))
        check("목록 보기에서 체크 표시", card.locator(".cn-sel").evaluate("el => getComputedStyle(el).display") == "flex")
        check("선택 개수 표시", "1개 선택" in page.locator("#selCount").inner_text(), page.locator("#selCount").inner_text())
        card.click()
        page.wait_for_timeout(200)
        check("다시 누르면 해제", "0개 선택" in page.locator("#selCount").inner_text())

        print("\n[6] 전체 선택 · 선택 해제")
        check("전체 선택 버튼", page.locator("#selAll").inner_text() == "전체 선택")
        page.click("#selAll")
        page.wait_for_timeout(250)
        check("전체 선택 4개", "4개 선택" in page.locator("#selCount").inner_text(), page.locator("#selCount").inner_text())
        check("전체 선택 후 라벨 '선택 해제'", page.locator("#selAll").inner_text() == "선택 해제", page.locator("#selAll").inner_text())
        check("모든 카드 picked", page.locator("#noteList .card-note.picked").count() == 4)
        page.click("#selAll")
        page.wait_for_timeout(250)
        check("선택 해제 0개", "0개 선택" in page.locator("#selCount").inner_text())
        check("picked 모두 사라짐", page.locator("#noteList .card-note.picked").count() == 0)

        print("\n[7] 선택한 노트 폴더 일괄 이동")
        page.locator("#noteList .card-note", has_text="고객 미팅").click()
        page.locator("#noteList .card-note", has_text="개인 메모").click()
        page.wait_for_timeout(250)
        check("2개 선택", "2개 선택" in page.locator("#selCount").inner_text(), page.locator("#selCount").inner_text())
        page.click("#selMove")
        page.wait_for_timeout(350)
        check("이동 시트 열림", page.locator("#sheetModal").is_visible() and page.locator("[data-move-folder]").count() >= 5)
        page.click("[data-move-folder='f-farm']")
        page.wait_for_timeout(700)
        farm_titles = page.evaluate("S.notes.filter(n=>n.folderId==='f-farm').map(n=>n.title)")
        check("기존 폴더로 이동", "고객 미팅" in farm_titles and "개인 메모" in farm_titles, str(farm_titles))
        check("이동 후 선택 모드 종료", page.locator("#selBar").is_hidden() and page.evaluate("!S.selecting"))
        check("이동 토스트", "2개 노트를" in page.locator("#toast").inner_text() and "이동했습니다" in page.locator("#toast").inner_text(), page.locator("#toast").inner_text())

        page.click("#btnSelect")
        page.wait_for_timeout(200)
        page.locator("#noteList .card-note").nth(0).click()
        page.wait_for_timeout(200)
        check("이동 후 다시 선택", "1개 선택" in page.locator("#selCount").inner_text(), page.locator("#selCount").inner_text())
        page.click("#selMove")
        page.wait_for_timeout(300)
        page.click("[data-move-folder='__new']")
        page.wait_for_timeout(350)
        check("이동 중 새 폴더 입력창", page.locator("#newFolderName").count() == 1)
        page.fill("#newFolderName", "이사")
        page.press("#newFolderName", "Enter")
        page.wait_for_timeout(800)
        move_folder = page.evaluate("(S.folders.find(f=>f.name==='이사')||{}).id")
        check("새 폴더 생성", bool(move_folder), str(move_folder))
        moved_n = page.evaluate("(id) => S.notes.filter(n=>n.folderId===id).length", move_folder)
        check("새 폴더로 일괄 이동", moved_n == 1, str(moved_n))
        check("새 폴더 이동 후 선택 종료", page.locator("#selBar").is_hidden() and page.evaluate("!S.selecting"))

        print("\n[8] 선택할 노트 0개 안내")
        page.click("#folderBar [data-folder='__add']")
        page.wait_for_timeout(300)
        page.fill("#newFolderName", "빈폴더")
        page.press("#newFolderName", "Enter")
        page.wait_for_timeout(600)
        page.click("#btnSelect")
        page.wait_for_timeout(250)
        check("0개일 때 안내 토스트", "선택할 노트가 없습니다" in page.locator("#toast").inner_text(), page.locator("#toast").inner_text())
        check("선택 모드로 들어가지 않음", page.locator("#selBar").is_hidden() and page.evaluate("!S.selecting"))
        page.click("#folderBar [data-folder='all']")
        page.wait_for_timeout(300)

        print("\n[9] 길게 누르기 · 우클릭 메뉴 → 선택 모드")
        box = page.locator("#noteList .card-note").first.bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.down()
        page.wait_for_timeout(750)
        page.mouse.up()
        page.wait_for_timeout(400)
        check("길게 누르면 노트 메뉴", page.locator("#sheetModal").is_visible() and page.evaluate("S.sheetKind") == "notemenu",
              str(page.evaluate("S.sheetKind")))
        check("메뉴에 다른 폴더로 이동", page.locator("#sheetBody [data-notemove]").count() == 1)
        page.click("#sheetBody [data-notesel]")
        page.wait_for_timeout(400)
        check("메뉴에서 선택 모드", page.evaluate("S.selecting") and page.locator("#selBar").is_visible())
        check("길게 누른 노트 1개 선택", "1개 선택" in page.locator("#selCount").inner_text(), page.locator("#selCount").inner_text())
        check("선택 버튼 '완료'", page.locator("#btnSelect").inner_text() == "완료")
        page.click("#selCancel")
        page.wait_for_timeout(250)
        page.evaluate("LP.suppress = false; LP.fired = 0")
        page.locator("#noteList .card-note").nth(1).dispatch_event("contextmenu")
        page.wait_for_timeout(350)
        check("우클릭(길게 누르기) 메뉴", page.locator("#sheetModal").is_visible() and page.evaluate("S.sheetKind") == "notemenu")
        page.click("#sheetBody [data-notesel]")
        page.wait_for_timeout(400)
        check("우클릭 메뉴에서 선택 모드", page.evaluate("S.selecting") and "1개 선택" in page.locator("#selCount").inner_text())
        page.click("#selCancel")
        page.wait_for_timeout(250)
        page.evaluate("LP.suppress = false; LP.fired = 0")

        print("\n[10] 선택 인쇄·삭제 유지")
        page.click("#btnSelect")
        page.wait_for_timeout(200)
        page.locator("#noteList .card-note").nth(0).click()
        page.wait_for_timeout(200)
        page.click("#selPrint")
        page.wait_for_timeout(900)
        check("선택 인쇄 동작", page.locator("#printModal").is_visible() and page.locator("#previewPaper .print-note").count() == 1,
              str(page.locator("#previewPaper .print-note").count()))
        page.click("#printClose")
        page.wait_for_timeout(400)
        page.evaluate("setSelecting(false); S.selected = {}; renderList();")
        page.click("#btnSelect")
        page.wait_for_timeout(200)
        page.locator("#noteList .card-note").nth(0).click()
        page.wait_for_timeout(200)
        page.click("#selDel")
        page.wait_for_timeout(350)
        check("삭제 확인창", page.locator("#confirmModal").is_visible())
        page.click("#confirmNo")
        page.wait_for_timeout(300)

        errs = [m for m in console if m[0] in ("error", "pageerror")]
        check("콘솔 오류 0건", len(errs) == 0, str(errs[:4]))

        page.screenshot(path=str(ART / "v110-selection.png"))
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
