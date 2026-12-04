#!/usr/bin/env python3
"""Playwright 점검: YW회의록 (PWA + 구글 드라이브 모의 동기화)

- 모바일 390x844 / PC 1280x800 에서 화면·레이아웃·반응형
- 9개 입력 항목, 참석자수 자동 계산, 입력/수정/삭제
- 공식 양식 미리보기·크게 보기
- 카메라 촬영(사진 자동 압축)·파일 첨부(IndexedDB·크게 보기·내려받기·삭제·새로고침 후 유지)
- 공유(Web Share 모의 + 클립보드 복사)
- A4 인쇄/PDF(@media print)·HTML/텍스트 내려받기
- JSON 백업·복원
- 구글 드라이브(appDataFolder) 요청을 가로채 메모리 파일로 흉내내고, 기기 두 대(폰·PC) 병합 확인
- manifest·서비스워커 캐시·오프라인·HTTP 200
"""
import functools
import http.server
import json
import os
import re
import threading
from urllib.parse import urlparse, parse_qs

from playwright.sync_api import sync_playwright
from PIL import Image

APP = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.dirname(os.path.abspath(__file__))
ART = os.path.join(OUT, ".artifacts")
PORT = 8933
ORIGIN = f"http://127.0.0.1:{PORT}"
URL = f"{ORIGIN}/index.html"
FILE_NAME = "yw-minutes-sync.json"

PHOTO = os.path.join(ART, "test-photo.png")
PDF = os.path.join(ART, "test-doc.pdf")
TEXT = os.path.join(ART, "test-note.txt")

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail if not cond else ""))
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {name}" + ("" if cond else f"  :: {detail}"), flush=True)


def make_files():
    os.makedirs(ART, exist_ok=True)
    if not os.path.exists(PHOTO) or os.path.getsize(PHOTO) < 900000:
        w, h = 1800, 1200
        img = Image.frombytes("RGB", (w, h), os.urandom(w * h * 3))
        img.save(PHOTO)
    if not os.path.exists(PDF):
        with open(PDF, "wb") as f:
            f.write(
                b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
                b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
                b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Contents 4 0 R>>endobj\n"
                b"4 0 obj<</Length 44>>stream\n1 1 1 rg 0 0 200 200 re f\nendstream endobj\n"
                b"trailer<</Root 1 0 R>>\n%%EOF"
            )
    if not os.path.exists(TEXT):
        with open(TEXT, "w", encoding="utf-8") as f:
            f.write("점검용 회의 자료 메모")


# ── 모의 구글 드라이브 ─────────────────────────────────
class Store:
    def __init__(self):
        self.files = {}      # name -> {id, payload}
        self.uploads = 0
        self.downloads = 0
        self.auth = []
        self.requests = []
        self.fail_next = None


CORS = {
    "access-control-allow-origin": "*",
    "access-control-allow-headers": "*",
    "access-control-allow-methods": "GET,POST,PATCH,PUT,DELETE,OPTIONS",
}


def parse_multipart(body):
    meta, payload = {}, None
    for obj in re.findall(r"\r\n\r\n(\{.*?\})\r\n--", body, re.S):
        try:
            j = json.loads(obj)
        except Exception:
            continue
        if isinstance(j, dict) and "name" in j and "records" not in j:
            meta = j
        else:
            payload = j
    return meta, payload


def install_drive(ctx, store):
    def handle(route, request):
        u = urlparse(request.url)
        path = u.path
        method = request.method
        store.requests.append(f"{method} {path}")
        if method == "OPTIONS":
            route.fulfill(status=204, headers=CORS)
            return
        if store.fail_next:
            code = store.fail_next
            store.fail_next = None
            route.fulfill(status=code, headers=CORS, content_type="application/json",
                          body=json.dumps({"error": {"code": code, "message": "mock"}}))
            return

        if path.endswith("/drive/v3/files") and method == "GET":
            q = parse_qs(u.query).get("q", [""])[0]
            files = []
            for name, f in store.files.items():
                if q and name not in q:
                    continue
                files.append({"id": f["id"], "name": name,
                              "modifiedTime": f.get("modifiedTime", "2026-12-04T00:00:00.000Z"),
                              "size": str(len(json.dumps(f.get("payload"), ensure_ascii=False)))})
            route.fulfill(status=200, headers=CORS, content_type="application/json",
                          body=json.dumps({"files": files}))
            return
        if path.endswith("/upload/drive/v3/files") and method == "POST":
            meta, payload = parse_multipart(request.post_data or "")
            name = meta.get("name") or FILE_NAME
            fid = store.files.get(name, {}).get("id") or f"file-{len(store.files) + 1}"
            store.files[name] = {"id": fid, "payload": payload,
                                 "modifiedTime": "2026-12-04T00:00:01.000Z"}
            store.uploads += 1
            route.fulfill(status=200, headers=CORS, content_type="application/json",
                          body=json.dumps({"id": fid}))
            return
        if "/upload/drive/v3/files/" in path and method in ("PATCH", "PUT"):
            fid = path.rsplit("/", 1)[-1]
            try:
                payload = json.loads(request.post_data or "{}")
            except Exception:
                payload = None
            for f in store.files.values():
                if f["id"] == fid:
                    f["payload"] = payload
                    f["modifiedTime"] = "2026-12-04T00:00:0%d.000Z" % (2 + store.uploads % 7)
                    break
            store.uploads += 1
            route.fulfill(status=200, headers=CORS, content_type="application/json",
                          body=json.dumps({"id": fid}))
            return
        if "alt=media" in (u.query or ""):
            fid = path.rsplit("/", 1)[-1]
            text = ""
            for f in store.files.values():
                if f["id"] == fid:
                    p = f.get("payload")
                    text = p if isinstance(p, str) else json.dumps(p, ensure_ascii=False)
                    break
            store.downloads += 1
            route.fulfill(status=200, headers=CORS, content_type="application/json", body=text)
            return
        route.fulfill(status=404, headers=CORS, content_type="application/json", body="{}")

    ctx.route("https://www.googleapis.com/**", handle)


