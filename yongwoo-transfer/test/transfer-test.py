"""
용우 전송함 — 자동 검증 (Playwright + 모의 Google Drive API)

검증 항목
  1) 연결 전 안내 → 구글 드라이브 연결(폴더 조회/생성) → 연결 상태 표시
  2) 사진·영상 선택 → 대기열 표시 → Resumable Upload(1MB 청크) 진행률 → 완료 → 목록 갱신
  3) 대용량 영상이 503으로 한 번 실패해도 이어올리기(probe)로 끝까지 전송
  4) '사진만 압축(1600px)' 켜면 JPEG로 줄여서 전송
  5) 목록: 최신순, 파일명·용량·날짜, 썸네일, '예전 파일 더 보기'
  6) 내려받기(파일명·바이트 일치), 사진 크게 보기, 휴지통 이동·되돌리기
  7) 주소 복사, QR 코드가 접속 주소와 일치
  8) 모바일 390x844 / PC 1024x768 레이아웃, 가로 넘침 없음, 콘솔 오류 0건

실행: python3 apps/yongwoo-transfer/test/transfer-test.py
"""
import io
import json
import os
import re
import socketserver
import threading
from datetime import datetime, timedelta
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

# 이 작업장의 크로미움은 별도 라이브러리 폴더를 씁니다(있을 때만).
_DEPS = Path("/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu")
if _DEPS.is_dir():
    os.environ["LD_LIBRARY_PATH"] = str(_DEPS) + (
        ":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else ""
    )

import cv2
import numpy as np
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PORT = 8841
BASE = f"http://127.0.0.1:{PORT}"
ART = ROOT / ".test-artifacts"
ART.mkdir(exist_ok=True)

results = []
failures = []


def check(name, cond, detail=""):
    ok = bool(cond)
    results.append((ok, name, detail))
    if not ok:
        failures.append(f"{name} :: {detail}")
    print(("  ✅ " if ok else "  ❌ ") + name + (f" — {detail}" if detail else ""))
    return ok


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


# ══════════════════════════════════════════════════════════════
#  모의 Google Drive
# ══════════════════════════════════════════════════════════════
DRIVE = {
    "folders": {},     # id -> name
    "files": {},       # id -> dict
    "sessions": {},
    "chunks": [],      # (sid, start, end, status)
    "patches": [],
    "seq": 0,
    "page_size": 100,
    "meta_requests": [],
}

CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET,POST,PUT,PATCH,OPTIONS",
    "Access-Control-Allow-Headers": (
        "authorization,content-type,content-range,x-upload-content-type,"
        "x-upload-content-length,x-goog-api-client,x-requested-with"
    ),
    "Access-Control-Expose-Headers": "Location,Range,Content-Length,Content-Range",
    "Access-Control-Max-Age": "600",
}


def new_id(prefix):
    DRIVE["seq"] += 1
    return f"{prefix}{DRIVE['seq']:04d}"


def created_time():
    return (datetime(2026, 12, 2, 14, 0, 0) + timedelta(seconds=DRIVE["seq"])).isoformat() + "Z"


def jbody(obj):
    return json.dumps(obj).encode("utf-8")


def fulfill(route, status, body=b"", ctype="application/json; charset=UTF-8", extra=None):
    headers = dict(CORS)
    headers["Content-Type"] = ctype
    if extra:
        headers.update(extra)
    route.fulfill(status=status, headers=headers, body=body)


def thumb_png():
    img = Image.new("RGB", (96, 96), (232, 238, 250))
    d = ImageDraw.Draw(img)
    d.ellipse([18, 18, 66, 66], fill=(46, 96, 232))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


THUMB = thumb_png()


