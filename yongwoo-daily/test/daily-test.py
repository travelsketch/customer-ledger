#!/usr/bin/env python3
"""Playwright 점검: 매일 일정 & 업로드 캘린더 (PWA + 구글 드라이브 모의 동기화)

- 모바일 390x844 / PC 1280x800 에서 UI·기능·레이아웃
- 일정·할 일·루틴·고정·상시 항목 수정(구글 캘린더 PATCH·용우일정표 파일 반영)
- 사진·영상·파일 첨부(자동 압축·IndexedDB·크게 보기·내려받기·삭제·되돌리기)
- 인쇄 / PDF 미리보기(하루·이번 달, @media print)
- 구글 드라이브(appDataFolder) 요청을 가로채 메모리 파일로 흉내내고,
  기기 두 대(폰·PC)의 변경이 병합되는지 확인한다.
"""
import functools
import http.server
import json
import os
import threading
import time
from urllib.parse import urlparse, parse_qs, unquote

from playwright.sync_api import sync_playwright
from PIL import Image

APP = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.abspath(os.path.dirname(__file__))
ART = os.path.join(OUT, ".test-artifacts")
PORT = 8931
URL = f"http://127.0.0.1:{PORT}/index.html"
FILE_NAME = "yongwoo-daily-sync.json"
SCHED_NAME = "yongwoo-schedule-sync.json"

# 점검용 첨부 파일 (사진·영상·문서)
PHOTO = os.path.join(ART, "test-photo.png")
VIDEO = os.path.join(ART, "test-video.mp4")
PDF = os.path.join(ART, "test-doc.pdf")
TEXT = os.path.join(ART, "test-note.txt")


def make_test_files():
    """사진은 자동 압축되는지 보려고 잡음(노이즈)이 많은 큰 PNG로 만든다."""
    os.makedirs(ART, exist_ok=True)
    if not os.path.exists(PHOTO) or os.path.getsize(PHOTO) < 1000000:
        w, h = 1800, 1200
        img = Image.frombytes("RGB", (w, h), os.urandom(w * h * 3))
        img.save(PHOTO)
    if not os.path.exists(VIDEO):
        open(VIDEO, "wb").write(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 4000)
    if not os.path.exists(PDF):
        open(PDF, "wb").write(
            b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
            b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
            b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Contents 4 0 R>>endobj\n"
            b"4 0 obj<</Length 44>>stream\n1 1 1 rg 0 0 200 200 re f\nendstream endobj\n"
            b"trailer<</Root 1 0 R>>\n%%EOF"
        )
    if not os.path.exists(TEXT):
        open(TEXT, "w", encoding="utf-8").write("점검용 메모 파일")

RESULTS = []

# 같은 브라우저에 이미 쓰고 있던 용우일정표 자료(localStorage)
SCHED_LOCAL = {
    "yongwooSchedule.events.v1": [
        {"id": "s9", "date": "2026-12-22", "endDate": "", "allDay": True, "start": "", "end": "",
         "title": "브라우저 일정표 일정", "memo": "", "color": "blue", "createdAt": 1, "updatedAt": 1,
         "deletedAt": 0, "gcalId": "", "gcalEventKey": "", "gcalUpdated": "", "gcalDirty": 0,
         "gcalAliasIds": []}
    ],
    "yongwooSchedule.sync.v1": {"rev": 1764800000000, "deleted": {}, "known": {"items": {"s9": 1}, "files": {}}},
}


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


# ── 구글(드라이브 · 캘린더) 흉내 ────────────────────────────────────
class FakeDrive:
    """드라이브 앱 전용 공간(파일 여러 개)과 구글 캘린더(primary)를 메모리에서 흉내냅니다."""

    def __init__(self):
        self.files = {}          # 이름 -> {"id","payload","modifiedTime"}
        self.uploads = 0
        self.events = {}         # gcalId -> 구글 일정
        self.cal_posts = []
        self.cal_patches = []
        self.cal_deletes = []
        self.cal_lists = 0
        self.perm_denied = False
        self.seq = 0

    # 기존 점검에서 쓰던 이름 그대로
    @property
    def file_id(self):
        f = self.files.get(FILE_NAME)
        return f["id"] if f else None

    def _json(self, name):
        f = self.files.get(name)
        if not f:
            return None
        p = f.get("payload")
        if p is None:
            return None
        if isinstance(p, (dict, list)):
            return p
        try:
            return json.loads(p)
        except Exception:  # noqa: BLE001
            return None

    def record(self):
        return self._json(FILE_NAME)

    def sched(self):
        return self._json(SCHED_NAME)

    def seed_sched(self, payload):
        self.files[SCHED_NAME] = {"id": "file-sched-1", "payload": payload,
                                  "modifiedTime": "2026-12-04T00:00:00.000Z"}

    def seed_cal(self, items):
        for it in items:
            self.events[it["id"]] = json.loads(json.dumps(it))


def multipart_json(body):
    """multipart/related 본문에서 마지막 JSON 조각만 꺼낸다."""
    parts = body.split("\r\n\r\n")
    tail = parts[-1]
    return tail.rsplit("\r\n--", 1)[0]


def multipart_meta(body):
    head = body.split("\r\n\r\n")[0]
    try:
        return json.loads(head)
    except Exception:  # noqa: BLE001
        return {}