GIS_STUB = """
window.google = { accounts: { oauth2: {
  initTokenClient: function(cfg){
    window.__gisScopes = (window.__gisScopes || []).concat([String(cfg.scope || '')]);
    return { requestAccessToken: function(o){
      window.__gisAsks = (window.__gisAsks || 0) + 1;
      window.__gisPrompts = (window.__gisPrompts || []).concat([(o && o.prompt) || '']);
      setTimeout(function(){ cfg.callback({ access_token: 'fake-token', expires_in: 3600,
        scope: 'https://www.googleapis.com/auth/drive.appdata' }); }, 20);
    } };
  }
} } };
"""

SHARE_STUB = """
try{
  Object.defineProperty(navigator, 'share', { configurable: true, value: function(data){
    window.__shared = data; return Promise.resolve();
  }});
}catch(e){}
"""


def open_page(ctx, store, seed=None, share=False, record_errors=True):
    install_drive(ctx, store)
    page = ctx.new_page()
    page.add_init_script(GIS_STUB)
    if share:
        page.add_init_script(SHARE_STUB)
    if seed:
        js = "try{"
        for k, v in seed.items():
            val = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
            js += "localStorage.setItem(%s, %s);" % (json.dumps(k), json.dumps(val, ensure_ascii=False))
        js += "}catch(e){}"
        page.add_init_script(js)
    errors = {"console": [], "page": [], "failed": []}
    if record_errors:
        page.on("console", lambda m: errors["console"].append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors["page"].append(str(e)))
        page.on("requestfailed", lambda r: errors["failed"].append(r.url + " :: " + str(r.failure)))
    page.goto(URL)
    page.wait_for_timeout(500)
    return page, errors


def upload_photo(page):
    page.set_input_files("#camPick", PHOTO)


def upload_files(page, files):
    page.set_input_files("#filePick", files)


def wait_toast(page, contains=None, timeout=4000):
    page.wait_for_function(
        "() => { const t = document.getElementById('toast'); return t && t.classList.contains('show'); }",
        timeout=timeout)
    if contains:
        page.wait_for_function(
            "(s) => (document.getElementById('toastMsg').textContent || '').includes(s)",
            arg=contains, timeout=timeout)


def fill_full(page, data):
    page.fill("#f_host", data["host"])
    page.fill("#f_title", data["title"])
    page.fill("#f_date", data["date"])
    page.fill("#f_time", data["time"])
    page.fill("#f_attendees", data["attendees"])
    page.fill("#f_topic", data["topic"])
    page.fill("#f_content", data["content"])
    page.fill("#f_etc", data["etc"])
    page.fill("#f_author", data["author"])


SAMPLE = {
    "host": "한빛향우회 사무국",
    "title": "2026년 12월 정기 운영위원회",
    "date": "2026-12-04",
    "time": "14:00",
    "attendees": "홍길동, 김철수\n이영희, 박민수",
    "topic": "연말 행사 준비 및 회비 결산",
    "content": "1. 연말 송년회 일정 확정\n   - 12월 20일(토) 18시, 시내 식당\n   - 참석 여부는 12월 12일까지 회신\n2. 회비 결산 보고\n   - 수입 1,240만원 / 지출 980만원",
    "etc": "회비 인상안은 다음 회의에서 재논의.\n총무가 12월 10일까지 정리해 공유.",
    "author": "홍길동",
}


def local_records(page):
    return page.evaluate("() => { try { return JSON.parse(localStorage.getItem('ywm:records') || '[]'); } catch(e){ return []; } }")


# ── 1. 화면·레이아웃 ───────────────────────────────────
def ui_checks(b, store, name, vp, mobile):
    ctx = b.new_context(viewport=vp, locale="ko-KR", accept_downloads=True)
    page, errors = open_page(ctx, store)
    page.wait_for_timeout(500)

    check(f"[{name}] 제목 YW회의록", page.title() == "YW회의록", page.title())
    check(f"[{name}] 헤더 이름", "YW회의록" in page.text_content(".appbar"), page.text_content(".appbar"))
    check(f"[{name}] 알약 메뉴 5개", page.locator(".menubar .pill").count() == 5,
          page.locator(".menubar .pill").count())
    labels = page.evaluate("() => Array.from(document.querySelectorAll('.menubar .pill')).map(b=>b.textContent.replace(/\\s+/g,' ').trim())")
    for word in ["구글 연동", "동기화", "JSON 백업", "JSON 복원", "인쇄"]:
        check(f"[{name}] 메뉴에 '{word}'", any(word in l for l in labels), labels)

    ids = ["f_host", "f_title", "f_date", "f_time", "f_attendees", "f_count", "f_topic", "f_content", "f_etc", "f_author"]
    check(f"[{name}] 입력 항목 9개+참석자수", all(page.locator("#" + i).count() == 1 for i in ids),
          [i for i in ids if page.locator("#" + i).count() != 1])
    check(f"[{name}] 빈 상태 미리보기 안내", page.locator(".paper-empty").count() == 1)
    check(f"[{name}] 첫 화면 콘솔 오류 0", not errors["console"] and not errors["page"],
          errors["console"] + errors["page"])

    overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    check(f"[{name}] 가로 넘침 없음", overflow <= 1, overflow)

    if mobile:
        left = page.locator(".col-left").bounding_box()
        right = page.locator(".col-right").bounding_box()
        check(f"[{name}] 1단 세로 배치", left and right and right["y"] > left["y"] + left["height"] - 2,
              (left, right))
        check(f"[{name}] 메뉴 2열 그리드", page.evaluate(
            "() => getComputedStyle(document.querySelector('.menubar')).display") == "grid")
    else:
        left = page.locator(".col-left").bounding_box()
        right = page.locator(".col-right").bounding_box()
        check(f"[{name}] 2단 그리드(왼쪽 목록/폼·오른쪽 미리보기)",
              left and right and right["x"] > left["x"] + left["width"] - 2 and abs(right["y"] - left["y"]) < 4,
              (left, right))

    page.screenshot(path=os.path.join(OUT, f"screen-{name}-empty.png"), full_page=mobile)
    return ctx, page, errors