def handle_api(route, request):
    u = urlparse(request.url)
    q = parse_qs(u.query)
    m = request.method
    if m == "OPTIONS":
        fulfill(route, 204, b"")
        return
    path = u.path
    DRIVE["meta_requests"].append({"method": m, "path": path, "query": q})

    if path == "/drive/v3/files" and m == "GET":
        return list_files(route, q)
    if path == "/upload/drive/v3/files" and m == "POST":
        return start_session(route, request)
    if path == "/drive/v3/files" and m == "POST":
        if q.get("uploadType", [""])[0] == "multipart":
            return multipart_upload(route, request)
        return create_folder(route, request)
    if path == "/upload/drive/v3/files" and m == "PUT":
        return put_chunk(route, request, q)
    if path.startswith("/drive/v3/files/"):
        fid = unquote(path.rsplit("/", 1)[-1])
        if m == "GET" and q.get("alt", [""])[0] == "media":
            return send_media(route, fid)
        if m == "PATCH":
            return patch_file(route, request, fid)
        if m == "GET":
            return get_file(route, q, fid)
    fulfill(route, 404, jbody({"error": {"code": 404, "message": "not found"}}))


def list_files(route, q):
    qs = (q.get("q") or [""])[0]
    if "mimeType = 'application/vnd.google-apps.folder'" in qs:
        files = [
            {"id": fid, "name": name, "webViewLink": f"https://drive.google.com/drive/folders/{fid}"}
            for fid, name in DRIVE["folders"].items()
        ]
        return fulfill(route, 200, jbody({"files": files}))

    items = [f for f in DRIVE["files"].values() if not f["trashed"]]
    items.sort(key=lambda f: f["createdTime"], reverse=True)
    page_size = DRIVE["page_size"]
    token = (q.get("pageToken") or [None])[0]
    start = int(token) if token else 0
    page = items[start:start + page_size]
    resp = {"files": [
        {k: f[k] for k in ("id", "name", "mimeType", "size", "createdTime", "thumbnailLink")}
        for f in page
    ]}
    if start + page_size < len(items):
        resp["nextPageToken"] = str(start + page_size)
    fulfill(route, 200, jbody(resp))


def create_folder(route, request):
    body = json.loads(request.post_data or "{}")
    fid = new_id("folder")
    DRIVE["folders"][fid] = body.get("name")
    fulfill(route, 200, jbody({
        "id": fid, "name": body.get("name"),
        "webViewLink": f"https://drive.google.com/drive/folders/{fid}",
    }))


def start_session(route, request):
    body = json.loads(request.post_data or "{}")
    sid = new_id("sid")
    total = int(request.headers.get("x-upload-content-length") or 0)
    sess = {
        "name": body.get("name"), "mimeType": body.get("mimeType"),
        "parents": body.get("parents"), "total": total,
        "data": bytearray(), "chunks": 0, "fail_once": bool(
            re.search(r"\.mp4$", body.get("name") or "", re.I)
        ), "failed": False,
    }
    DRIVE["sessions"][sid] = sess
    loc = f"https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&upload_id={sid}"
    fulfill(route, 200, b"", extra={"Location": loc})


def finish_session(route, sess):
    fid = new_id("file")
    data = bytes(sess["data"])
    item = {
        "id": fid, "name": sess["name"], "mimeType": sess["mimeType"],
        "size": str(len(data)), "createdTime": created_time(),
        "thumbnailLink": f"https://lh3.googleusercontent.com/thumb-{fid}=s220",
        "trashed": False, "parents": sess["parents"], "data": data,
    }
    DRIVE["files"][fid] = item
    fulfill(route, 200, jbody({
        "id": fid, "name": item["name"], "mimeType": item["mimeType"],
        "size": item["size"], "createdTime": item["createdTime"],
        "thumbnailLink": item["thumbnailLink"],
    }))