def install_drive(ctx, store):
    cors = {
        "access-control-allow-origin": "*",
        "access-control-allow-headers": "*",
        "access-control-allow-methods": "GET,POST,PATCH,PUT,DELETE,OPTIONS",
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
        q = parse_qs(u.query)
        if method == "OPTIONS":
            route.fulfill(status=204, headers=cors)
            return

        # ── 구글 캘린더(primary) ──
        if "/calendar/v3/calendars/primary/events" in path:
            if store.perm_denied:
                route.fulfill(status=403, headers=cors, content_type="application/json",
                              body=json.dumps({"error": {"code": 403,
                                                         "message": "Request had insufficient authentication scopes.",
                                                         "errors": [{"reason": "insufficientPermissions"}]}}))
                return
            rest = path.split("/events")[-1].strip("/")
            if not rest:
                if method == "GET":
                    store.cal_lists += 1
                    route.fulfill(status=200, headers=cors, content_type="application/json",
                                  body=json.dumps({"items": list(store.events.values())}))
                    return
                if method == "POST":
                    body = json.loads(request.post_data or "{}")
                    store.seq += 1
                    gid = "gnew%d" % store.seq
                    ev = {"id": gid, "status": "confirmed", "summary": body.get("summary", ""),
                          "start": body.get("start", {}), "end": body.get("end", {}),
                          "updated": "U" + gid}
                    store.events[gid] = ev
                    store.cal_posts.append(json.loads(json.dumps(ev)))
                    route.fulfill(status=200, headers=cors, content_type="application/json",
                                  body=json.dumps(ev))
                    return
            else:
                gid = unquote(rest)
                if method == "PATCH":
                    body = json.loads(request.post_data or "{}")
                    cur = store.events.get(gid)
                    if not cur:
                        route.fulfill(status=404, headers=cors, content_type="application/json", body="{}")
                        return
                    for k in ("summary", "start", "end"):
                        if k in body:
                            cur[k] = body[k]
                    cur["updated"] = "U%s-p%d" % (gid, len(store.cal_patches) + 1)
                    store.cal_patches.append({"id": gid, "body": body})
                    route.fulfill(status=200, headers=cors, content_type="application/json",
                                  body=json.dumps(cur))
                    return
                if method == "DELETE":
                    if gid not in store.events:
                        route.fulfill(status=410, headers=cors)
                        return
                    del store.events[gid]
                    store.cal_deletes.append(gid)
                    route.fulfill(status=204, headers=cors)
                    return
                if method == "GET":
                    route.fulfill(status=200 if gid in store.events else 404, headers=cors,
                                  content_type="application/json",
                                  body=json.dumps(store.events.get(gid, {})))
                    return
            route.fulfill(status=404, headers=cors, content_type="application/json", body="{}")
            return

        # ── 드라이브(앱 전용 공간) ──
        if path.endswith("/drive/v3/files") and method == "GET":
            name_q = q.get("q", [""])[0]
            files = []
            for name, f in store.files.items():
                if not f.get("id"):
                    continue
                if name_q and name not in name_q:
                    continue
                files.append({"id": f["id"], "name": name,
                              "modifiedTime": f.get("modifiedTime", "2026-12-04T00:00:00.000Z"),
                              "size": str(len(str(f.get("payload") or "")))})
            route.fulfill(status=200, headers=cors, content_type="application/json",
                          body=json.dumps({"files": files}))
            return
        if path.endswith("/upload/drive/v3/files") and method == "POST":
            body = request.post_data or ""
            meta = multipart_meta(body)
            name = meta.get("name") or FILE_NAME
            text = multipart_json(body)
            fid = store.files.get(name, {}).get("id") or ("file-%d" % (len(store.files) + 1))
            store.files[name] = {"id": fid, "payload": text, "modifiedTime": "2026-12-04T00:00:01.000Z"}
            store.uploads += 1
            route.fulfill(status=200, headers=cors, content_type="application/json",
                          body=json.dumps({"id": fid}))
            return
        if "/upload/drive/v3/files/" in path and method in ("PATCH", "PUT"):
            fid = path.rsplit("/", 1)[-1]
            text = request.post_data or ""
            for _name, f in store.files.items():
                if f.get("id") == fid:
                    f["payload"] = text
                    f["modifiedTime"] = "2026-12-04T00:00:0%d.000Z" % (2 + store.uploads % 7)
                    break
            store.uploads += 1
            route.fulfill(status=200, headers=cors, content_type="application/json",
                          body=json.dumps({"id": fid}))
            return
        if "alt=media" in (u.query or ""):
            fid = path.rsplit("/", 1)[-1]
            text = ""
            for _name, f in store.files.items():
                if f.get("id") == fid:
                    p = f.get("payload")
                    text = p if isinstance(p, str) else json.dumps(p, ensure_ascii=False)
                    break
            route.fulfill(status=200, headers=cors, content_type="application/json", body=text)
            return
        route.fulfill(status=404, headers=cors, content_type="application/json", body="{}")

    ctx.route("https://www.googleapis.com/**", handle)


GIS_STUB = """
window.google = { accounts: { oauth2: {
  initTokenClient: function(cfg){
    window.__gisScopes = (window.__gisScopes || []).concat([String(cfg.scope || '')]);
    return { requestAccessToken: function(o){
      window.__gisAsks = (window.__gisAsks || 0) + 1;
      window.__gisPrompts = (window.__gisPrompts || []).concat([(o && o.prompt) || '']);
      setTimeout(function(){ cfg.callback({ access_token: 'fake-token', expires_in: 3600,
        scope: 'https://www.googleapis.com/auth/drive.appdata https://www.googleapis.com/auth/calendar.events' }); }, 30);
    } };
  }
} } };
"""


def open_page(ctx, store, record_requests=None, seed_local=None):
    install_drive(ctx, store)
    page = ctx.new_page()
    page.add_init_script(GIS_STUB)
    if seed_local:
        js = "try{"
        for k, v in seed_local.items():
            val = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
            js += "localStorage.setItem(%s, %s);" % (json.dumps(k), json.dumps(val, ensure_ascii=False))
        js += "}catch(e){}"
        page.add_init_script(js)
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


IDB_READ = """() => new Promise((resolve) => {
  const rq = indexedDB.open('yongwooDailyFiles', 1);
  rq.onsuccess = () => {
    const db = rq.result;
    if (!db.objectStoreNames.contains('files')) { resolve([]); return; }
    const r = db.transaction('files', 'readonly').objectStore('files').getAll();
    r.onsuccess = () => resolve((r.result || []).map(a => ({
      id: a.id, name: a.name, type: a.type, size: a.size, kind: a.kind, date: a.date,
      w: a.width || 0, h: a.height || 0, blobSize: (a.blob && a.blob.size) || 0
    })));
    r.onerror = () => resolve([]);
  };
  rq.onerror = () => resolve([]);
})"""


def idb_files(page):
    try:
        return page.evaluate(IDB_READ)
    except Exception:  # noqa: BLE001
        return []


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
    check(f"[{label}] 페이지 제목", page.title() == "용우매일일정표", page.title())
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

    # 8-2. ✏️ 일정 · 할 일 · 루틴 · 고정 일정 · 상시 항목 수정
    page.click('.cell[data-date="2026-12-14"]')
    page.wait_for_timeout(180)
    page.fill("#evTime", "09:30")
    page.fill("#evText", "수정 전 일정")
    page.click('#evForm button[type="submit"]')
    page.wait_for_timeout(200)
    check(f"[{label}] 수정 버튼 있음", page.locator('#eventList .ev:has-text("수정 전 일정") .edit').count() == 1)
    page.click('#eventList .ev:has-text("수정 전 일정") .edit')
    page.wait_for_timeout(220)
    check(f"[{label}] 일정 수정 시트 열림", page.locator("#editSheet").is_visible())
    check(f"[{label}] 수정 시트 제목", txt(page, "#editTitle") == "일정 수정", txt(page, "#editTitle"))
    check(f"[{label}] 기존 시간·제목 불러옴", page.input_value("#editTime") == "09:30"
          and page.input_value("#editText") == "수정 전 일정",
          [page.input_value("#editTime"), page.input_value("#editText")])
    page.fill("#editText", "수정한 일정")
    page.fill("#editTime", "11:15")
    page.fill("#editMemo", "메모 저장 확인")
    page.click("#editSave")
    page.wait_for_timeout(280)
    row = txt(page, "#eventList")
    check(f"[{label}] 일정 제목·시간 수정", "수정한 일정" in row and "11:15" in row and "수정 전 일정" not in row, row)
    check(f"[{label}] 일정 메모 표시", "메모 저장 확인" in row, row)
    check(f"[{label}] 수정 시트 닫힘", not page.locator("#editSheet").is_visible())
    ev_raw = day_events(page, "2026-12-14")
    check(f"[{label}] 수정 내용 기기 저장", any(e["text"] == "수정한 일정" and e.get("memo") == "메모 저장 확인"
                                                and e.get("time") == "11:15" for e in ev_raw), ev_raw)

    # 그날만 할 일 수정
    page.fill("#todoText", "수정 전 할 일")
    page.click('#todoForm button[type="submit"]')
    page.wait_for_timeout(180)
    page.click('#todoList .check-item:has-text("수정 전 할 일") .edit')
    page.wait_for_timeout(220)
    check(f"[{label}] 할 일 수정 시트", txt(page, "#editTitle") == "할 일 수정", txt(page, "#editTitle"))
    page.fill("#editText", "수정한 할 일")
    page.click("#editSave")
    page.wait_for_timeout(250)
    check(f"[{label}] 할 일 수정 저장", "수정한 할 일" in txt(page, "#todoList") and "수정 전 할 일" not in txt(page, "#todoList"),
          txt(page, "#todoList"))

    # 업로드 루틴 이름 수정 (확인 뒤 원래 이름으로 되돌린다)
    page.click('#routineList .check-item:has-text("유튜브") .edit')
    page.wait_for_timeout(220)
    check(f"[{label}] 루틴 수정 시트", txt(page, "#editTitle") == "업로드 루틴 수정", txt(page, "#editTitle"))
    page.fill("#editText", "유튜브 수정")
    page.click("#editSave")
    page.wait_for_timeout(250)
    check(f"[{label}] 루틴 이름 수정", "유튜브 수정" in txt(page, "#routineList"), txt(page, "#routineList"))
    page.click('#routineList .check-item:has-text("유튜브 수정") .edit')
    page.wait_for_timeout(220)
    page.fill("#editText", "유튜브")
    page.click("#editSave")
    page.wait_for_timeout(250)
    check(f"[{label}] 루틴 이름 되돌림", "유튜브 수정" not in txt(page, "#routineList") and "유튜브" in txt(page, "#routineList"),
          txt(page, "#routineList"))

    # 고정 일정 수정
    page.click("#fixedManageBtn")
    page.wait_for_timeout(150)
    page.fill("#fxTime", "08:10")
    page.fill("#fxText", "고정 수정 전")
    page.click('#fxForm button[type="submit"]')
    page.wait_for_timeout(200)
    page.click('#fxList .manage-item:has-text("고정 수정 전") .edit')
    page.wait_for_timeout(220)
    check(f"[{label}] 고정 일정 수정 시트", txt(page, "#editTitle") == "고정 일정 수정"
          and page.locator("#editDaysWrap").is_visible(), txt(page, "#editTitle"))
    page.fill("#editText", "고정 수정 후")
    page.fill("#editTime", "07:45")
    page.click("#editSave")
    page.wait_for_timeout(280)
    check(f"[{label}] 고정 일정 수정 저장", "고정 수정 후" in txt(page, "#fxList") and "07:45" in txt(page, "#fxList"),
          txt(page, "#fxList"))
    check(f"[{label}] 고정 일정 화면 반영", "고정 수정 후" in txt(page, "#fixedList") and "07:45" in txt(page, "#fixedList"),
          txt(page, "#fixedList"))
    page.click('#fxList .manage-item:has-text("고정 수정 후") .del')
    page.wait_for_timeout(200)
    page.click("#fixedManageBtn")
    page.wait_for_timeout(150)

    # 상시 체크리스트 수정
    page.fill("#alwaysText", "상시 수정 전")
    page.click('#alwaysForm button[type="submit"]')
    page.wait_for_timeout(180)
    page.click('#alwaysList .check-item:has-text("상시 수정 전") .edit')
    page.wait_for_timeout(220)
    page.fill("#editText", "상시 수정 후")
    page.click("#editSave")
    page.wait_for_timeout(250)
    check(f"[{label}] 상시 항목 수정", "상시 수정 후" in txt(page, "#alwaysList"), txt(page, "#alwaysList"))
    page.click('#alwaysList .check-item:has-text("상시 수정 후") .del')
    page.wait_for_timeout(200)

    # 8-3. 📷 이날 사진 · 영상 · 파일 첨부 (IndexedDB)
    check(f"[{label}] 사진/영상·파일 버튼", page.locator('[data-act="pick-media"]').count() == 1
          and page.locator('[data-act="pick-file"]').count() == 1
          and page.locator('[data-act="pick-cam"]').count() == 1)
    check(f"[{label}] 촬영 입력 capture 지원", page.get_attribute("#camPick", "capture") == "environment"
          and "video" in (page.get_attribute("#camPick", "accept") or ""), page.get_attribute("#camPick", "accept"))
    page.set_input_files("#mediaPick", PHOTO)
    ok = wait_until(page, lambda: page.locator("#attGrid .att-tile").count() == 1, 15)
    check(f"[{label}] 사진 첨부", ok and txt(page, "#attCount") == "1개", txt(page, "#attCount"))
    check(f"[{label}] 사진 썸네일", page.locator("#attGrid img.att-thumb").count() == 1)
    recs = idb_files(page)
    shot = next((r for r in recs if r.get("kind") == "photo"), None)
    check(f"[{label}] 사진 자동 압축(1600px·JPEG)", bool(shot) and shot["name"].lower().endswith(".jpg")
          and max(shot["w"], shot["h"]) <= 1600 and shot["blobSize"] < os.path.getsize(PHOTO),
          shot)
    page.set_input_files("#mediaPick", VIDEO)
    ok = wait_until(page, lambda: page.locator("#attGrid .att-tile").count() == 2, 15)
    check(f"[{label}] 영상 첨부", ok and "test-video.mp4" in txt(page, "#attGrid") and "영상" in txt(page, "#attGrid"),
          txt(page, "#attGrid"))
    page.set_input_files("#filePick", [PDF, TEXT])
    ok = wait_until(page, lambda: page.locator("#attGrid .att-tile").count() == 4, 15)
    check(f"[{label}] 문서 파일 첨부 2개", ok and txt(page, "#attCount") == "4개", txt(page, "#attCount"))
    recs = idb_files(page)
    check(f"[{label}] IndexedDB(yongwooDailyFiles) 보관", len(recs) == 4
          and all(r.get("blobSize", 0) > 0 for r in recs), recs)
    check(f"[{label}] 파일 이름·크기 표시", "test-doc.pdf" in txt(page, "#attGrid") and "test-note.txt" in txt(page, "#attGrid")
          and "KB" in txt(page, "#attGrid"), txt(page, "#attGrid"))
    check(f"[{label}] 날짜 패널 첨부 개수 배지", "4" in txt(page, "#dayFlags"), txt(page, "#dayFlags"))

    # 크게 보기 + 내려받기
    page.locator("#attGrid .att-tile").first.locator(".att-open").click()
    page.wait_for_timeout(350)
    check(f"[{label}] 사진 크게 보기", page.locator("#attViewer").is_visible()
          and page.locator("#viewBody img").count() == 1, txt(page, "#viewName"))
    with page.expect_download() as dl_info:
        page.click("#viewFoot a.main")
    check(f"[{label}] 사진 내려받기", dl_info.value.suggested_filename.lower().endswith(".jpg"),
          dl_info.value.suggested_filename)
    page.click('[data-act="view-close"]')
    page.wait_for_timeout(200)
    check(f"[{label}] 크게 보기 닫힘", not page.locator("#attViewer").is_visible())

    # 영상·문서 미리보기
    page.locator('#attGrid .att-tile:has-text("test-video.mp4") .att-open').click()
    page.wait_for_timeout(300)
    check(f"[{label}] 영상 재생 화면", page.locator("#viewBody video").count() == 1)
    page.click('[data-act="view-close"]')
    page.wait_for_timeout(150)
    page.locator('#attGrid .att-tile:has-text("test-doc.pdf") .att-open').click()
    page.wait_for_timeout(300)
    check(f"[{label}] PDF 미리보기", page.locator("#viewBody iframe").count() == 1)
    page.click('[data-act="view-close"]')
    page.wait_for_timeout(150)

    # 삭제 + 6초 되돌리기
    page.locator("#attGrid .att-tile").first.locator(".att-x").click()
    ok = wait_until(page, lambda: page.locator("#attGrid .att-tile").count() == 3, 8)
    check(f"[{label}] 첨부 삭제", ok and txt(page, "#attCount") == "3개", txt(page, "#attCount"))
    page.click("#toastUndo")
    ok = wait_until(page, lambda: page.locator("#attGrid .att-tile").count() == 4, 8)
    check(f"[{label}] 첨부 삭제 되돌리기", ok and txt(page, "#attCount") == "4개", txt(page, "#attCount"))
    check(f"[{label}] 첨부 후 콘솔 오류 0", len(errors["console"]) == 0, errors["console"])

    # 8-4. 🖨️ 인쇄 / PDF 미리보기
    page.click('[data-act="print-open"]')
    page.wait_for_timeout(400)
    check(f"[{label}] 인쇄 미리보기 열림", page.locator("#printModal").is_visible())
    check(f"[{label}] A4 종이 미리보기", page.locator("#printPreview .paper").count() == 1)
    pv = txt(page, "#printPreview")
    check(f"[{label}] 하루 인쇄 내용(날짜·일정·메모)", "2026년 12월 14일" in pv and "수정한 일정" in pv
          and "메모 저장 확인" in pv, pv[:240])
    check(f"[{label}] 하루 인쇄에 할 일·체크", "수정한 할 일" in pv and "유튜브" in pv, pv[:240])
    check(f"[{label}] 하루 인쇄에 첨부 목록", "test-doc.pdf" in pv and "사진" in pv, pv[-240:])
    page.click('[data-act="print-scope"][data-scope="month"]')
    page.wait_for_timeout(400)
    check(f"[{label}] 이번 달 전체 표", page.locator("#printPreview .pp-cal").count() == 1
          and page.locator("#printPreview .pp-cal td").count() >= 28,
          page.locator("#printPreview .pp-cal td").count())
    check(f"[{label}] 월간 인쇄 제목", "2026년 12월 일정표" in txt(page, "#printPreview"), txt(page, "#printPreview")[:160])
    check(f"[{label}] 월간 일정 모아보기", "이 달의 일정 모아보기" in txt(page, "#printPreview"))
    page.click('[data-act="print-scope"][data-scope="day"]')
    page.wait_for_timeout(350)
    w_fit = page.evaluate("() => document.querySelector('#printPreview .paper').getBoundingClientRect().width")
    page.click("#printZoom")
    page.wait_for_timeout(300)
    w_big = page.evaluate("() => document.querySelector('#printPreview .paper').getBoundingClientRect().width")
    check(f"[{label}] 미리보기 크게 보기", w_big >= w_fit - 1 and w_big > 700, [w_fit, w_big])
    page.click("#printZoom")
    page.wait_for_timeout(300)
    w_back = page.evaluate("() => document.querySelector('#printPreview .paper').getBoundingClientRect().width")
    check(f"[{label}] 미리보기 화면 맞춤", abs(w_back - w_fit) < 4, [w_fit, w_back])
    page.uncheck("#printChecks")
    page.wait_for_timeout(300)
    check(f"[{label}] 체크 항목 빼기", "매일 업로드" not in txt(page, "#printPreview"), txt(page, "#printPreview")[:200])
    page.check("#printChecks")
    page.wait_for_timeout(300)
    check(f"[{label}] 체크 항목 포함", "매일 업로드" in txt(page, "#printPreview"))
    page.evaluate("window.__printed = 0; window.print = function(){ window.__printed += 1; }; 0")
    page.click("#printGo")
    page.wait_for_timeout(400)
    check(f"[{label}] 인쇄 버튼이 인쇄 창 호출", page.evaluate("() => window.__printed") == 1,
          page.evaluate("() => window.__printed"))
    check(f"[{label}] 인쇄용 본문 채움", page.locator("#printRoot .paper").count() == 1
          and "용우매일일정표" in txt(page, "#printRoot"))
    page.emulate_media(media="print")
    page.wait_for_timeout(250)
    pst = page.evaluate("""() => ({
        main: getComputedStyle(document.querySelector('main')).display,
        root: getComputedStyle(document.querySelector('#printRoot')).display,
        modal: getComputedStyle(document.querySelector('#printModal')).display,
        appbar: getComputedStyle(document.querySelector('.appbar')).display
      })""")
    check(f"[{label}] @media print 에서 앱 UI 숨김", pst["main"] == "none" and pst["appbar"] == "none"
          and pst["modal"] == "none", pst)
    check(f"[{label}] @media print 에서 종이만 표시", pst["root"] == "block", pst)
    page.screenshot(path=os.path.join(OUT, f"preview-print-{'mobile' if mobile else 'pc'}.png"), full_page=False)
    pdf_path = os.path.join(OUT, f"preview-print-{'mobile' if mobile else 'pc'}.pdf")
    page.pdf(path=pdf_path, prefer_css_page_size=True, print_background=True)
    check(f"[{label}] A4 PDF 파일 생성", os.path.exists(pdf_path) and os.path.getsize(pdf_path) > 5000,
          os.path.getsize(pdf_path) if os.path.exists(pdf_path) else 'none')
    page.emulate_media(media="screen")
    page.wait_for_timeout(150)
    page.click('[data-act="print-close"]')
    page.wait_for_timeout(200)
    check(f"[{label}] 인쇄 미리보기 닫힘", not page.locator("#printModal").is_visible())

    # 9. 동기화 표시 초기 상태
    check(f"[{label}] 연동 버튼 기본 제목", txt(page, "#driveTitle") == "구글 연동(드라이브·캘린더)", txt(page, "#driveTitle"))
    check(f"[{label}] 헤더 이름 용우매일일정표", "용우매일일정표" in txt(page, ".brand-tx h1"), txt(page, ".brand-tx h1"))
    check(f"[{label}] 부제 매일 일정 & 업로드 캘린더", "매일 일정 & 업로드 캘린더" in txt(page, ".brand-tx p"), txt(page, ".brand-tx p"))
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
    check(f"[{label}] 연결된 제목", txt(page, "#driveTitle") == "구글 연동됨", txt(page, "#driveTitle"))
    check(f"[{label}] 캘린더·일정표 동기화 표시",
          "구글 캘린더·용우일정표" in txt(page, "#driveSub"), txt(page, "#driveSub"))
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

    # 13-2. 수정한 내용도 드라이브에 반영
    page.click('.cell[data-date="2026-12-14"]')
    page.wait_for_timeout(180)
    page.click('#eventList .ev:has-text("수정한 일정") .edit')
    page.wait_for_timeout(220)
    page.fill("#editText", "수정한 일정(저장 확인)")
    page.click("#editSave")
    ok = wait_until(page, lambda: any(e["text"] == "수정한 일정(저장 확인)"
                                      for e in (store.record()["days"].get("2026-12-14") or {}).get("events", [])), 12)
    check(f"[{label}] 수정 내용 드라이브 반영", ok,
          (store.record()["days"].get("2026-12-14") or {}).get("events"))
    check(f"[{label}] 수정 뒤에도 일정 한 건",
          len([e for e in (store.record()["days"].get("2026-12-14") or {}).get("events", [])
               if e["text"].startswith("수정한 일정")]) == 1,
          (store.record()["days"].get("2026-12-14") or {}).get("events"))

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
    # 15-2. 새로고침해도 첨부(IndexedDB) 유지
    page.click('.cell[data-date="2026-12-14"]')
    ok = wait_until(page, lambda: page.locator("#attGrid .att-tile").count() == 4, 12)
    check(f"[{label}] 새로고침 후 첨부 유지", ok and txt(page, "#attCount") == "4개", txt(page, "#attCount"))
    check(f"[{label}] 새로고침 후 썸네일 복구", page.locator("#attGrid img.att-thumb").count() == 1)
    man = page.evaluate("""async () => {
        const r = await fetch('./manifest.json'); return [r.status, (await r.json()).short_name];
      }""")
    check(f"[{label}] manifest 200 / 이름", man[0] == 200 and man[1] == "용우매일일정표", man)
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
    # 일부러 인터넷을 끊거나 새로고침할 때 중단된 구글 API 요청과,
    # 첨부 내려받기에서 blob: 주소를 받은 뒤 끊기는 요청은 실패로 세지 않는다
    hard_fail = [u for u in errors["failed"]
                 if not (((u.startswith("https://www.googleapis.com")
                          or u.startswith("https://accounts.google.com")) and "ERR_ABORTED" in u)
                         or (u.startswith("blob:") and "ERR_ABORTED" in u))]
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
    store.files[FILE_NAME]["payload"] = json.dumps(rec, ensure_ascii=False)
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


# ── 구글 캘린더 · 용우일정표 양방향 연동 ────────────────────────────
def run_calendar(p):
    print("\n===== 구글 캘린더 · 용우일정표 연동 =====", flush=True)
    store = FakeDrive()
    # 구글 캘린더에 이미 있던 일정 (종일 / 여러 날 종일 / 한국시각 14:00 / 일정표와 같은 gcalId)
    store.seed_cal([
        {"id": "g1", "status": "confirmed", "summary": "종일 행사", "updated": "U1",
         "start": {"date": "2026-12-08"}, "end": {"date": "2026-12-09"}},
        {"id": "g2", "status": "confirmed", "summary": "이틀 출장", "updated": "U2",
         "start": {"date": "2026-12-11"}, "end": {"date": "2026-12-13"}},
        {"id": "g3", "status": "confirmed", "summary": "오후 미팅", "updated": "U3",
         "start": {"dateTime": "2026-12-10T05:00:00Z"}, "end": {"dateTime": "2026-12-10T06:00:00Z"}},
        {"id": "g4", "status": "confirmed", "summary": "거래처 방문", "updated": "U4",
         "start": {"date": "2026-12-15"}, "end": {"date": "2026-12-16"}},
    ])
    # 용우일정표가 드라이브에 두는 파일 (첨부 files 포함 — 그대로 보존되어야 함)
    store.seed_sched({
        "app": "yongwoo-schedule", "version": 1, "rev": 1764800000000,
        "items": [
            {"kind": "event", "id": "s1", "date": "2026-12-10", "endDate": "", "allDay": False,
             "start": "09:00", "end": "10:00", "title": "일정표 회의", "memo": "", "color": "blue",
             "createdAt": 1, "updatedAt": 1, "deletedAt": 0, "gcalId": "", "gcalEventKey": "",
             "gcalUpdated": "", "gcalDirty": 0, "gcalAliasIds": [], "upd": 1},
            {"kind": "event", "id": "s2", "date": "2026-12-15", "endDate": "", "allDay": True,
             "start": "", "end": "", "title": "거래처 방문", "memo": "", "color": "green",
             "createdAt": 1, "updatedAt": 1, "deletedAt": 0, "gcalId": "g4", "gcalEventKey": "",
             "gcalUpdated": "U4", "gcalDirty": 0, "gcalAliasIds": [], "upd": 1},
            {"kind": "event", "id": "s3", "date": "2026-12-20", "endDate": "2026-12-21", "allDay": True,
             "start": "", "end": "", "title": "향우회 행사", "memo": "", "color": "purple",
             "createdAt": 1, "updatedAt": 1, "deletedAt": 0, "gcalId": "", "gcalEventKey": "",
             "gcalUpdated": "", "gcalDirty": 0, "gcalAliasIds": [], "upd": 1},
        ],
        "files": [{"id": "att1", "eventId": "s1", "name": "자료.pdf", "type": "application/pdf",
                   "size": 3, "kind": "file", "createdAt": 1, "data": "QUJD"}],
        "deleted": {},
    })

    browser = p.chromium.launch()
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
        has_touch=True, locale="ko-KR", timezone_id="Asia/Seoul", accept_downloads=True,
    )
    page, errors = open_page(ctx, store, seed_local=SCHED_LOCAL)

    def add(ds, text, t=""):
        page.click(f'.cell[data-date="{ds}"]')
        page.wait_for_timeout(120)
        page.fill("#evTime", t)
        page.fill("#evText", text)
        page.click('#evForm button[type="submit"]')
        page.wait_for_timeout(240)

    # 0) 연결 전 — 이 기기에만 있는 일정 두 건
    add("2026-12-17", "기기에만 있던 일정")
    add("2026-12-10", "오후 미팅", "14:00")
    check("[연동] 연결 전에는 구글 표시 없음", "구글" not in txt(page, "#eventList"), txt(page, "#eventList"))
    check("[연동] 연결 전에는 일정표 파일을 고치지 않음",
          (store.sched() or {}).get("rev") == 1764800000000, (store.sched() or {}).get("rev"))

    page.click('.cell[data-date="2026-12-22"]')
    page.wait_for_timeout(180)
    check("[연동] 같은 브라우저 일정표 자료 표시",
          "브라우저 일정표 일정" in txt(page, "#eventList"), txt(page, "#eventList"))

    # 1) 연결 — 한 번의 동의로 드라이브 + 캘린더
    page.click("#driveBtn")
    page.wait_for_timeout(150)
    page.click("#driveConnect")
    ok = wait_until(page, lambda: txt(page, "#drivePill") in ("캘린더됨", "동기화됨"), 20)
    check("[연동] 연결 완료", ok, txt(page, "#drivePill"))
    scopes = page.evaluate("() => window.__gisScopes || []")
    check("[연동] 한 번에 드라이브+캘린더 동의",
          bool(scopes) and "drive.appdata" in scopes[0] and "calendar.events" in scopes[0], scopes)
    check("[연동] 연결 시 동의 화면", "consent" in page.evaluate("() => window.__gisPrompts || []"),
          page.evaluate("() => window.__gisPrompts || []"))

    # 2) 구글 → 앱 (종일·여러 날·시간)
    wait_until(page, lambda: page.locator('.cell[data-date="2026-12-08"] .dot.g').count() == 1, 15)
    check("[연동] 달력에 구글 점", page.locator('.cell[data-date="2026-12-08"] .dot.g').count() == 1)
    page.click('.cell[data-date="2026-12-08"]')
    page.wait_for_timeout(200)
    t = txt(page, "#eventList")
    check("[연동] 구글 종일 일정 표시", "종일 행사" in t, t)
    check("[연동] 📅 구글 배지", "📅 구글" in t, t)
    check("[연동] 종일 표시", "종일" in t, t)
    page.click('.cell[data-date="2026-12-11"]')
    page.wait_for_timeout(180)
    check("[연동] 여러 날 종일(첫날)", "이틀 출장" in txt(page, "#eventList"), txt(page, "#eventList"))
    page.click('.cell[data-date="2026-12-12"]')
    page.wait_for_timeout(180)
    check("[연동] 여러 날 종일(끝나는 날)", "이틀 출장" in txt(page, "#eventList"), txt(page, "#eventList"))
    page.click('.cell[data-date="2026-12-10"]')
    page.wait_for_timeout(180)
    t = txt(page, "#eventList")
    check("[연동] 시간 일정 한국시각(14:00)", "오후 미팅" in t and "14:00" in t, t)
    check("[연동] 같은 날·제목 일정은 한 줄",
          page.locator('#eventList .ev:has-text("오후 미팅")').count() == 1, t)
    evs = day_events(page, "2026-12-10")
    check("[연동] 기존 일정이 gcalId로 이어짐",
          any(e["text"] == "오후 미팅" and e.get("gcalId") == "g3" for e in evs), evs)

    # 3) 용우일정표 → 앱
    check("[연동] 용우일정표 일정 표시", "일정표 회의" in t, t)
    check("[연동] 🗓️ 일정표 배지", "🗓️ 일정표" in t, t)
    check("[연동] 달력에 일정표 점", page.locator('.cell[data-date="2026-12-10"] .dot.s').count() == 1)
    page.click('.cell[data-date="2026-12-20"]')
    page.wait_for_timeout(180)
    check("[연동] 일정표 여러 날(첫날)", "향우회 행사" in txt(page, "#eventList"), txt(page, "#eventList"))
    page.click('.cell[data-date="2026-12-21"]')
    page.wait_for_timeout(180)
    check("[연동] 일정표 여러 날(둘째 날)", "향우회 행사" in txt(page, "#eventList"), txt(page, "#eventList"))
    page.click('.cell[data-date="2026-12-15"]')
    page.wait_for_timeout(180)
    check("[연동] 같은 gcalId 일정은 일정표와 한 줄",
          page.locator('#eventList .ev:has-text("거래처 방문")').count() == 1, txt(page, "#eventList"))

    # 4) 기기에만 있던 일정 올리기
    page.click("#driveBtn")
    page.wait_for_timeout(220)
    check("[연동] 기기에만 있는 일정 올리기 버튼", page.locator("#gcalLegacy").is_visible())
    check("[연동] 올리기 버튼에 개수 표시", "1개" in txt(page, "#gcalLegacy"), txt(page, "#gcalLegacy"))
    page.click("#gcalLegacy")
    ok = wait_until(page, lambda: any(x["summary"] == "기기에만 있던 일정" for x in store.cal_posts), 15)
    check("[연동] 기존 일정을 캘린더로 올림", ok, [x["summary"] for x in store.cal_posts])
    ok = wait_until(page, lambda: any(e.get("gcalId") for e in day_events(page, "2026-12-17")), 12)
    check("[연동] 올린 일정에 gcalId 저장", ok, day_events(page, "2026-12-17"))

    # 5) 앱 → 구글 (종일·시간) + 용우일정표 파일
    add("2026-12-16", "새 일정")
    ok = wait_until(page, lambda: any(x["summary"] == "새 일정" for x in store.cal_posts), 12)
    check("[연동] 새 일정 POST", ok, [x["summary"] for x in store.cal_posts])
    posted = [x for x in store.cal_posts if x["summary"] == "새 일정"][-1] if ok else {}
    check("[연동] 시간 없으면 종일 일정",
          posted.get("start") == {"date": "2026-12-16"} and posted.get("end") == {"date": "2026-12-17"}, posted)
    ok = wait_until(page, lambda: any(e.get("gcalId") for e in day_events(page, "2026-12-16")), 10)
    check("[연동] 새 일정에 gcalId 저장", ok, day_events(page, "2026-12-16"))
    check("[연동] 화면에 📅 구글 배지", "📅 구글" in txt(page, "#eventList"), txt(page, "#eventList"))

    add("2026-12-16", "시간 일정", "15:30")
    ok = wait_until(page, lambda: any(x["summary"] == "시간 일정" for x in store.cal_posts), 12)
    posted = [x for x in store.cal_posts if x["summary"] == "시간 일정"][-1] if ok else {}
    check("[연동] 시간 일정 POST(+09:00 · 1시간)",
          posted.get("start", {}).get("dateTime") == "2026-12-16T15:30:00+09:00"
          and posted.get("end", {}).get("dateTime") == "2026-12-16T16:30:00+09:00", posted)

    # 고정 일정(요일 반복)은 구글 캘린더·일정표를 어지럽히지 않도록 올리지 않는다
    page.click("#fixedManageBtn")
    page.wait_for_timeout(150)
    page.fill("#fxTime", "07:30")
    page.fill("#fxText", "고정 루틴")
    page.click('#fxForm button[type="submit"]')
    page.wait_for_timeout(1800)
    check("[연동] 고정 일정은 구글에 올리지 않음",
          not any(x["summary"] == "고정 루틴" for x in store.cal_posts), [x["summary"] for x in store.cal_posts])
    page.click("#fixedManageBtn")
    page.wait_for_timeout(150)

    ok = wait_until(page, lambda: store.sched() is not None
                    and any(str(i.get("id", "")).startswith("dly-") for i in store.sched()["items"]), 12)
    sch = store.sched() or {}
    dly = [i for i in sch.get("items", []) if str(i.get("id", "")).startswith("dly-")]
    check("[연동] 용우일정표 파일에 일정 보탬", ok and bool(dly), [i.get("title") for i in dly])
    item = next((i for i in dly if i.get("title") == "새 일정"), None)
    check("[연동] 일정표 schema 그대로",
          bool(item) and item.get("kind") == "event" and item.get("allDay") is True
          and item.get("color") == "blue" and "createdAt" in item and "upd" in item
          and item.get("date") == "2026-12-16", item)
    check("[연동] 일정표 기존 일정·첨부 보존",
          any(i.get("id") == "s1" for i in sch.get("items", []))
          and bool(sch.get("files")) and sch["files"][0].get("data") == "QUJD", sch.get("files"))
    check("[연동] 고정 일정은 일정표에도 넣지 않음",
          not any(i.get("title") == "고정 루틴" for i in sch.get("items", [])), [i.get("title") for i in sch.get("items", [])])
    check("[연동] 구글에서 받은 일정은 일정표로 보내지 않음",
          not any(i.get("title") in ("종일 행사", "이틀 출장") for i in dly), [i.get("title") for i in dly])
    check("[연동] 같은 날·제목 일정표 항목은 중복 생성 안 함",
          len([i for i in dly if i.get("title") == "거래처 방문"]) == 0, [i.get("title") for i in dly])

    # 6) 삭제 → 구글 DELETE + 되돌리기
    page.click('.cell[data-date="2026-12-08"]')
    page.wait_for_timeout(180)
    page.click('#eventList .ev:has-text("종일 행사") .del')
    ok = wait_until(page, lambda: "g1" not in store.events, 12)
    check("[연동] 지우면 구글에서도 삭제", ok, store.cal_deletes)
    check("[연동] 화면에서도 사라짐", "종일 행사" not in txt(page, "#eventList"), txt(page, "#eventList"))
    page.click("#toastUndo")
    ok = wait_until(page, lambda: "종일 행사" in txt(page, "#eventList"), 8)
    check("[연동] 되돌리기로 화면 복구", ok, txt(page, "#eventList"))
    ok = wait_until(page, lambda: any(x["summary"] == "종일 행사" for x in store.cal_posts), 12)
    check("[연동] 되돌린 일정 다시 올림", ok, [x["summary"] for x in store.cal_posts])

    # 7) 지운 일정은 용우일정표에서도 삭제 표시
    page.click('.cell[data-date="2026-12-16"]')
    page.wait_for_timeout(180)
    page.click('#eventList .ev:has-text("새 일정") .del')
    ok = wait_until(page, lambda: bool([k for k in (store.sched() or {}).get("deleted", {})
                                        if str(k).startswith("dly-")]), 12)
    check("[연동] 일정표에서도 삭제 표시", ok, (store.sched() or {}).get("deleted"))
    loc = page.evaluate("() => JSON.parse(localStorage.getItem('yongwooSchedule.events.v1') || '[]')")
    check("[연동] 일정표 localStorage 에도 일정 보탬",
          any(str(i.get("id", "")).startswith("dly-") for i in loc), [i.get("id") for i in loc])
    st = page.evaluate("() => JSON.parse(localStorage.getItem('yongwooSchedule.sync.v1') || '{}')")
    check("[연동] 일정표 동기화 상태(known)에도 등록",
          any(str(k).startswith("dly-") for k in ((st.get("known") or {}).get("items") or {})), st)
    check("[연동] 일정표 localStorage 기존 일정 보존",
          any(i.get("id") == "s9" for i in loc), [i.get("id") for i in loc])
    check("[연동] 일정표 삭제 표시 뒤 항목 제거",
          not any(i.get("title") == "새 일정" for i in (store.sched() or {}).get("items", [])),
          [i.get("title") for i in (store.sched() or {}).get("items", [])])

    # 8) 오프라인 → 복귀 후 밀린 변경 올리기
    ctx.set_offline(True)
    page.click('.cell[data-date="2026-12-19"]')
    page.wait_for_timeout(120)
    page.fill("#evText", "오프라인 일정")
    page.click('#evForm button[type="submit"]')
    page.wait_for_timeout(1500)
    check("[연동] 오프라인에도 입력 저장", "오프라인 일정" in txt(page, "#eventList"), txt(page, "#eventList"))
    ctx.set_offline(False)
    page.click("#syncNowBtn")
    ok = wait_until(page, lambda: any(x["summary"] == "오프라인 일정" for x in store.cal_posts), 15)
    check("[연동] 복귀 후 밀린 일정 올림", ok, [x["summary"] for x in store.cal_posts])

    # 8-1) ✏️ 구글 일정 수정 → PATCH
    page.click('.cell[data-date="2026-12-19"]')
    page.wait_for_timeout(280)
    ok = wait_until(page, lambda: any(e.get("gcalId") for e in day_events(page, "2026-12-19")), 12)
    check("[수정] 구글 일정에 gcalId", ok, day_events(page, "2026-12-19"))
    page.click('#eventList .ev:has-text("오프라인 일정") .edit')
    page.wait_for_timeout(260)
    check("[수정] 구글 일정 수정 안내", "구글" in txt(page, "#editNote"), txt(page, "#editNote"))
    page.fill("#editText", "오프라인 일정 수정")
    page.fill("#editTime", "16:40")
    page.fill("#editMemo", "메모 패치")
    page.click("#editSave")
    ok = wait_until(page, lambda: any((p["body"] or {}).get("summary") == "오프라인 일정 수정"
                                      for p in store.cal_patches), 15)
    check("[수정] 구글 캘린더 PATCH", ok, store.cal_patches)
    patched = [p for p in store.cal_patches if (p["body"] or {}).get("summary") == "오프라인 일정 수정"]
    body = patched[-1]["body"] if patched else {}
    check("[수정] PATCH 본문(시간·메모)",
          body.get("start", {}).get("dateTime") == "2026-12-19T16:40:00+09:00"
          and body.get("description") == "메모 패치", body)
    check("[수정] 새 일정을 또 만들지 않음",
          not any(x["summary"] == "오프라인 일정 수정" for x in store.cal_posts),
          {"posts": [x["summary"] for x in store.cal_posts],
           "events": day_events(page, "2026-12-19"),
           "patches": [p["id"] for p in store.cal_patches]})
    check("[수정] 화면에도 반영", "오프라인 일정 수정" in txt(page, "#eventList"), txt(page, "#eventList"))
    check("[수정] 같은 일정 한 줄 유지",
          page.locator('#eventList .ev:has-text("오프라인 일정")').count() == 1)

    # 8-2) ✏️ 용우일정표 일정 수정 → 일정표 파일의 그 항목만 고침
    page.click('.cell[data-date="2026-12-10"]')
    page.wait_for_timeout(280)
    page.click('#eventList .ev.sched:has-text("일정표 회의") .edit')
    page.wait_for_timeout(260)
    check("[수정] 일정표 일정 수정 시트", txt(page, "#editTitle") == "일정표 일정 수정", txt(page, "#editTitle"))
    page.fill("#editText", "일정표 회의 변경")
    page.fill("#editTime", "08:30")
    page.fill("#editMemo", "일정표 메모")
    page.click("#editSave")
    ok = wait_until(page, lambda: bool(store.sched())
                    and any(i.get("id") == "s1" and i.get("title") == "일정표 회의 변경" for i in store.sched()["items"]), 15)
    check("[수정] 용우일정표 파일 반영", ok,
          [(i.get("id"), i.get("title")) for i in (store.sched() or {}).get("items", [])])
    sched_item = next((i for i in (store.sched() or {}).get("items", []) if i.get("id") == "s1"), {})
    check("[수정] 일정표 시간·메모 저장",
          sched_item.get("start") == "08:30" and sched_item.get("allDay") is False
          and sched_item.get("memo") == "일정표 메모", sched_item)
    check("[수정] 일정표 다른 항목·첨부 보존",
          any(i.get("id") == "s2" for i in (store.sched() or {}).get("items", []))
          and bool((store.sched() or {}).get("files"))
          and store.sched()["files"][0].get("data") == "QUJD", (store.sched() or {}).get("files"))
    check("[수정] 화면에 바뀐 일정표 일정", "일정표 회의 변경" in txt(page, "#eventList"), txt(page, "#eventList"))
    loc = page.evaluate("() => JSON.parse(localStorage.getItem('yongwooSchedule.events.v1') || '[]')")
    check("[수정] 같은 브라우저 일정표 자료 보존",
          any(i.get("id") == "s9" for i in loc),
          [(i.get("id"), i.get("title")) for i in loc])

    # 8-3) 구글 일정을 고치면 같은 gcalId의 용우일정표 항목도 맞춤
    page.click('.cell[data-date="2026-12-15"]')
    page.wait_for_timeout(280)
    page.click('#eventList .ev:has-text("거래처 방문") .edit')
    page.wait_for_timeout(260)
    page.fill("#editText", "거래처 방문 변경")
    page.fill("#editTime", "13:20")
    page.click("#editSave")
    ok = wait_until(page, lambda: any((p["body"] or {}).get("summary") == "거래처 방문 변경"
                                      for p in store.cal_patches), 15)
    check("[수정] 구글 일정 PATCH(같은 gcalId)", ok, [p["id"] for p in store.cal_patches])
    ok = wait_until(page, lambda: bool(store.sched())
                    and any(i.get("id") == "s2" and i.get("title") == "거래처 방문 변경"
                            for i in store.sched()["items"]), 15)
    check("[수정] 같은 gcalId 일정표 항목도 수정", ok,
          [(i.get("id"), i.get("title")) for i in (store.sched() or {}).get("items", [])])
    s2 = next((i for i in (store.sched() or {}).get("items", []) if i.get("id") == "s2"), {})
    check("[수정] 일정표 항목 시간·구글표시",
          s2.get("start") == "13:20" and s2.get("allDay") is False and bool(s2.get("gcalDirty")), s2)
    check("[수정] 일정표 첨부·다른 일정 보존",
          bool((store.sched() or {}).get("files"))
          and any(i.get("id") == "s1" for i in (store.sched() or {}).get("items", [])))

    # 9) 캘린더 권한 부족 → 다시 허용
    store.perm_denied = True
    page.click("#syncNowBtn")
    ok = wait_until(page, lambda: txt(page, "#drivePill") == "캘린더 권한", 12)
    check("[연동] 캘린더 권한 부족 표시", ok, txt(page, "#drivePill"))
    page.click("#driveBtn")
    page.wait_for_timeout(220)
    check("[연동] 권한 다시 허용 버튼", page.locator("#gcalPerm").is_visible())
    store.perm_denied = False
    page.click("#gcalPerm")
    ok = wait_until(page, lambda: txt(page, "#drivePill") in ("캘린더됨", "동기화됨"), 15)
    check("[연동] 권한 재허용 뒤 회복", ok, txt(page, "#drivePill"))
    if page.locator("#driveSheet").is_visible():
        page.click('[data-act="drive-close"]')
        page.wait_for_timeout(150)

    # 10) 연결 해제 — 기기 자료는 그대로
    page.click("#driveBtn")
    page.wait_for_timeout(200)
    page.click("#driveOff")
    page.wait_for_timeout(400)
    check("[연동] 연결 해제", txt(page, "#drivePill") == "미연결", txt(page, "#drivePill"))
    page.click('.cell[data-date="2026-12-16"]')
    page.wait_for_timeout(180)
    check("[연동] 해제해도 기기 일정 유지", "시간 일정" in txt(page, "#eventList"), txt(page, "#eventList"))

    # 권한 부족(403)은 일부러 만든 상황이라 브라우저가 남기는 자원 오류는 빼고 봅니다
    real_console = [m for m in errors["console"] if "403 (Forbidden)" not in m]
    check("[연동] 콘솔 에러 0건", len(real_console) == 0, real_console)
    check("[연동] 페이지 오류 0건", len(errors["page"]) == 0, errors["page"])

    ctx.close()

    # 11) 용우일정표 파일이 없으면 이 앱이 새로 만들지 않는다
    store2 = FakeDrive()
    ctx2 = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR",
                               timezone_id="Asia/Seoul", is_mobile=True, has_touch=True)
    page2, err2 = open_page(ctx2, store2)
    page2.click("#driveBtn")
    page2.wait_for_timeout(150)
    page2.click("#driveConnect")
    wait_until(page2, lambda: txt(page2, "#drivePill") in ("캘린더됨", "동기화됨"), 20)
    page2.click('.cell[data-date="2026-12-23"]')
    page2.wait_for_timeout(150)
    page2.fill("#evText", "일정표 없이 추가")
    page2.click('#evForm button[type="submit"]')
    page2.wait_for_timeout(2500)
    check("[연동] 일정표 파일은 임의로 만들지 않음", SCHED_NAME not in store2.files, list(store2.files))
    check("[연동] 파일이 없어도 일정은 구글에 올라감",
          any(x["summary"] == "일정표 없이 추가" for x in store2.cal_posts), [x["summary"] for x in store2.cal_posts])
    check("[연동] 두 번째 기기 콘솔 에러 0건", len(err2["console"]) == 0, err2["console"])
    ctx2.close()
    browser.close()


def main():
    os.makedirs(ART, exist_ok=True)
    make_test_files()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=APP)
    http.server.SimpleHTTPRequestHandler.log_message = lambda *a, **k: None
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    with sync_playwright() as p:
        run_device(p, "모바일", 390, 844, True, FakeDrive())
        run_device(p, "PC", 1280, 800, False, FakeDrive())
        run_two_devices(p)
        run_calendar(p)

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