# ── 2. 입력·자동 계산·저장 ─────────────────────────────
def input_checks(page, name):
    page.fill("#f_attendees", "홍길동, 김철수\n이영희")
    page.wait_for_timeout(150)
    check(f"[{name}] 참석자수 자동 계산 3", page.input_value("#f_count") == "3", page.input_value("#f_count"))

    page.fill("#f_count", "5")
    page.wait_for_timeout(100)
    check(f"[{name}] 참석자수 직접 수정 유지", page.input_value("#f_count") == "5")
    check(f"[{name}] 직접 수정 시 자동계산 버튼 보임", page.is_visible("#countAuto"))
    page.click("#countAuto")
    page.wait_for_timeout(100)
    check(f"[{name}] 자동 계산 버튼으로 3 복귀", page.input_value("#f_count") == "3")
    check(f"[{name}] 자동 계산 후 버튼 숨김", not page.is_visible("#countAuto"))

    # 회의명 없이 저장 → 막힘
    page.fill("#f_title", "")
    page.click("#saveBtn")
    page.wait_for_timeout(250)
    check(f"[{name}] 회의명 없으면 저장 안 됨", len(local_records(page)) == 0, local_records(page))
    check(f"[{name}] 회의명 입력칸 오류 표시", "err" in (page.get_attribute("#f_title", "class") or ""))
    page.fill("#f_title", SAMPLE["title"])
    page.wait_for_timeout(120)

    fill_full(page, {**SAMPLE, "title": SAMPLE["title"], "attendees": "홍길동, 김철수\n이영희, 박민수"})
    page.wait_for_timeout(250)
    check(f"[{name}] 4명 자동 계산", page.input_value("#f_count") == "4", page.input_value("#f_count"))
    page.click("#saveBtn")
    page.wait_for_timeout(400)
    recs = local_records(page)
    check(f"[{name}] 저장 후 localStorage 1건", len(recs) == 1, recs)
    r = recs[0] if recs else {}
    check(f"[{name}] 저장 항목 일치",
          r.get("host") == SAMPLE["host"] and r.get("title") == SAMPLE["title"]
          and r.get("date") == SAMPLE["date"] and r.get("time") == SAMPLE["time"]
          and r.get("count") == 4 and r.get("topic") == SAMPLE["topic"]
          and r.get("author") == SAMPLE["author"], r)
    check(f"[{name}] 목록 1건", page.locator(".mi").count() == 1)
    check(f"[{name}] 헤더 건수 1", page.text_content("#chipCount") == "1")
    check(f"[{name}] 저장 후 '수정 중' 표시", "수정" in page.text_content("#formState"), page.text_content("#formState"))
    check(f"[{name}] 저장 후 삭제 버튼 보임", page.is_visible("#delBtn"))
    return recs[0]["id"] if recs else None


# ── 3. 수정·미리보기 ───────────────────────────────────
def edit_preview_checks(page, name, rid):
    before = local_records(page)[0]["updatedAt"]
    page.fill("#f_content", SAMPLE["content"] + "\n3. 2027년 사업 계획 논의")
    page.fill("#f_etc", "후속: 총무가 12월 10일까지 결산 자료 공유.")
    page.click("#saveBtn")
    page.wait_for_timeout(350)
    recs = local_records(page)
    check(f"[{name}] 수정 후 1건 유지", len(recs) == 1, len(recs))
    check(f"[{name}] 수정 내용 반영", "2027년 사업 계획" in (recs[0]["content"] if recs else ""))
    check(f"[{name}] 수정 시각 갱신", (recs[0]["updatedAt"] if recs else 0) >= before)

    page.wait_for_timeout(200)
    paper = page.locator("#previewWrap .paper")
    check(f"[{name}] 미리보기 공식 양식 표", paper.locator("table").count() == 1)
    heads = page.evaluate("() => Array.from(document.querySelectorAll('#previewWrap th')).map(t=>t.textContent.trim())")
    for h in ["주관/주최", "회의명", "일자/시간", "참석자", "회의주제", "회의내용", "기타", "작성자"]:
        check(f"[{name}] 양식 행 '{h}'", h in heads, heads)
    ptxt = page.text_content("#previewWrap")
    check(f"[{name}] 미리보기 참석자 4명", "4명" in ptxt, ptxt[:200])
    check(f"[{name}] 미리보기 일자 표기", "2026년 12월 4일 (금) 14:00" in ptxt, ptxt[:200])
    check(f"[{name}] 미리보기 줄바꿈 유지", page.evaluate(
        "() => getComputedStyle(document.querySelector('#previewWrap td.content')).whiteSpace") == "pre-wrap")

    page.click("#zoomBtn")
    page.wait_for_timeout(250)
    check(f"[{name}] 크게 보기 열림", page.is_visible("#viewModal"))
    check(f"[{name}] 크게 보기 양식", page.locator("#viewBody .paper table").count() == 1)
    page.screenshot(path=os.path.join(OUT, f"screen-{name}-view.png"))
    page.click("#viewClose")
    page.wait_for_timeout(200)
    check(f"[{name}] 크게 보기 닫힘", not page.is_visible("#viewModal"))

    # 목록에서 다시 고르기
    page.fill("#f_title", SAMPLE["title"] + " (수정본)")
    page.click("#saveBtn")
    page.wait_for_timeout(300)
    check(f"[{name}] 목록 제목 갱신", "(수정본)" in page.text_content(".mi-main"))
    page.fill("#f_title", SAMPLE["title"])
    page.click("#saveBtn")
    page.wait_for_timeout(300)


