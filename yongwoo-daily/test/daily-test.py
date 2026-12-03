#!/usr/bin/env python3
"""Playwright 점검: 매일 일정 & 업로드 캘린더 (PWA + 구글 드라이브 모의 동기화)

- 모바일 390x844 / PC 1280x800 에서 UI·기능·레이아웃
- 구글 드라이브(appDataFolder) 요청을 가로채 메모리 파일로 흉내내고,
  기기 두 대(폰·PC)의 변경이 병합되는지 확인한다.
"""
import functools
import http.server
import json
import os
import threading
import time
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

APP = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.abspath(os.path.dirname(__file__))
ART = os.path.join(OUT, ".test-artifacts")
PORT = 8931
URL = f"http://127.0.0.1:{PORT}/index.html"
FILE_NAME = "yongwoo-daily-sync.json"

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else f"  <<< {detail}"), flush=True)


def txt(page, sel):
    try:
        return page.locator(sel).inner_text().strip()
    except Exception as e:  # noqa: BLE001
        return f"<error: {e}>"


def wait_until(page, fn, timeout=10.0, interval=150):
    """조건이 참이 될 때까지 기다린다. 기다리는 동안에도 Playwright 콜백(라우트 응답 등)이
    처리되도록 time.sleep 대신 page.wait_for_timeout 으로 시간을 보낸다."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            if fn():
                return True
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(interval)
    try:
        return bool(fn())
    except Exception:  # noqa: BLE001
        return False


# ── 구글 드라이브 흉내 ──────────────────────────────────────────────
class FakeDrive:
    def __init__(self):
        self.file_id = None
        self.payload = None
        self.uploads = 0

    def record(self):
        return json.loads(self.payload) if self.payload else None


def multipart_json(body):
    """multipart/related 본문에서 마지막 JSON 조각만 꺼낸다."""
    parts = body.split("\r\n\r\n")
    tail = parts[-1]
    return tail.rsplit("\r\n--", 1)[0]


def install_drive(ctx, store):
    cors = {
        "access-control-allow-origin": "*",
        "access-control-allow-headers": "*",
        "access-control-allow-methods": "GET,POST,PATCH,OPTIONS",
    }

    def handle(route, request):
        try:
            _handle(route, request)
        except Exception as e:  # noqa: BLE001
            print("ROUTE ERROR", request.method, request.url, e, flush=True)
            raise

    def _handle(route, request):
        method = request.method
        u = urlparse(request.url)
        path = u.path
        if method == "OPTIONS":
            route.fulfill(status=204, headers=cors)
            return
        if path.endswith("/drive/v3/files") and method == "GET":
            files = []
            if store.file_id:
                files = [{
                    "id": store.file_id,
                    "name": FILE_NAME,
                    "modifiedTime": "2026-12-04T00:00:00.000Z",
                    "size": str(len(store.payload or "")),
                }]
            route.fulfill(status=200, headers=cors, content_type="application/json",
                          body=json.dumps({"files": files}))
            return
        if path.endswith("/upload/drive/v3/files") and method == "POST":
            body = request.post_data or ""
            store.payload = multipart_json(body)
            store.file_id = "file-daily-1"
            store.uploads += 1
            route.fulfill(status=200, headers=cors, content_type="application/json",
                          body=json.dumps({"id": store.file_id}))
            return
        if "/upload/drive/v3/files/" in path and method == "PATCH":
            store.payload = request.post_data or ""
            store.uploads += 1
            route.fulfill(status=200, headers=cors, content_type="application/json",
                          body=json.dumps({"id": store.file_id or "file-daily-1"}))
            return
        if path.endswith("alt=media") or "alt=media" in (u.query or ""):
            route.fulfill(status=200, headers=cors, content_type="application/json",
                          body=store.payload or "")
            return
        route.fulfill(status=404, headers=cors, content_type="application/json", body="{}")

    ctx.route("https://www.googleapis.com/**", handle)


GIS_STUB = """
window.google = { accounts: { oauth2: {
  initTokenClient: function(cfg){
    return { requestAccessToken: function(){
      window.__gisAsks = (window.__gisAsks || 0) + 1;
      setTimeout(function(){ cfg.callback({ access_token: 'fake-token', expires_in: 3600 }); }, 30);
    } };
  }
} } };
"""


def open_page(ctx, store, record_requests=None):
    install_drive(ctx, store)
    page = ctx.new_page()
    page.add_init_script(GIS_STUB)
    errors = {"console": [], "page": [], "failed": []}
    page.on("console", lambda m: errors["console"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors["page"].append(str(e)))
    page.on("requestfailed", lambda r: errors["failed"].append(r.url + " :: " + str(r.failure)))
    if record_requests is not None:
        page.on("request", lambda r: record_requests.append(r.url))
    page.goto(URL, wait_until="load")
    page.wait_for_timeout(250)
    return page, errors


def read_local(page, key):
    return page.evaluate("k => localStorage.getItem(k)", key)


def day_events(page, ds):
    raw = read_local(page, "cal:day:" + ds)
    return json.loads(raw)["events"] if raw else []


# ── 한 기기에서 공통 UI·기능 점검 ──────────────────────────────────
def run_device(p, label, width, height, mobile, store):
    print(f"\n===== {label} ({width}x{height}) =====", flush=True)
    browser = p.chromium.launch()
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=2 if mobile else 1,
        is_mobile=mobile,
        has_touch=mobile,
        locale="ko-KR",
        timezone_id="Asia/Seoul",
        accept_downloads=True,
    )
    reqs = []
    page, errors = open_page(ctx, store, reqs)

    # 1. 기본 표시
    check(f"[{label}] 페이지 제목", page.title() == "매일 일정 & 업로드 캘린더", page.title())
    check(f"[{label}] 월 제목 2026년 12월", txt(page, "#calTitle") == "2026년 12월", txt(page, "#calTitle"))
    check(f"[{label}] 상단 오늘 칩 금요일", "금요일" in txt(page, "#todayChip"), txt(page, "#todayChip"))
    check(f"[{label}] 오늘 셀 표시", page.locator(".cell.today").count() == 1
          and page.locator(".cell.today").get_attribute("data-date") == "2026-12-04")
    check(f"[{label}] 날짜 셀 35칸 이상", page.locator(".cell").count() >= 35, page.locator(".cell").count())
    check(f"[{label}] 요일 7칸", page.locator(".wd-row div").count() == 7)
    check(f"[{label}] 가로 스크롤 없음",
          page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))

    # 2. 레이아웃 (동기화 바가 맨 위, 그 아래 달력/날짜 패널)
    sync_box = page.locator(".sync-card").bounding_box()
    cal_box = page.locator(".cal-card").bounding_box()
    day_box = page.locator(".day-card").bounding_box()
    always_box = page.locator(".always-card").bounding_box()
    check(f"[{label}] 동기화 바가 달력 위", sync_box["y"] + sync_box["height"] <= cal_box["y"] + 2,
          f"sync={sync_box} cal={cal_box}")
    if mobile:
        check(f"[{label}] 모바일 1단 세로 배치", day_box["y"] >= cal_box["y"] + cal_box["height"] - 4,
              f"cal={cal_box} day={day_box}")
        check(f"[{label}] 모바일 상시 체크리스트 맨 아래", always_box["y"] > day_box["y"])
        check(f"[{label}] 모바일 동기화 바 폭", abs(sync_box["width"] - cal_box["width"]) < 4,
              f"sync={sync_box['width']} cal={cal_box['width']}")
    else:
        check(f"[{label}] PC 2단(달력|날짜)", day_box["x"] >= cal_box["x"] + cal_box["width"] - 6,
              f"cal={cal_box} day={day_box}")
        check(f"[{label}] PC 상시 체크리스트 전체 폭", always_box["width"] > cal_box["width"] * 1.5)

    # 3. 월 이동
    page.click('[data-act="prev"]')
    check(f"[{label}] 이전 달", txt(page, "#calTitle") == "2026년 11월", txt(page, "#calTitle"))
    page.click('[data-act="today"]')
    check(f"[{label}] 오늘 버튼 복귀", txt(page, "#calTitle") == "2026년 12월")
    page.click('[data-act="next"]')
    check(f"[{label}] 다음 달", txt(page, "#calTitle") == "2027년 1월", txt(page, "#calTitle"))
    page.click('[data-act="today"]')

    # 4. 기본값 — 루틴 3개만, 고정·상시는 비어 있음
    routines = page.locator("#routineList .check-item").all_inner_texts()
    names = [r.strip() for r in routines]
    check(f"[{label}] 기본 루틴 3개(유튜브·블로그·스레드)", len(names) == 3
          and "유튜브" in names[0] and "블로그" in names[1] and "스레드" in names[2], names)
    check(f"[{label}] 기본 고정 일정 없음", "고정 일정이 없습니다" in txt(page, "#fixedList"), txt(page, "#fixedList"))
    check(f"[{label}] 기본 상시 체크리스트 없음", txt(page, "#alwaysCount") == "0/0"
          and "계속 챙길 일을" in txt(page, "#alwaysList"), txt(page, "#alwaysCount"))

    html = page.content()
    check(f"[{label}] 개인정보 문자열 없음",
          all(s not in html for s in ["쿠팡", "생보", "성종락", "김평순", "와우회원"]))

    # 5. 고정 일정 관리
    page.click("#fixedManageBtn")
    check(f"[{label}] 고정 일정 관리 열림", page.locator("#fxManage").is_visible())
    page.fill("#fxTime", "09:00")
    page.fill("#fxText", "아침 운동")
    page.click('#fxForm button[type="submit"]')
    page.wait_for_timeout(150)
    check(f"[{label}] 고정 일정 추가", "아침 운동" in txt(page, "#fixedList"), txt(page, "#fixedList"))
    check(f"[{label}] 고정 일정 '매일' 반복", "매일" in txt(page, "#fxList"), txt(page, "#fxList"))
    page.click('#fxList .manage-item:has-text("아침 운동") .del')
    page.wait_for_timeout(150)
    check(f"[{label}] 고정 일정 삭제", "아침 운동" not in txt(page, "#fixedList"))
    page.click("#toastUndo")
    page.wait_for_timeout(150)
    check(f"[{label}] 고정 삭제 되돌리기", "아침 운동" in txt(page, "#fixedList"), txt(page, "#fixedList"))
    page.click("#fixedManageBtn")

    # 6. 날짜 선택 + 직접 일정
    page.click('.cell[data-date="2026-12-10"]')
    page.wait_for_timeout(200)
    check(f"[{label}] 날짜 선택 12월 10일(목)",
          "12월 10일" in txt(page, "#dayTitle") and "(목)" in txt(page, "#dayTitle"), txt(page, "#dayTitle"))
    soft = page.locator('.cell[data-date="2026-12-10"] .dot').get_attribute("class")
    check(f"[{label}] 고정만 있는 날 연한 점", soft is not None and "soft" in soft, soft)
    page.fill("#evTime", "14:00")
    page.fill("#evText", "거래처 미팅")
    page.click('#evForm button[type="submit"]')
    page.wait_for_timeout(150)
    check(f"[{label}] 직접 일정 추가", "거래처 미팅" in txt(page, "#eventList"), txt(page, "#eventList"))
    dot = page.locator('.cell[data-date="2026-12-10"] .dot')
    check(f"[{label}] 보라 점 표시", dot.count() == 1 and "soft" not in (dot.get_attribute("class") or ""))
    page.click('#eventList .ev:has-text("거래처 미팅") .del')
    page.wait_for_timeout(150)
    check(f"[{label}] 직접 일정 삭제", "거래처 미팅" not in txt(page, "#eventList"))
    page.click("#toastUndo")
    page.wait_for_timeout(150)
    check(f"[{label}] 일정 삭제 되돌리기(6초 토스트)", "거래처 미팅" in txt(page, "#eventList"), txt(page, "#eventList"))

    # 7. 루틴 체크 + 그날만 할 일 → 2/4, 4/4 배지
    page.fill("#todoText", "안내문 발송")
    page.click('#todoForm button[type="submit"]')
    page.wait_for_timeout(150)
    page.click('#routineList .check-item:has-text("유튜브")')
    page.click('#todoList .check-item:has-text("안내문 발송")')
    page.wait_for_timeout(200)
    check(f"[{label}] 달력 2/4 배지", txt(page, '.cell[data-date="2026-12-10"] .badge') == "2/4",
          txt(page, '.cell[data-date="2026-12-10"] .badge'))
    check(f"[{label}] 진행 표시 2/4", txt(page, "#progNum").replace("\n", "") in ("2/4", "2 /4"), txt(page, "#progNum"))
    page.click('#routineList .check-item:has-text("블로그")')
    page.click('#routineList .check-item:has-text("스레드")')
    page.wait_for_timeout(200)
    badge = page.locator('.cell[data-date="2026-12-10"] .badge')
    check(f"[{label}] 4/4 전체 완료 배지", txt(page, '.cell[data-date="2026-12-10"] .badge') == "4/4")
    check(f"[{label}] 전체 완료 강조", "full" in (badge.get_attribute("class") or ""))
    page.click('#routineList .check-item:has-text("블로그")')
    page.wait_for_timeout(150)
    check(f"[{label}] 체크 해제 3/4", txt(page, '.cell[data-date="2026-12-10"] .badge') == "3/4",
          txt(page, '.cell[data-date="2026-12-10"] .badge'))

    # 8. 상시 체크리스트
    page.fill("#alwaysText", "정기 점검 항목")
    page.click('#alwaysForm button[type="submit"]')
    page.wait_for_timeout(150)
    check(f"[{label}] 상시 항목 추가", txt(page, "#alwaysCount") == "0/1", txt(page, "#alwaysCount"))
    page.click('#alwaysList .check-item:has-text("정기 점검 항목")')
    page.wait_for_timeout(150)
    check(f"[{label}] 상시 체크 1/1", txt(page, "#alwaysCount") == "1/1", txt(page, "#alwaysCount"))
    page.click('#alwaysList .check-item:has-text("정기 점검 항목") .del')
    page.wait_for_timeout(150)
    check(f"[{label}] 상시 항목 삭제", txt(page, "#alwaysCount") == "0/0", txt(page, "#alwaysCount"))
    page.click("#toastUndo")
    page.wait_for_timeout(150)
    check(f"[{label}] 상시 삭제 되돌리기", txt(page, "#alwaysCount") == "1/1", txt(page, "#alwaysCount"))

    # 9. 동기화 표시 초기 상태
    check(f"[{label}] 드라이브 버튼 기본 제목", txt(page, "#driveTitle") == "구글 드라이브 연결", txt(page, "#driveTitle"))
    check(f"[{label}] 상태 미연결", txt(page, "#drivePill") == "미연결", txt(page, "#drivePill"))
    check(f"[{label}] 지금 동기화 비활성", page.locator("#syncNowBtn").is_disabled())
    check(f"[{label}] 백업·복원 버튼 있음",
          txt(page, "#backupBtn") == "📤 JSON 백업" and txt(page, "#restoreBtn") == "📥 복원")
    check(f"[{label}] GIS 스크립트 미리 받지 않음",
          not any("accounts.google.com" in u for u in reqs), reqs)

    # 10. JSON 백업 내려받기
    with page.expect_download() as dl_info:
        page.click("#backupBtn")
    dl = dl_info.value
    path = os.path.join(ART, f"backup-{'m' if mobile else 'pc'}.json")
    dl.save_as(path)
    doc = json.load(open(path, encoding="utf-8"))
    check(f"[{label}] 백업 파일 이름", dl.suggested_filename.startswith("매일일정-백업-"),
          dl.suggested_filename)
    check(f"[{label}] 백업 형식(app/data)", doc.get("app") == "yongwoo-daily"
          and doc.get("data", {}).get("app") == "yongwoo-daily", list(doc.keys()))
    evs = doc["data"]["days"].get("2026-12-10", {}).get("events", [])
    check(f"[{label}] 백업에 일정 포함", any(e["text"] == "거래처 미팅" for e in evs), evs)
    check(f"[{label}] 백업에 상시 포함",
          any(a["text"] == "정기 점검 항목" for a in doc["data"]["always"]), doc["data"]["always"])
    check(f"[{label}] 백업 시 콘솔 오류 0", len(errors["console"]) == 0, errors["console"])

    # 11. JSON 복원 (다른 날 일정 합치기)
    restore_doc = {
        "app": "yongwoo-daily", "kind": "backup", "version": 1,
        "exportedAt": "2026-12-01T00:00:00.000Z",
        "data": {
            "app": "yongwoo-daily", "version": 1, "rev": int(time.time() * 1000) - 86400000,
            "routines": [{"id": "r_youtube", "name": "유튜브", "upd": 1}],
            "fixed": [], "always": [],
            "days": {"2026-12-20": {"events": [{"id": "e_restore1", "time": "10:30",
                                               "text": "복원 확인 일정", "upd": 1}],
                                    "todos": [], "checks": {}}},
            "tomb": {}
        }
    }
    rpath = os.path.join(ART, "restore.json")
    json.dump(restore_doc, open(rpath, "w", encoding="utf-8"), ensure_ascii=False)
    page.set_input_files("#restoreFile", rpath)
    page.wait_for_timeout(500)
    page.click('.cell[data-date="2026-12-20"]')
    page.wait_for_timeout(200)
    check(f"[{label}] 복원한 일정 표시", "복원 확인 일정" in txt(page, "#eventList"), txt(page, "#eventList"))
    check(f"[{label}] 복원 후 루틴 유지(3개)", page.locator("#routineList .check-item").count() == 3)
    page.click('.cell[data-date="2026-12-10"]')
    page.wait_for_timeout(150)

    # 11-2. 구글 로그인 스크립트를 못 받는 상황에서도 앱은 그대로 동작
    #      (구글 스크립트를 가로막은 새 탭에서 확인 — 이 스텁은 그 탭에는 넣지 않는다)
    ctx.route("https://accounts.google.com/**", lambda r: r.abort())
    p2 = ctx.new_page()
    p2_errors = []
    p2.on("pageerror", lambda e: p2_errors.append(str(e)))
    p2.goto(URL, wait_until="load")
    p2.wait_for_timeout(300)
    p2.click("#driveBtn")
    p2.wait_for_timeout(150)
    p2.click("#driveConnect")
    wait_until(p2, lambda: txt(p2, "#drivePill") in ("오류", "미연결"), 12)
    p2.wait_for_timeout(400)
    check(f"[{label}] 구글 스크립트 실패 시 연결되지 않음",
          txt(p2, "#drivePill") in ("오류", "미연결"), txt(p2, "#drivePill"))
    sub_txt = txt(p2, "#driveSub")
    check(f"[{label}] 실패 후 안내 문구", "연결하지 못했습니다" in sub_txt, sub_txt)
    p2.click('[data-act="drive-close"]')
    p2.wait_for_timeout(150)
    p2.fill("#evText", "스크립트 실패 중 입력")
    p2.click('#evForm button[type="submit"]')
    p2.wait_for_timeout(200)
    check(f"[{label}] 스크립트 실패에도 일정 입력 정상",
          "스크립트 실패 중 입력" in txt(p2, "#eventList"), txt(p2, "#eventList"))
    p2.click('#eventList .ev:has-text("스크립트 실패 중 입력") .del')
    p2.wait_for_timeout(200)
    check(f"[{label}] 스크립트 실패 중 페이지 오류 0", len(p2_errors) == 0, p2_errors)
    p2.close()
    ctx.unroute("https://accounts.google.com/**")
    page.wait_for_timeout(200)

    # 12. 구글 드라이브 연결 (모의)
    page.click("#driveBtn")
    page.wait_for_timeout(150)
    check(f"[{label}] 연결 안내 시트 열림", page.locator("#driveSheet").is_visible())
    check(f"[{label}] 안내 문구에 앱 전용 공간 설명",
          "앱 전용 공간" in txt(page, "#driveSheet"))
    page.click("#driveConnect")
    ok = wait_until(page, lambda: txt(page, "#drivePill") == "동기화됨", 12)
    check(f"[{label}] 연결 후 동기화 완료 표시", ok, txt(page, "#drivePill"))
    check(f"[{label}] 연결 후 시트 닫힘", not page.locator("#driveSheet").is_visible())
    check(f"[{label}] 연결된 제목", txt(page, "#driveTitle") == "구글 드라이브 연결됨", txt(page, "#driveTitle"))
    check(f"[{label}] 마지막 동기화 시각 표시",
          "마지막 동기화 · 오늘" in txt(page, "#driveSub"), txt(page, "#driveSub"))
    check(f"[{label}] 지금 동기화 활성", not page.locator("#syncNowBtn").is_disabled())
    check(f"[{label}] 드라이브 파일 이름", store.file_id is not None
          and store.record().get("app") == "yongwoo-daily", store.file_id)
    rec = store.record()
    check(f"[{label}] 올린 자료에 일정 포함",
          any(e["text"] == "거래처 미팅" for e in rec["days"]["2026-12-10"]["events"]), list(rec["days"]))
    check(f"[{label}] 올린 자료에 복원 일정 포함",
          any(e["text"] == "복원 확인 일정" for e in rec["days"]["2026-12-20"]["events"]))
    check(f"[{label}] 올린 자료에 체크 기록 포함", "r_youtube" in rec["days"]["2026-12-10"]["checks"],
          rec["days"]["2026-12-10"]["checks"])

    # 13. 변경 → 자동 업로드
    before = store.uploads
    page.click('.cell[data-date="2026-12-15"]')
    page.wait_for_timeout(120)
    page.fill("#evText", "자동 업로드 확인")
    page.click('#evForm button[type="submit"]')
    ok = wait_until(page, lambda: store.uploads > before
                    and any(e["text"] == "자동 업로드 확인"
                            for e in (store.record()["days"].get("2026-12-15") or {}).get("events", [])), 10)
    check(f"[{label}] 저장 후 자동 업로드", ok, store.uploads)
    check(f"[{label}] 업로드 1회 이상", store.uploads > before, store.uploads)

    # 14. 오프라인 동작 (동기화가 끝난 것을 확인한 뒤 인터넷을 끊는다)
    wait_until(page, lambda: txt(page, "#drivePill") == "동기화됨", 8)
    page.wait_for_timeout(400)
    ctx.set_offline(True)
    page.click('.cell[data-date="2026-12-16"]')
    page.wait_for_timeout(120)
    page.fill("#evText", "오프라인 입력")
    page.click('#evForm button[type="submit"]')
    page.wait_for_timeout(1600)
    check(f"[{label}] 오프라인에도 입력 저장", "오프라인 입력" in txt(page, "#eventList"), txt(page, "#eventList"))
    check(f"[{label}] 오프라인 상태 표시", txt(page, "#drivePill") == "오프라인", txt(page, "#drivePill"))
    ctx.set_offline(False)
    page.click("#syncNowBtn")
    ok = wait_until(page, lambda: "오프라인 입력" in json.dumps(store.record(), ensure_ascii=False), 12)
    check(f"[{label}] 복귀 후 밀린 변경 업로드", ok)

    # 15. 새로고침 유지 + PWA (동기화가 끝난 뒤 새로고침)
    wait_until(page, lambda: txt(page, "#drivePill") == "동기화됨", 8)
    page.wait_for_timeout(300)
    page.reload(wait_until="load")
    page.wait_for_timeout(400)
    page.click('.cell[data-date="2026-12-10"]')
    page.wait_for_timeout(200)
    check(f"[{label}] 새로고침 후 일정 유지", "거래처 미팅" in txt(page, "#eventList"))
    check(f"[{label}] 새로고침 후 체크 유지",
          page.locator('#routineList .check-item:has-text("유튜브")').get_attribute("aria-checked") == "true")
    check(f"[{label}] 새로고침 후 연결 유지", txt(page, "#drivePill") in ("동기화됨", "동기화 중"),
          txt(page, "#drivePill"))
    man = page.evaluate("""async () => {
        const r = await fetch('./manifest.json'); return [r.status, (await r.json()).short_name];
      }""")
    check(f"[{label}] manifest 200 / 이름", man[0] == 200 and man[1] == "매일 일정", man)
    sw = page.evaluate("() => (navigator.serviceWorker ? true : false)")
    reg_ok = wait_until(page, lambda: page.evaluate(
        "() => navigator.serviceWorker.getRegistration().then(r => !!r)"), 8)
    check(f"[{label}] 서비스 워커 등록", sw and reg_ok)

    # 16. 스크린샷
    page.click('[data-act="today"]')
    page.wait_for_timeout(250)
    page.evaluate("window.scrollTo(0,0)")
    shot = os.path.join(OUT, f"preview-{'mobile' if mobile else 'pc'}.png")
    page.screenshot(path=shot, full_page=True)
    print(f"  screenshot: {shot}")

    # 17. 오류 점검
    check(f"[{label}] 콘솔 에러 0건", len(errors["console"]) == 0, errors["console"])
    check(f"[{label}] 페이지 오류 0건", len(errors["page"]) == 0, errors["page"])
    # 일부러 인터넷을 끊거나 새로고침할 때 중단된 구글 API 요청은 실패로 세지 않는다
    hard_fail = [u for u in errors["failed"]
                 if not ((u.startswith("https://www.googleapis.com")
                          or u.startswith("https://accounts.google.com")) and "ERR_ABORTED" in u)]
    check(f"[{label}] 네트워크 실패 0건", len(hard_fail) == 0,
          {"hard": hard_fail, "all": errors["failed"]})

    ctx.close()
    browser.close()


# ── 두 기기(폰·PC) 변경 병합 ──────────────────────────────────────
def run_two_devices(p):
    print("\n===== 두 기기 병합 (폰 390x844 ↔ PC 1280x800) =====", flush=True)
    store = FakeDrive()
    browser = p.chromium.launch()

    def new_ctx(w, h, mobile):
        return browser.new_context(viewport={"width": w, "height": h}, locale="ko-KR",
                                   timezone_id="Asia/Seoul", accept_downloads=True,
                                   is_mobile=mobile, has_touch=mobile)

    phone_ctx = new_ctx(390, 844, True)
    pc_ctx = new_ctx(1280, 800, False)
    phone, perr = open_page(phone_ctx, store)
    pc, cerr = open_page(pc_ctx, store)

    def add_event(page, ds, text, time_="09:00"):
        page.click(f'.cell[data-date="{ds}"]')
        page.wait_for_timeout(120)
        page.fill("#evTime", time_)
        page.fill("#evText", text)
        page.click('#evForm button[type="submit"]')
        page.wait_for_timeout(200)

    # 폰: 먼저 연결하고 일정 하나
    phone.click("#driveBtn")
    phone.wait_for_timeout(120)
    phone.click("#driveConnect")
    check("[병합] 폰 연결", wait_until(phone, lambda: txt(phone, "#drivePill") == "동기화됨", 12), txt(phone, "#drivePill"))
    add_event(phone, "2026-12-21", "폰에서 만든 일정")
    check("[병합] 폰 자동 업로드", wait_until(
        phone, lambda: "폰에서 만든 일정" in json.dumps(store.record(), ensure_ascii=False), 10))
    phone.click('#routineList .check-item:has-text("유튜브")')
    phone.wait_for_timeout(1800)

    # PC: 연결 전에 자기 일정을 먼저 만들고, 그 다음 연결 → 병합
    add_event(pc, "2026-12-22", "PC에서 만든 일정")
    pc.click("#driveBtn")
    pc.wait_for_timeout(120)
    pc.click("#driveConnect")
    check("[병합] PC 연결·병합 완료", wait_until(pc, lambda: txt(pc, "#drivePill") == "동기화됨", 12),
          txt(pc, "#drivePill"))
    pc.wait_for_timeout(400)
    check("[병합] PC에 폰 일정 들어옴",
          any(e["text"] == "폰에서 만든 일정" for e in day_events(pc, "2026-12-21")),
          day_events(pc, "2026-12-21"))
    pc.click('.cell[data-date="2026-12-21"]')
    pc.wait_for_timeout(150)
    check("[병합] PC 화면에 폰 일정 보임", "폰에서 만든 일정" in txt(pc, "#eventList"), txt(pc, "#eventList"))
    check("[병합] PC 화면에 자기 일정 유지",
          any(e["text"] == "PC에서 만든 일정" for e in day_events(pc, "2026-12-22")), day_events(pc, "2026-12-22"))
    rec = store.record()
    check("[병합] 드라이브에 양쪽 일정 모두",
          any(e["text"] == "폰에서 만든 일정" for e in rec["days"]["2026-12-21"]["events"])
          and any(e["text"] == "PC에서 만든 일정" for e in rec["days"]["2026-12-22"]["events"]),
          list(rec["days"]))
    check("[병합] 폰 체크 기록도 병합", "r_youtube" in rec["days"].get("2026-12-04", {}).get("checks", {})
          or any("r_youtube" in (d.get("checks") or {}) for d in rec["days"].values()))

    # 폰: 지금 동기화 → PC 일정 받기
    phone.click("#syncNowBtn")
    check("[병합] 폰이 PC 일정 받음", wait_until(
        phone, lambda: any(e["text"] == "PC에서 만든 일정" for e in day_events(phone, "2026-12-22")), 12),
        day_events(phone, "2026-12-22"))
    phone.click('.cell[data-date="2026-12-22"]')
    phone.wait_for_timeout(150)
    check("[병합] 폰 화면에 PC 일정 보임", "PC에서 만든 일정" in txt(phone, "#eventList"), txt(phone, "#eventList"))

    # 삭제가 반대 기기로 전파
    phone.click('.cell[data-date="2026-12-22"]')
    phone.wait_for_timeout(100)
    phone.click('#eventList .ev:has-text("PC에서 만든 일정") .del')
    phone.wait_for_timeout(1800)
    rec = store.record()
    check("[병합] 삭제가 드라이브에 반영",
          not any(e["text"] == "PC에서 만든 일정" for e in (rec["days"].get("2026-12-22") or {}).get("events", [])),
          (rec["days"].get("2026-12-22") or {}).get("events"))
    pc.click("#syncNowBtn")
    check("[병합] PC에도 삭제 반영", wait_until(
        pc, lambda: not any(e["text"] == "PC에서 만든 일정" for e in day_events(pc, "2026-12-22")), 12),
        day_events(pc, "2026-12-22"))

    # 더 최근 수정이 이긴다 (updatedAt 최신 우선)
    rec = store.record()
    target = None
    for d in rec["days"].values():
        for e in d.get("events", []):
            if e["text"] == "폰에서 만든 일정":
                target = e
    bump = int(time.time() * 1000) + 5000
    target["text"] = "폰에서 만든 일정(수정됨)"
    target["upd"] = bump
    rec["rev"] = bump
    store.payload = json.dumps(rec, ensure_ascii=False)
    pc.click("#syncNowBtn")
    check("[병합] 최신 수정 우선 반영", wait_until(
        pc, lambda: any(e["text"] == "폰에서 만든 일정(수정됨)" for e in day_events(pc, "2026-12-21")), 12),
        day_events(pc, "2026-12-21"))

    # 연결 해제
    pc.click("#driveBtn")
    pc.wait_for_timeout(150)
    check("[병합] 연결 시트에 해제 버튼", pc.locator("#driveOff").is_visible())
    pc.click("#driveOff")
    pc.wait_for_timeout(300)
    check("[병합] 연결 해제 후 미연결", txt(pc, "#drivePill") == "미연결", txt(pc, "#drivePill"))
    check("[병합] 해제해도 기기 자료 유지",
          any(e["text"] == "폰에서 만든 일정(수정됨)" for e in day_events(pc, "2026-12-21")),
          day_events(pc, "2026-12-21"))

    check("[병합] 폰 콘솔 오류 0", len(perr["console"]) == 0, perr["console"])
    check("[병합] PC 콘솔 오류 0", len(cerr["console"]) == 0, cerr["console"])
    check("[병합] 페이지 오류 0", len(perr["page"]) + len(cerr["page"]) == 0, perr["page"] + cerr["page"])

    phone_ctx.close()
    pc_ctx.close()
    browser.close()


def main():
    os.makedirs(ART, exist_ok=True)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=APP)
    http.server.SimpleHTTPRequestHandler.log_message = lambda *a, **k: None
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    with sync_playwright() as p:
        run_device(p, "모바일", 390, 844, True, FakeDrive())
        run_device(p, "PC", 1280, 800, False, FakeDrive())
        run_two_devices(p)

    httpd.shutdown()
    total = len(RESULTS)
    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"\n결과: {passed}/{total} 통과")
    fails = [n for n, ok in RESULTS if not ok]
    if fails:
        print("실패 항목: " + ", ".join(fails))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