def put_chunk(route, request, q):
    sid = (q.get("upload_id") or [""])[0]
    sess = DRIVE["sessions"].get(sid)
    if not sess:
        return fulfill(route, 404, jbody({"error": {"code": 404}}))
    cr = request.headers.get("content-range", "")
    data = request.post_data_buffer or b""

    if cr.startswith("bytes */"):
        if sess["total"] >= 0 and len(sess["data"]) >= sess["total"]:
            return finish_session(route, sess)
        extra = {}
        if sess["data"]:
            extra["Range"] = f"bytes=0-{len(sess['data']) - 1}"
        return fulfill(route, 308, b"", extra=extra)

    m = re.match(r"bytes (\d+)-(\d+)/(\d+)", cr)
    if not m:
        return fulfill(route, 400, jbody({"error": {"code": 400, "message": "bad range"}}))
    start, end, total = (int(x) for x in m.groups())

    if sess["fail_once"] and sess["chunks"] == 1 and not sess["failed"]:
        sess["failed"] = True
        DRIVE["chunks"].append((sid, start, end, 503))
        return fulfill(route, 503, jbody({"error": {"code": 503, "message": "backend error"}}))

    if start != len(sess["data"]):
        extra = {}
        if sess["data"]:
            extra["Range"] = f"bytes=0-{len(sess['data']) - 1}"
        DRIVE["chunks"].append((sid, start, end, 308))
        return fulfill(route, 308, b"", extra=extra)

    sess["data"] += data
    sess["chunks"] += 1
    DRIVE["chunks"].append((sid, start, end, 200 if len(sess["data"]) >= total else 308))
    if len(sess["data"]) >= total:
        return finish_session(route, sess)
    fulfill(route, 308, b"", extra={"Range": f"bytes=0-{len(sess['data']) - 1}"})


def multipart_upload(route, request):
    raw = request.post_data_buffer or b""
    text = raw.decode("utf-8", "ignore")
    name_m = re.search(r'"name":\s*"([^"]+)"', text)
    type_m = re.search(r'"mimeType":\s*"([^"]+)"', text)
    fid = new_id("file")
    DRIVE["files"][fid] = {
        "id": fid, "name": name_m.group(1) if name_m else "file",
        "mimeType": type_m.group(1) if type_m else "application/octet-stream",
        "size": "0", "createdTime": created_time(), "thumbnailLink": "",
        "trashed": False, "parents": [], "data": b"",
    }
    fulfill(route, 200, jbody({"id": fid, "name": DRIVE["files"][fid]["name"], "size": "0"}))


def get_file(route, q, fid):
    f = DRIVE["files"].get(fid)
    if not f:
        return fulfill(route, 404, jbody({"error": {"code": 404}}))
    fulfill(route, 200, jbody({k: f[k] for k in ("id", "name", "mimeType", "size", "createdTime")}))


def send_media(route, fid):
    f = DRIVE["files"].get(fid)
    if not f:
        return fulfill(route, 404, jbody({"error": {"code": 404}}))
    fulfill(route, 200, f["data"], ctype=f["mimeType"] or "application/octet-stream")


def patch_file(route, request, fid):
    f = DRIVE["files"].get(fid)
    if not f:
        return fulfill(route, 404, jbody({"error": {"code": 404}}))
    body = json.loads(request.post_data or "{}")
    if "trashed" in body:
        f["trashed"] = bool(body["trashed"])
        DRIVE["patches"].append((fid, f["trashed"]))
    fulfill(route, 200, jbody({"id": fid}))


GSI_STUB = """
window.google = window.google || {};
window.google.accounts = window.google.accounts || {};
window.google.accounts.oauth2 = {
  initTokenClient: function (cfg) {
    return {
      requestAccessToken: function (opts) {
        window.__tokenRequests = (window.__tokenRequests || 0) + 1;
        setTimeout(function () {
          cfg.callback({ access_token: 'mock-access-token', expires_in: 3600, scope: cfg.scope });
        }, 10);
      }
    };
  },
  revoke: function (tk, cb) { window.__revoked = tk; if (cb) cb({ successful: true }); }
};
"""


def handle_thumb(route, request):
    if request.method == "OPTIONS":
        return fulfill(route, 204, b"")
    fulfill(route, 200, THUMB, ctype="image/png")