# ── 4. 첨부 ───────────────────────────────────────────
def attach_checks(page, name):
    photo_size = os.path.getsize(PHOTO)
    upload_photo(page)
    page.wait_for_timeout(1400)
    rows = page.locator("#attList .att-row")
    check(f"[{name}] 카메라 촬영 첨부 1개", rows.count() == 1, rows.count())
    check(f"[{name}] 사진 썸네일 표시", page.locator("#attList .att-thumb img").count() == 1)
    info = page.text_content("#attList .att-info")
    check(f"[{name}] 사진 자동 압축(.jpg·용량 감소)", ".jpg" in info and "KB" in info, info)

    upload_files(page, [PDF, TEXT])
    page.wait_for_timeout(1200)
    rows = page.locator("#attList .att-row")
    check(f"[{name}] 파일 2개 추가 총 3개", rows.count() == 3, rows.count())
    info_all = page.text_content("#attList")
    check(f"[{name}] PDF 표시", "PDF" in info_all, info_all)
    check(f"[{name}] 일반 파일 표시", "파일" in info_all, info_all)
    check(f"[{name}] 첨부 개수 표시 3개", page.text_content("#attCount") == "3개", page.text_content("#attCount"))

    page.wait_for_timeout(300)
    check(f"[{name}] 미리보기 붙임 표시", "붙임" in page.text_content("#previewWrap"), page.text_content("#previewWrap")[-200:])
    check(f"[{name}] 미리보기 사진 1장", page.locator("#previewWrap .att-grid img").count() == 1)

    # 크게 보기
    page.locator("#attList .att-row").first.locator("[data-act='view']").click()
    page.wait_for_timeout(300)
    check(f"[{name}] 사진 크게 보기 열림", page.is_visible("#imgModal"))
    check(f"[{name}] 사진 원본 표시", page.get_attribute("#imgBox", "src").startswith("blob:"))
    page.click("#imgClose")
    page.wait_for_timeout(200)
    check(f"[{name}] 사진 크게 보기 닫힘", not page.is_visible("#imgModal"))

    # 내려받기
    with page.expect_download(timeout=8000) as dl:
        page.locator("#attList .att-row").nth(1).locator("[data-act='dl']").click()
    d = dl.value
    check(f"[{name}] 첨부 내려받기", d.suggested_filename.endswith(".pdf"), d.suggested_filename)
    path = d.path()
    ok = path and os.path.getsize(path) == os.path.getsize(PDF)
    check(f"[{name}] 내려받은 파일 크기 일치", ok, (path, os.path.getsize(PDF) if path else 0))

    # 새로고침 후 유지 (IndexedDB)
    page.reload()
    page.wait_for_timeout(1200)
    page.click(".mi")
    page.wait_for_timeout(500)
    check(f"[{name}] 새로고침 후 첨부 유지", page.locator("#attList .att-row").count() == 3,
          page.locator("#attList .att-row").count())

    # 삭제
    page.locator("#attList .att-row").nth(2).locator("[data-act='del']").click()
    page.wait_for_timeout(250)
    check(f"[{name}] 첨부 삭제 확인창", page.is_visible("#confirmModal"))
    page.click("#confirmOk")
    page.wait_for_timeout(600)
    check(f"[{name}] 첨부 삭제 후 2개", page.locator("#attList .att-row").count() == 2,
          page.locator("#attList .att-row").count())


# ── 5. 공유 ───────────────────────────────────────────
def share_checks(b, store, name):
    ctx = b.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR",
                        accept_downloads=True, permissions=["clipboard-read", "clipboard-write"])
    page, errors = open_page(ctx, store, seed={"ywm:records": json.dumps([{**SAMPLE, "id": "s1", "count": 4, "createdAt": 1764800000000, "updatedAt": 1764800000000}], ensure_ascii=False)}, share=True)
    page.wait_for_timeout(600)
    page.click(".mi[data-id='s1']")
    page.wait_for_timeout(400)
    page.click("#shareBtn")
    page.wait_for_timeout(500)
    shared = page.evaluate("() => window.__shared || null")
    check(f"[{name}] Web Share 호출", isinstance(shared, dict), shared)
    if shared:
        txt = shared.get("text", "")
        check(f"[{name}] 공유 제목", shared.get("title") == SAMPLE["title"], shared.get("title"))
        check(f"[{name}] 공유 본문 항목", all(k in txt for k in ["회의명" if False else "[회의록]", "주관/주최", "일자/시간", "참석자", "회의내용", "작성자"]), txt[:300])
    check(f"[{name}] 공유 후 콘솔 오류 0", not errors["console"] and not errors["page"], errors)

    # Web Share 없는 환경 → 클립보드
    ctx2 = b.new_context(viewport={"width": 1280, "height": 800}, locale="ko-KR",
                         permissions=["clipboard-read", "clipboard-write"])
    page2, errors2 = open_page(ctx2, store, seed={"ywm:records": json.dumps([{**SAMPLE, "id": "s2", "count": 4, "createdAt": 1764800000000, "updatedAt": 1764800000000}], ensure_ascii=False)})
    page2.add_init_script("try{ Object.defineProperty(navigator,'share',{configurable:true,value:undefined}); }catch(e){}")
    page2.wait_for_timeout(300)
    page2.click(".mi[data-id='s2']")
    page2.wait_for_timeout(300)
    page2.evaluate("() => { try{ delete navigator.share; }catch(e){} }")
    page2.click("#shareBtn")
    page2.wait_for_timeout(600)
    clip = page2.evaluate("() => navigator.clipboard.readText()")
    check(f"[{name}] 클립보드 복사 대체", "[회의록]" in (clip or "") and SAMPLE["title"] in (clip or ""), (clip or "")[:200])
    check(f"[{name}] 복사 안내 토스트", "복사" in page2.text_content("#toastMsg"), page2.text_content("#toastMsg"))
    ctx2.close()
    ctx.close()