# ══════════════════════════════════════════════════════════════
#  테스트 자료
# ══════════════════════════════════════════════════════════════
def make_jpeg(w, h, quality=92):
    rng = np.random.default_rng(7)
    arr = rng.integers(0, 255, size=(h, w, 3), dtype=np.uint8)
    img = Image.fromarray(arr, "RGB")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w // 2, h // 3], fill=(40, 90, 220))
    d.ellipse([w // 3, h // 3, w * 2 // 3, h * 2 // 3], fill=(250, 200, 60))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


PHOTO = make_jpeg(1400, 1050, 88)          # 약 1MB
VIDEO = b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 9766  # 약 2.5MB
BIG_PHOTO = make_jpeg(3000, 2250, 92)      # 압축 테스트용 큰 사진

print(f"사진 {len(PHOTO)/1024/1024:.2f}MB · 영상 {len(VIDEO)/1024/1024:.2f}MB · 큰 사진 {len(BIG_PHOTO)/1024/1024:.2f}MB")


def qr_text_from_canvas(page):
    data = page.evaluate("document.getElementById('qrCanvas').toDataURL('image/png')")
    raw = np.frombuffer(__import__("base64").b64decode(data.split(",", 1)[1]), np.uint8)
    img = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    detector = cv2.QRCodeDetector()
    text, _, _ = detector.detectAndDecode(img)
    return text, img


def main():
    httpd = serve()
    console_errors = []

    with sync_playwright() as p:
        browser = p.chromium.launch()

        # ── 모바일 ────────────────────────────────────────────
        ctx = browser.new_context(
            viewport={"width": 390, "height": 844},
            user_agent=("Mozilla/5.0 (Linux; Android 14; SM-S928N) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36"),
            service_workers="block",
            permissions=["clipboard-read", "clipboard-write"],
        )
        ctx.add_init_script("window.__YW_CHUNK_SIZE__ = 1000000;")
        page = ctx.new_page()
        page.route("https://accounts.google.com/gsi/client", lambda r, q: r.fulfill(
            status=200, headers={"Content-Type": "application/javascript", **CORS}, body=GSI_STUB))
        page.route("https://www.googleapis.com/**", lambda r, q: handle_api(r, q))
        page.route("https://lh3.googleusercontent.com/**", handle_thumb)
        page.on("console", lambda msg: console_errors.append(msg.text)
                if msg.type == "error" and "status of 503" not in msg.text else None)
        page.on("pageerror", lambda err: console_errors.append(str(err)))

        print("\n[모바일 390x844]")
        page.goto(BASE + "/index.html", wait_until="load")
        page.wait_for_timeout(300)

        check("앱 제목", "용우 전송함" in page.title(), page.title())
        check("연결 전 상태 문구", page.inner_text("#connText") == "구글 드라이브 연결하기",
              page.inner_text("#connText"))
        check("보내기 큰 버튼 높이 ≥ 60px",
              page.locator("#btnPick").bounding_box()["height"] >= 60,
              f"{page.locator('#btnPick').bounding_box()['height']:.0f}px")
        check("본문 글자 17px", page.evaluate("getComputedStyle(document.body).fontSize") == "17px")
        check("가로 넘침 없음",
              page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"),
              page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]"))
        check("모바일에선 드래그 영역 숨김", not page.locator("#dropZone").is_visible())
        check("파일 선택 accept", "image/*" in page.get_attribute("#fileInput", "accept")
              and "video/*" in page.get_attribute("#fileInput", "accept"))
        check("연결 전 빈 목록 안내", "연결하면 전송함이 보입니다" in page.inner_text("#listEmpty"))

        # 연결 전 보내기는 연결 안내 모달
        page.click("#btnPick")
        page.wait_for_selector("#modal:not([hidden])")
        check("연결 전 보내기 → 연결 안내 모달", "먼저 구글 드라이브에 연결" in page.inner_text("#modalTitle"),
              page.inner_text("#modalTitle"))
        page.click("#modalActs button.primary")
        page.wait_for_function("document.getElementById('connText').textContent.indexOf('연결됨') >= 0", timeout=10000)
        check("연결 후 상태 표시", "연결됨" in page.inner_text("#connText"), page.inner_text("#connText"))
        check("폴더 생성", "용우 전송함 (폰→PC)" in DRIVE["folders"].values(), DRIVE["folders"])
        folder_id = list(DRIVE["folders"])[0]
        check("폴더 바로가기 링크", folder_id in page.get_attribute("#folderLink", "href"),
              page.get_attribute("#folderLink", "href"))
        check("연결 후 빈 목록 안내", "아직 보낸 사진·영상이 없습니다" in page.inner_text("#listEmpty"))

        # ── 업로드 ──────────────────────────────────────────
        page.set_input_files("#fileInput", [
            {"name": "IMG_20261202_1401.jpg", "mimeType": "image/jpeg", "buffer": PHOTO},
            {"name": "VID_20261202_1402.mp4", "mimeType": "video/mp4", "buffer": VIDEO},
        ])
        page.wait_for_selector(".q-item")
        check("대기열 2개 표시", page.locator(".q-item").count() == 2, page.locator(".q-item").count())
        check("대기열 파일명 표시", "IMG_20261202_1401.jpg" in page.inner_text("#queue"))
        page.wait_for_function("document.querySelectorAll('.q-item.done').length >= 2", timeout=40000)
        check("2개 전송 완료", page.locator(".q-item.done").count() == 2)
        check("진행 바 100%", page.evaluate(
            "Array.from(document.querySelectorAll('.q-item.done .q-bar i')).every(function(i){return i.style.width==='100%'})"))

        sids = {v["name"]: k for k, v in DRIVE["sessions"].items()}
        vid_chunks = [c for c in DRIVE["chunks"] if c[0] == sids["VID_20261202_1402.mp4"]]
        check("영상 1MB 청크 3회 이상", len([c for c in vid_chunks if c[3] in (200, 308)]) >= 3,
              f"{len(vid_chunks)}회 {vid_chunks}")
        check("영상 503 한 번 → 이어올리기로 완료", any(c[3] == 503 for c in vid_chunks) and
              DRIVE["sessions"][sids["VID_20261202_1402.mp4"]]["failed"], vid_chunks)
        check("원본 그대로 전송(크기 일치)",
              [f for f in DRIVE["files"].values() if f["name"] == "VID_20261202_1402.mp4"][0]["size"] == str(len(VIDEO)),
              [f["size"] for f in DRIVE["files"].values()])
        check("드라이브 폴더에 저장", all(
            f["parents"] == [folder_id] for f in DRIVE["files"].values()), [f["parents"] for f in DRIVE["files"].values()])

        page.wait_for_function("document.querySelectorAll('.file').length >= 2", timeout=10000)
        check("목록 2개", page.locator(".file").count() == 2, page.locator(".file").count())
        first_name = page.locator(".file .f-name").first.inner_text()
        check("목록 최신순(영상이 먼저)", first_name == "VID_20261202_1402.mp4", first_name)
        # 날짜 문구는 '오늘 …' 또는 '12월 2일 …'처럼 실행 날짜에 따라 달라지므로
        # 용량·시각·종류가 함께 표시되는지로 확인한다.
        meta_txt = page.locator(".file .f-meta").first.inner_text()
        check("목록에 용량·날짜",
              re.search(r"MB\s·\s(?:\d+월 \d+일 |오늘 )?(?:오전|오후) \d+:\d\d\s·\s영상", meta_txt) is not None,
              meta_txt)
        page.wait_for_timeout(800)
        check("썸네일 로드", page.evaluate(
            "Array.from(document.querySelectorAll('.file img')).some(function(i){return i.src.indexOf('blob:')===0 && i.classList.contains('on')})"))

        # ── 압축 전송 ────────────────────────────────────────
        page.click("label.toggle")
        check("압축 토글 켜짐", page.is_checked("#optCompress"))
        page.set_input_files("#fileInput", [
            {"name": "IMG_BIG_20261202.jpg", "mimeType": "image/jpeg", "buffer": BIG_PHOTO},
        ])
        page.wait_for_function("document.querySelectorAll('.q-item.done').length >= 3", timeout=40000)
        big = [f for f in DRIVE["files"].values() if f["name"] == "IMG_BIG_20261202.jpg"]
        check("압축 시 .jpg 이름", len(big) == 1, list(f["name"] for f in DRIVE["files"].values()))
        if big:
            check("압축 시 용량 감소", int(big[0]["size"]) < len(BIG_PHOTO),
                  f"{int(big[0]['size'])/1024/1024:.2f}MB < {len(BIG_PHOTO)/1024/1024:.2f}MB")
            check("압축 시 image/jpeg", big[0]["mimeType"] == "image/jpeg", big[0]["mimeType"])

        # ── 내려받기 ────────────────────────────────────────
        target = [f for f in DRIVE["files"].values() if f["name"] == "IMG_20261202_1401.jpg"][0]
        idx = page.evaluate(
            "Array.from(document.querySelectorAll('.file')).findIndex(function(el){return el.textContent.indexOf('IMG_20261202_1401.jpg')>=0})")
        with page.expect_download(timeout=15000) as di:
            page.locator(".file").nth(idx).locator(".f-btn").first.click()
        dl = di.value
        saved = Path(dl.path()).read_bytes()
        check("내려받기 파일명", dl.suggested_filename == "IMG_20261202_1401.jpg", dl.suggested_filename)
        check("내려받기 바이트 일치", saved == target["data"], f"{len(saved)} vs {len(target['data'])}")

        # ── 사진 크게 보기 ──────────────────────────────────
        page.locator(".file").nth(idx).locator(".thumb").click()
        page.wait_for_selector("#lightbox:not([hidden])")
        page.wait_for_selector("#lightbox img", timeout=10000)
        check("사진 크게 보기", page.locator("#lightbox img").is_visible())
        page.click("#lbClose")
        check("사진 보기 닫기", page.locator("#lightbox").is_hidden())

        # ── 휴지통 + 되돌리기 ───────────────────────────────
        page.locator(".file").nth(idx).locator(".f-btn.del").click()
        page.wait_for_selector("#modal:not([hidden])")
        check("휴지통 확인 모달", "휴지통으로 옮길까요" in page.inner_text("#modalTitle"),
              page.inner_text("#modalTitle"))
        page.click("#modalActs button.danger")
        page.wait_for_function(
            "Array.from(document.querySelectorAll('.file .f-name')).every(function(n){return n.textContent!=='IMG_20261202_1401.jpg'})",
            timeout=10000)
        check("목록에서 사라짐", page.locator(".file").count() == 2, page.locator(".file").count())
        check("드라이브 휴지통 처리", (target["id"], True) in DRIVE["patches"], DRIVE["patches"])
        page.wait_for_selector(".toast .t-act")
        page.locator(".toast .t-act").last.click()
        page.wait_for_function(
            "Array.from(document.querySelectorAll('.file .f-name')).some(function(n){return n.textContent==='IMG_20261202_1401.jpg'})",
            timeout=10000)
        check("되돌리기로 복원", (target["id"], False) in DRIVE["patches"], DRIVE["patches"])

        # ── 주소 복사 ───────────────────────────────────────
        page.click("#btnCopy")
        page.wait_for_timeout(200)
        clip = page.evaluate("navigator.clipboard.readText()")
        check("주소 복사", clip.strip() == BASE + "/", clip)
        check("복사 토스트", "복사했습니다" in page.inner_text("#toastWrap"), page.inner_text("#toastWrap"))

        # ── QR ──────────────────────────────────────────────
        qr_text, qr_img = qr_text_from_canvas(page)
        cv2.imwrite(str(ART / "qr.png"), qr_img)
        check("QR이 접속 주소와 일치", qr_text == BASE + "/", qr_text)

        # ── 예전 파일 더 보기 ───────────────────────────────
        DRIVE["page_size"] = 2
        page.click("#btnRefresh")
        page.wait_for_timeout(600)
        check("첫 페이지 2개 + 더 보기", page.locator(".file").count() == 2 and page.locator("#btnMore").is_visible(),
              page.locator(".file").count())
        page.click("#btnMore")
        page.wait_for_function("document.querySelectorAll('.file').length >= 3", timeout=10000)
        check("더 보기로 나머지 로드", page.locator(".file").count() == 3, page.locator(".file").count())
        DRIVE["page_size"] = 100

        # ── 설정 유지 ───────────────────────────────────────
        page.reload(wait_until="load")
        page.wait_for_function("document.getElementById('connText').textContent.indexOf('연결됨') >= 0", timeout=10000)
        check("새로고침 후 자동 연결", "연결됨" in page.inner_text("#connText"))
        check("압축 설정 유지", page.is_checked("#optCompress"))
        page.wait_for_function("document.querySelectorAll('.file').length >= 3", timeout=10000)
        check("새로고침 후 목록 유지", page.locator(".file").count() == 3, page.locator(".file").count())

        check("가로 넘침 없음(작업 후)",
              page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))
        check("모바일 콘솔 오류 0건", len(console_errors) == 0, console_errors[:4])
        page.wait_for_timeout(4800)
        page.evaluate("window.scrollTo(0,0)")
        page.wait_for_timeout(400)
        page.screenshot(path=str(ART / "mobile.png"), full_page=True)
        page.screenshot(path=str(ROOT / "preview-mobile.png"), full_page=False)
        ctx.close()

        # ── PC 1024x768 ────────────────────────────────────
        print("\n[PC 1024x768]")
        errs2 = []
        ctx2 = browser.new_context(viewport={"width": 1024, "height": 768}, service_workers="block")
        p2 = ctx2.new_page()
        p2.route("https://accounts.google.com/gsi/client", lambda r, q: r.fulfill(
            status=200, headers={"Content-Type": "application/javascript", **CORS}, body=GSI_STUB))
        p2.route("https://www.googleapis.com/**", lambda r, q: handle_api(r, q))
        p2.route("https://lh3.googleusercontent.com/**", handle_thumb)
        p2.on("console", lambda msg: errs2.append(msg.text) if msg.type == "error" else None)
        p2.on("pageerror", lambda err: errs2.append(str(err)))
        p2.goto(BASE + "/index.html", wait_until="load")
        p2.wait_for_timeout(300)
        check("PC 드래그 영역 보임", p2.locator("#dropZone").is_visible())
        box_list = p2.locator("#listCard").bounding_box()
        box_send = p2.locator("#sendCard").bounding_box()
        box_pc = p2.locator("#pcCard").bounding_box()
        check("PC 2단 배치(전송함 왼쪽 · 보내기/안내 오른쪽)",
              box_list["x"] < box_send["x"] and abs(box_list["y"] - box_send["y"]) < 2
              and box_send["y"] < box_pc["y"],
              f"list={box_list} send={box_send} pc={box_pc}")
        check("PC에서 단계 번호 숨김", not p2.locator("#sendCard .step").is_visible())
        check("PC 안내 문구 전환", "휴대폰에서도 보내기" in p2.inner_text("#pcTitle"), p2.inner_text("#pcTitle"))
        p2.click("#btnConn")
        p2.wait_for_function("document.getElementById('connText').textContent.indexOf('연결됨') >= 0", timeout=10000)
        p2.wait_for_function("document.querySelectorAll('.file').length >= 3", timeout=10000)
        check("PC에서 목록 보임", p2.locator(".file").count() == 3, p2.locator(".file").count())
        qr_text2, _ = qr_text_from_canvas(p2)
        check("PC QR 일치", qr_text2 == BASE + "/", qr_text2)
        check("PC 가로 넘침 없음", p2.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))
        check("PC 콘솔 오류 0건", len(errs2) == 0, errs2[:4])
        p2.wait_for_timeout(4800)
        p2.evaluate("window.scrollTo(0,0)")
        p2.wait_for_timeout(300)
        p2.screenshot(path=str(ART / "pc.png"), full_page=True)
        p2.screenshot(path=str(ROOT / "preview-pc.png"), full_page=False)
        ctx2.close()
        browser.close()

    httpd.shutdown()

    print("\n" + "=" * 60)
    print(f"통과 {sum(1 for r in results if r[0])}/{len(results)}")
    if failures:
        print("실패:")
        for f in failures:
            print(" -", f)
    print("=" * 60)


if __name__ == "__main__":
    main()