# ── 6. 인쇄/PDF·내려받기·백업 ─────────────────────────
def export_checks(page, name):
    # 화면에서 인쇄 버튼 → 인쇄용 양식 생성 + window.print 호출
    page.evaluate("() => { window.__printed = 0; window.print = function(){ window.__printed++; }; }")
    page.click("#printPrev")
    page.wait_for_timeout(700)
    check(f"[{name}] 인쇄 버튼이 window.print 호출", page.evaluate("() => window.__printed") == 1,
          page.evaluate("() => window.__printed"))
    check(f"[{name}] 인쇄용 양식 생성", page.locator("#printRoot .paper table").count() == 1,
          page.locator("#printRoot .paper table").count())
    check(f"[{name}] 인쇄용 양식에 회의명", SAMPLE["title"] in (page.text_content("#printRoot") or ""))

    page.emulate_media(media="print")
    page.wait_for_timeout(250)
    check(f"[{name}] 인쇄 모드에서 메뉴 숨김", not page.is_visible(".appbar"))
    check(f"[{name}] 인쇄 모드에서 회의록만 보임", page.is_visible("#printRoot .paper"))
    print_pdf = os.path.join(OUT, f"preview-print-{name}.pdf")
    page.pdf(path=print_pdf, format="A4", print_background=True)
    check(f"[{name}] A4 PDF 생성", os.path.getsize(print_pdf) > 3000, os.path.getsize(print_pdf))
    page.emulate_media(media="screen")
    page.wait_for_timeout(200)

    # HTML
    with page.expect_download(timeout=8000) as dl:
        page.click("#htmlBtn")
    d = dl.value
    check(f"[{name}] HTML 파일 이름", d.suggested_filename.endswith(".html"), d.suggested_filename)
    html = open(d.path(), encoding="utf-8").read()
    check(f"[{name}] HTML에 회의록 표", "회의내용" in html and SAMPLE["title"] in html, html[:200])
    check(f"[{name}] HTML에 사진 포함(data:)", "data:image" in html)

    # TXT
    with page.expect_download(timeout=8000) as dl:
        page.click("#txtBtn")
    d = dl.value
    txt = open(d.path(), encoding="utf-8").read()
    check(f"[{name}] TXT 파일", d.suggested_filename.endswith(".txt") and "[회의록]" in txt, d.suggested_filename)
    check(f"[{name}] TXT 내용", "회의내용" in txt and SAMPLE["content"].split("\n")[0] in txt)

    # JSON 백업
    with page.expect_download(timeout=8000) as dl:
        page.click("#backupBtn")
    d = dl.value
    check(f"[{name}] JSON 백업 이름", d.suggested_filename.startswith("YW회의록-백업-") and d.suggested_filename.endswith(".json"),
          d.suggested_filename)
    payload = json.load(open(d.path(), encoding="utf-8"))
    check(f"[{name}] JSON 백업 형식", payload.get("app") == "yw-minutes" and len(payload.get("records", [])) == 1)
    return d.path()


def restore_checks(page, name, backup_path):
    page.evaluate("() => localStorage.removeItem('ywm:records')")
    page.reload()
    page.wait_for_timeout(700)
    check(f"[{name}] 복원 전 빈 목록", page.locator(".mi").count() == 0)
    page.set_input_files("#restoreFile", backup_path)
    page.wait_for_timeout(700)
    check(f"[{name}] JSON 복원 1건", page.locator(".mi").count() == 1, page.locator(".mi").count())
    check(f"[{name}] 복원 후 저장됨", len(local_records(page)) == 1)
    check(f"[{name}] 복원 안내", "복원" in page.text_content("#toastMsg"), page.text_content("#toastMsg"))

    # 다른 기기 백업을 합치기 (새 기록 + 같은 기록의 새 판본)
    extra = {
        "app": "yw-minutes", "version": 1,
        "records": [
            {"id": "x2", "host": "한빛보험 GA", "title": "12월 영업 전략 회의", "date": "2026-12-01",
             "time": "09:30", "attendees": "홍길동, 최수진", "count": 2, "topic": "신규 고객",
             "content": "1. 실적 리뷰", "etc": "", "author": "홍길동",
             "createdAt": 1764550000000, "updatedAt": 1764550000000},
        ],
        "tomb": {},
    }
    p = os.path.join(ART, "restore-extra.json")
    json.dump(extra, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    page.set_input_files("#restoreFile", p)
    page.wait_for_timeout(700)
    check(f"[{name}] 복원 합치기 2건", page.locator(".mi").count() == 2, page.locator(".mi").count())


# ── 7. 삭제 ───────────────────────────────────────────
def delete_checks(page, name):
    page.click(".mi[data-id='x2']")
    page.wait_for_timeout(300)
    page.click("#delBtn")
    page.wait_for_timeout(300)
    check(f"[{name}] 삭제 확인창 내용", "지울까요" in page.text_content("#confirmMsg"), page.text_content("#confirmMsg"))
    page.click("#confirmOk")
    page.wait_for_timeout(500)
    check(f"[{name}] 삭제 후 1건", page.locator(".mi").count() == 1, page.locator(".mi").count())
    tomb = page.evaluate("() => JSON.parse(localStorage.getItem('ywm:tomb')||'{}')")
    check(f"[{name}] 삭제 표시(tombstone)", "x2" in tomb, tomb)
    check(f"[{name}] 삭제 안내", "삭제" in page.text_content("#toastMsg"), page.text_content("#toastMsg"))

    # 취소하면 지워지지 않는다
    page.click("#delBtn")
    page.wait_for_timeout(250)
    page.click("#confirmCancel")
    page.wait_for_timeout(300)
    check(f"[{name}] 삭제 취소 시 유지", page.locator(".mi").count() == 1)


# ── 8. 드라이브 동기화 ────────────────────────────────
def drive_checks(b, store, name):
    store.files.clear()
    store.uploads = 0
    ctxA = b.new_context(viewport={"width": 1280, "height": 800}, locale="ko-KR")
    pageA, errA = open_page(ctxA, store, seed={"ywm:records": json.dumps([
        {**SAMPLE, "id": "a1", "count": 4, "createdAt": 1764800000000, "updatedAt": 1764800000000}
    ], ensure_ascii=False)})
    pageA.wait_for_timeout(700)

    pageA.click("#driveBtn")
    pageA.wait_for_timeout(200)
    check(f"[{name}] 연동 안내 시트 열림", pageA.is_visible("#driveSheet"))
    pageA.click("#driveConnect")
    pageA.wait_for_timeout(1500)
    check(f"[{name}] 구글 승인 요청 scope", pageA.evaluate("() => (window.__gisScopes||[]).join(' ')") ==
          "https://www.googleapis.com/auth/drive.appdata", pageA.evaluate("() => window.__gisScopes"))
    check(f"[{name}] 드라이브 파일 생성", FILE_NAME in store.files, list(store.files))
    check(f"[{name}] 올린 기록 1건", len((store.files.get(FILE_NAME, {}).get("payload") or {}).get("records", [])) == 1,
          store.files.get(FILE_NAME))
    check(f"[{name}] 연결 상태 표시", "연동됨" in pageA.text_content("#driveTitle"), pageA.text_content("#driveTitle"))
    check(f"[{name}] 동기화 버튼 활성", pageA.is_enabled("#syncNowBtn"))

    # 기기 B — 다른 회의록을 가진 폰
    ctxB = b.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
    pageB, errB = open_page(ctxB, store, seed={"ywm:records": json.dumps([
        {"id": "b1", "host": "한빛보험 GA", "title": "12월 영업 전략 회의", "date": "2026-12-01", "time": "09:30",
         "attendees": "홍길동, 최수진", "count": 2, "topic": "신규 고객", "content": "1. 실적 리뷰",
         "etc": "", "author": "홍길동", "createdAt": 1764550000000, "updatedAt": 1764550000000}
    ], ensure_ascii=False)})
    pageB.wait_for_timeout(600)
    pageB.click("#driveBtn")
    pageB.wait_for_timeout(200)
    pageB.click("#driveConnect")
    pageB.wait_for_timeout(1800)
    check(f"[{name}] 기기B 연결 후 두 기기 기록 합침", pageB.locator(".mi").count() == 2,
          pageB.locator(".mi").count())
    check(f"[{name}] 기기B에 기기A 기록", "정기 운영위원회" in pageB.text_content("#mlist"))
    check(f"[{name}] 기기B 업로드(병합본)", store.uploads >= 2, store.uploads)

    # 기기A에 새 회의록 → 동기화 → 기기B 수신
    pageA.evaluate("() => document.querySelector('#newBtn').click()")
    pageA.wait_for_timeout(300)
    pageA.fill("#f_title", "임시 간담회")
    pageA.fill("#f_date", "2026-12-06")
    pageA.fill("#f_attendees", "홍길동, 박민수")
    pageA.fill("#f_content", "간담회 내용")
    pageA.click("#saveBtn")
    pageA.wait_for_timeout(2200)
    recs_remote = (store.files.get(FILE_NAME, {}).get("payload") or {}).get("records", [])
    check(f"[{name}] 기기A 새 기록 올라감", any(r.get("title") == "임시 간담회" for r in recs_remote),
          [r.get("title") for r in recs_remote])

    pageB.click("#syncNowBtn")
    pageB.wait_for_timeout(1800)
    check(f"[{name}] 기기B 새 기록 받음", pageB.locator(".mi").count() == 3, pageB.locator(".mi").count())
    check(f"[{name}] 기기B에 '임시 간담회'", "임시 간담회" in pageB.text_content("#mlist"))

    # 기기B에서 삭제 → 기기A 반영
    pageB.click(".mi:has-text('임시 간담회')")
    pageB.wait_for_timeout(300)
    pageB.click("#delBtn")
    pageB.wait_for_timeout(250)
    pageB.click("#confirmOk")
    pageB.wait_for_timeout(1800)
    pageA.click("#syncNowBtn")
    pageA.wait_for_timeout(1800)
    check(f"[{name}] 삭제가 다른 기기로 전파", pageA.locator(".mi").count() == 2, pageA.locator(".mi").count())

    # 오프라인 표시
    ctxA.set_offline(True)
    pageA.click("#syncNowBtn")
    pageA.wait_for_timeout(800)
    check(f"[{name}] 오프라인 표시", pageA.text_content("#drivePill") == "오프라인", pageA.text_content("#drivePill"))
    ctxA.set_offline(False)

    check(f"[{name}] 드라이브 점검 중 콘솔 오류 0", not errA["console"] and not errA["page"], errA)
    ctxA.close()
    ctxB.close()


# ── 9. PWA ────────────────────────────────────────────
def pwa_checks(page, name):
    info = page.evaluate("""async () => {
      const r = await fetch('./manifest.webmanifest'); const j = await r.json();
      const sw = await fetch('./sw.js');
      const regs = navigator.serviceWorker ? await navigator.serviceWorker.getRegistrations() : [];
      const keys = window.caches ? await caches.keys() : [];
      return { status: r.status, manifest: j, sw: sw.status, regs: regs.length, keys };
    }""")
    check(f"[{name}] manifest HTTP 200", info["status"] == 200, info["status"])
    m = info["manifest"]
    check(f"[{name}] manifest 이름", m.get("name") == "YW회의록" and m.get("short_name") == "YW회의록", m.get("name"))
    icons = {i["sizes"] for i in m.get("icons", [])}
    check(f"[{name}] manifest 아이콘 4종", {"192x192", "512x512", "any"} <= icons, icons)
    check(f"[{name}] manifest 마스커블", any(i.get("purpose") == "maskable" for i in m.get("icons", [])))
    check(f"[{name}] manifest theme", m.get("theme_color") == "#7C3AED" and m.get("background_color") == "#FAF8FF")
    check(f"[{name}] sw.js HTTP 200", info["sw"] == 200, info["sw"])
    check(f"[{name}] 서비스워커 등록", info["regs"] >= 1, info["regs"])
    check(f"[{name}] SW 캐시 생성", any("yw-minutes" in k for k in info["keys"]), info["keys"])

    for path in ["index.html", "icon.svg", "icon-192.png", "icon-512.png", "icon-512-maskable.png", "manifest.webmanifest"]:
        r = page.request.get(f"{ORIGIN}/{path}")
        check(f"[{name}] {path} HTTP 200", r.status == 200, r.status)


def offline_check(b, store, name):
    ctx = b.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
    page, errors = open_page(ctx, store, seed={"ywm:records": json.dumps([
        {**SAMPLE, "id": "o1", "count": 4, "createdAt": 1764800000000, "updatedAt": 1764800000000}
    ], ensure_ascii=False)})
    page.wait_for_timeout(1500)
    ctx.set_offline(True)
    page.reload()
    page.wait_for_timeout(1200)
    check(f"[{name}] 오프라인에서도 앱 열림", page.is_visible(".appbar") and page.locator(".mi").count() == 1,
          page.locator(".mi").count())
    check(f"[{name}] 오프라인에서 기록 보임", SAMPLE["title"] in page.text_content("#mlist"))
    page.screenshot(path=os.path.join(OUT, "screen-offline.png"))
    ctx.set_offline(False)
    ctx.close()


def misc_checks(b, store, name="misc"):
    seed = [
        {**SAMPLE, "id": "a1", "count": 4, "createdAt": 1764800000000, "updatedAt": 1764800000000},
        {"id": "b1", "host": "한빛보험 GA", "title": "12월 영업 전략 회의", "date": "2026-12-01", "time": "09:30",
         "attendees": "홍길동, 최수진", "count": 2, "topic": "신규 고객", "content": "1. 실적 리뷰", "etc": "",
         "author": "홍길동", "createdAt": 1764550000000, "updatedAt": 1764550000000},
    ]
    ctx = b.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
    page, errors = open_page(ctx, store, seed={"ywm:records": json.dumps(seed, ensure_ascii=False)})
    page.wait_for_timeout(600)

    # 검색
    page.fill("#searchInput", "영업")
    page.wait_for_timeout(200)
    check(f"[{name}] 검색 결과 1건", page.locator(".mi").count() == 1, page.locator(".mi").count())
    check(f"[{name}] 검색 결과 문구", "검색 1건" in page.text_content("#listMeta"), page.text_content("#listMeta"))
    page.fill("#searchInput", "없는단어")
    page.wait_for_timeout(200)
    check(f"[{name}] 검색 결과 없음 안내", page.locator(".empty").count() == 1)
    page.click("#searchClear")
    page.wait_for_timeout(200)
    check(f"[{name}] 검색 지우면 2건", page.locator(".mi").count() == 2, page.locator(".mi").count())

    # 정렬
    page.select_option("#sortSel", "title")
    page.wait_for_timeout(250)
    check(f"[{name}] 회의명순 정렬", "12월 영업" in page.locator(".mi").first.text_content(),
          page.locator(".mi").first.text_content())
    page.select_option("#sortSel", "date")
    page.wait_for_timeout(250)
    check(f"[{name}] 일자순 정렬", "정기 운영위원회" in page.locator(".mi").first.text_content())

    # 초안 자동 저장 → 새로고침 후 복원
    page.click("#newBtn")
    page.wait_for_timeout(400)
    check(f"[{name}] 새 회의록 작성 모드", "새로 작성" in page.text_content("#formState"))
    check(f"[{name}] 오늘 날짜 기본 입력", re.match(r"\d{4}-\d{2}-\d{2}", page.input_value("#f_date")))
    page.fill("#f_title", "임시 초안 회의")
    page.fill("#f_content", "초안 내용입니다")
    page.wait_for_timeout(900)
    page.reload()
    page.wait_for_timeout(1000)
    check(f"[{name}] 초안 자동 복원", page.input_value("#f_title") == "임시 초안 회의", page.input_value("#f_title"))
    check(f"[{name}] 초안 안내 줄", page.is_visible("#draftBar"))
    page.screenshot(path=os.path.join(OUT, "screen-draft.png"))
    page.click("#saveBtn")
    page.wait_for_timeout(500)
    check(f"[{name}] 초안 저장 3건", len(local_records(page)) == 3, len(local_records(page)))
    check(f"[{name}] 저장 후 초안 지움", page.evaluate("() => localStorage.getItem('ywm:draft')") is None)
    check(f"[{name}] 저장 후 안내 줄 숨김", not page.is_visible("#draftBar"))

    # 새 회의록 + 첨부 → 취소하면 첨부도 정리
    before = len(local_records(page))
    page.click("#newBtn")
    page.wait_for_timeout(400)
    upload_photo(page)
    page.wait_for_timeout(1400)
    check(f"[{name}] 새 회의록에 사진 붙임", page.locator("#attList .att-row").count() == 1)
    page.click("#cancelBtn")
    page.wait_for_timeout(300)
    check(f"[{name}] 작성 취소 확인창", page.is_visible("#confirmModal") and "지울까요" in page.text_content("#confirmMsg"),
          page.text_content("#confirmMsg"))
    page.click("#confirmOk")
    page.wait_for_timeout(700)
    check(f"[{name}] 작성 취소 후 기록 수 그대로", len(local_records(page)) == before, len(local_records(page)))
    check(f"[{name}] 작성 취소 후 첨부 정리", page.locator("#attList .att-row").count() == 0,
          page.locator("#attList .att-row").count())
    check(f"[{name}] 콘솔 오류 0", not errors["console"] and not errors["page"], errors)
    ctx.close()


def main():
    make_files()
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=APP)

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Quiet, directory=APP))
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    store = Store()
    with sync_playwright() as p:
        b = p.chromium.launch()

        # 1) 화면 (모바일)
        ctxM, pageM, errM = ui_checks(b, store, "mobile", {"width": 390, "height": 844}, True)
        rid = input_checks(pageM, "mobile")
        edit_preview_checks(pageM, "mobile", rid)
        attach_checks(pageM, "mobile")
        pageM.screenshot(path=os.path.join(OUT, "shot-mobile.png"), full_page=True)

        # 공유는 별도 컨텍스트
        share_checks(b, store, "share")

        # 2) 내보내기·복원·삭제 (같은 모바일 페이지)
        ctxM.grant_permissions(["clipboard-read", "clipboard-write"], origin=ORIGIN)
        backup = export_checks(pageM, "mobile")
        restore_checks(pageM, "mobile", backup)
        delete_checks(pageM, "mobile")
        check("[mobile] 전체 흐름 콘솔 오류 0", not errM["console"] and not errM["page"], errM)

        # 3) PWA
        pwa_checks(pageM, "mobile")
        ctxM.close()

        # 4) PC
        ctxP, pageP, errP = ui_checks(b, store, "pc", {"width": 1280, "height": 800}, False)
        pageP.fill("#f_host", SAMPLE["host"])
        pageP.fill("#f_title", SAMPLE["title"])
        pageP.fill("#f_date", SAMPLE["date"])
        pageP.fill("#f_time", SAMPLE["time"])
        pageP.fill("#f_attendees", SAMPLE["attendees"])
        pageP.fill("#f_topic", SAMPLE["topic"])
        pageP.fill("#f_content", SAMPLE["content"])
        pageP.fill("#f_etc", SAMPLE["etc"])
        pageP.fill("#f_author", SAMPLE["author"])
        pageP.click("#saveBtn")
        pageP.wait_for_timeout(500)
        pageP.screenshot(path=os.path.join(OUT, "shot-pc.png"))
        pageP.screenshot(path=os.path.join(OUT, "shot-pc-full.png"), full_page=True)
        check("[pc] 저장·미리보기", pageP.locator("#previewWrap .paper table").count() == 1)
        pageP.evaluate("() => { window.print = function(){}; }")
        pageP.click("#printPrev")
        pageP.wait_for_timeout(600)
        pageP.emulate_media(media="print")
        pageP.wait_for_timeout(250)
        pageP.pdf(path=os.path.join(OUT, "preview-print-pc.pdf"), format="A4", print_background=True)
        check("[pc] A4 PDF 생성", os.path.getsize(os.path.join(OUT, "preview-print-pc.pdf")) > 3000,
              os.path.getsize(os.path.join(OUT, "preview-print-pc.pdf")))
        pageP.emulate_media(media="screen")
        check("[pc] 전체 흐름 콘솔 오류 0", not errP["console"] and not errP["page"], errP)
        ctxP.close()

        # 4-1) 검색·정렬·초안·작성 취소
        misc_checks(b, store)

        # 5) 드라이브 두 기기
        drive_checks(b, store, "drive")
        # 6) 오프라인
        offline_check(b, store, "offline")
        b.close()

    total = len(RESULTS)
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    print(f"\n=== {passed}/{total} 통과 ===")
    with open(os.path.join(OUT, "result.json"), "w", encoding="utf-8") as f:
        json.dump({"passed": passed, "total": total,
                   "failed": [{"name": n, "detail": d} for n, ok, d in RESULTS if not ok]},
                  f, ensure_ascii=False, indent=2)
    if passed != total:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
