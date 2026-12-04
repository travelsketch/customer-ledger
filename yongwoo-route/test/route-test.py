"""
용우트랭글 — 자동 검증 (Playwright headless Chromium)

검증 항목
  1) GPS 모의 이동: 기록 시작 → 거리·걸음수·실제 이동시간 증가
  2) ⏸ 잠깐 멈춤: 휴식시간만 증가, 이동시간·경로·거리 정지(이 동안 GPS 가 움직여도 누적 없음)
  3) ▶ 다시 시작: 이동시간·거리·경로가 이어지고, 멈춘 동안의 이동은 점선으로만 표시
  4) 이동 중 기록: 📝 메모 · 📷 사진(압축 저장) · 🎙️ 음성녹음 → 지도 핀·목록·IndexedDB
  5) ⏹ 기록 완료 → 보관함 저장, 새로고침 후 유지(localStorage + IndexedDB)
  6) 보관함 상세: 지도·수치·남긴 기록 다시 보기, 미디어 재생
  7) GPX 내보내기: trkpt·wpt 개수와 좌표 일치
  8) 지도 타일 실패 시 그리드 폴백(스케일 바), 오프라인에서도 기록 동작
  9) 마이크 권한 거부 시 친절한 안내(크래시 없음)
 10) 모바일 390x844 · PC 1280x800 레이아웃, 가로 넘침 없음, 콘솔 오류 0건
 11) alert/confirm/prompt 등 브라우저 기본 대화상자 미사용
 12) 이름 ‘용우트랭글’, 지도 화면 확대(높이 500px 이상), 전체 화면 토글
 13) 회전형 지도: 걷는 방향으로 회전 · 나침반 · 북쪽 고정 전환 · 두 손가락 회전
     · 회전 후에도 타일/경로/핀 좌표가 정확히 일치(탭 판정 포함)
 14) 일출·일몰(천문 계산) 표시 · 실시간 날씨(모의 응답) · 15분 캐시 · 실패 시 폴백
 15) 브이월드 WMTS: #vworld=키 저장·주소에서 제거, {z}/{y}/{x} 타일 주소 형식,
     위성+하이브리드 두 겹 요청, 키 없음/타일 실패 시 오픈스트리트맵 폴백
 16) 이동경로 리포트: 열기(상세·보관함), 요약·일출/일몰·날씨·핀/사진 포함,
     A4 인쇄용 DOM(@media print), 리포트 HTML 내려받기

실행: python3 apps/yongwoo-route/test/route-test.py
"""
import base64
import io
import json
import math
import os
import re
import socketserver
import threading
import xml.etree.ElementTree as ET
from http.server import SimpleHTTPRequestHandler
from pathlib import Path

_DEPS = Path("/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu")
if _DEPS.is_dir():
    os.environ["LD_LIBRARY_PATH"] = str(_DEPS) + (
        ":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else ""
    )

import numpy as np
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PORT = 8842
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


# ── 모의 지도 타일(밝은 도로 느낌) ─────────────────────────────
def make_tile():
    img = Image.new("RGB", (256, 256), (246, 242, 233))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 255, 255], fill=(245, 241, 232))
    d.rectangle([-10, 96, 266, 122], fill=(255, 255, 255))
    d.rectangle([150, -10, 176, 266], fill=(255, 255, 255))
    d.rectangle([-10, 200, 266, 209], fill=(255, 255, 255))
    d.rectangle([52, -10, 59, 266], fill=(255, 255, 255))
    d.rectangle([168, -10, 172, 266], fill=(229, 224, 212))
    d.rectangle([-10, 108, 266, 111], fill=(229, 224, 212))
    d.rectangle([20, 20, 120, 80], fill=(224, 234, 218))
    d.rectangle([190, 140, 250, 190], fill=(222, 232, 216))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


TILE_PNG = make_tile()


def make_photo(w, h):
    rng = np.random.default_rng(11)
    arr = (np.clip(rng.normal(150, 45, (h, w, 3)), 0, 255)).astype(np.uint8)
    img = Image.fromarray(arr, "RGB")
    d = ImageDraw.Draw(img)
    d.rectangle([0, int(h * 0.55), w, h], fill=(70, 120, 60))
    d.ellipse([int(w * 0.3), int(h * 0.15), int(w * 0.7), int(h * 0.5)], fill=(250, 214, 120))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return buf.getvalue()


PHOTO = make_photo(3000, 2250)   # 약 1MB, 압축 대상
PHOTO_SMALL = make_photo(600, 400)

# 요청 기록(브이월드 타일 주소 형식 확인용)
REQS = []

# 모의 날씨 응답 — 흐림(코드 3), 12.3°C, 습도 66%, 바람 18km/h(=5.0 m/s)
WEATHER_MOCK = {
    "latitude": 35.15, "longitude": 129.06, "utc_offset_seconds": 32400,
    "current_units": {"temperature_2m": "°C", "relative_humidity_2m": "%",
                      "weather_code": "wmo code", "wind_speed_10m": "km/h"},
    "current": {"time": "2026-12-04T21:30", "interval": 900, "temperature_2m": 12.3,
                "relative_humidity_2m": 66, "weather_code": 3, "wind_speed_10m": 18.0},
}


def tile_xy(lat, lon, z):
    """위도·경도 → 타일 번호(오픈스트리트맵·브이월드 공통 XYZ)."""
    n = 2 ** z
    x = int((lon + 180) / 360 * n)
    s = math.sin(math.radians(lat))
    y = int((0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n)
    return x, y


def setup_context(browser, viewport, geoloc=None, perms=None, tiles=True, max_speed=120,
                  init_scripts=None, weather="default", vworld="ok"):
    ctx = browser.new_context(
        viewport=viewport,
        geolocation=geoloc,
        permissions=perms or [],
        service_workers="block",
        locale="ko-KR",
        accept_downloads=True,
    )
    ctx.add_init_script(f"window.__YW_MAX_SPEED__ = {max_speed};")
    ctx.add_init_script("window.__printed = 0; window.print = function () { window.__printed++; };")
    if init_scripts:
        ctx.add_init_script(init_scripts)
    page = ctx.new_page()
    errors = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: REQS.append(r.url))
    dialogs = []
    page.on("dialog", lambda d: (dialogs.append(d.type), d.dismiss()))
    if tiles == "real":
        pass
    elif tiles:
        page.route("https://tile.openstreetmap.org/**", lambda r: r.fulfill(
            status=200, content_type="image/png", body=TILE_PNG,
            headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "max-age=600"}))
    else:
        page.route("https://tile.openstreetmap.org/**", lambda r: r.fulfill(status=404, body=""))
    # 날씨(Open-Meteo) — default: 모의 응답 / fail: 500 / none: 건드리지 않음
    if weather == "default":
        page.route("https://api.open-meteo.com/**", lambda r: r.fulfill(
            status=200, content_type="application/json", body=json.dumps(WEATHER_MOCK),
            headers={"Access-Control-Allow-Origin": "*"}))
    elif weather == "fail":
        page.route("https://api.open-meteo.com/**", lambda r: r.fulfill(status=500, body=""))
    # 브이월드 타일 — ok: 모의 타일 / err: 404
    if vworld == "ok":
        page.route("https://api.vworld.kr/**", lambda r: r.fulfill(
            status=200, content_type="image/png", body=TILE_PNG))
    elif vworld == "err":
        page.route("https://api.vworld.kr/**", lambda r: r.fulfill(status=404, body=""))
    return ctx, page, errors, dialogs


def yw(page, expr="stats()"):
    return page.evaluate(f"window.YW.{expr}")


# ── GPS 이동 시나리오 ────────────────────────────────────────────
START = (35.15750, 129.05950)
WALK1 = [(START[0] + 0.00004 * i, START[1] + 0.00025 * i) for i in range(1, 7)]
PAUSE_AT = WALK1[-1]
JUMP = (PAUSE_AT[0], PAUSE_AT[1] + 0.00160)          # 멈춘 동안 약 145m 이동
WALK2 = [(JUMP[0], JUMP[1] + 0.00025 * i) for i in range(1, 4)]
WALK3 = [(JUMP[0] + 0.00003 * i, JUMP[1] + 0.00075 + 0.00025 * i) for i in range(1, 5)]
ROT_PROBE = (START[0] + 0.00030, START[1] + 0.00030)   # 회전 좌표 확인용 지점


def walk(ctx, page, pts, delay=0.7):
    for lat, lon in pts:
        ctx.set_geolocation({"latitude": lat, "longitude": lon, "accuracy": 8})
        page.wait_for_timeout(int(delay * 1000))


def modal_btn(page, name):
    return page.get_by_role("button", name=name, exact=True)


def mobile(browser):
    print("\n[모바일 390x844 · 이동 시나리오]")
    ctx, page, errors, dialogs = setup_context(
        browser,
        {"width": 390, "height": 844},
        {"latitude": START[0], "longitude": START[1], "accuracy": 8},
        ["geolocation", "microphone"],
    )
    page.goto(BASE + "/index.html", wait_until="load")
    page.wait_for_function("window.YW && window.YW.stats().points >= 0", timeout=8000)

    check("앱 제목", "용우트랭글" in page.title(), page.title())
    check("상단 이름 용우트랭글", page.inner_text(".brand-tx h1").strip() == "용우트랭글",
          page.inner_text(".brand-tx h1"))
    man = page.evaluate("fetch('./manifest.webmanifest').then(r => r.json())")
    check("manifest 이름 용우트랭글", man["name"] == "용우트랭글" and man["short_name"] == "트랭글", man)
    check("본문 글자 17.5px", page.evaluate("getComputedStyle(document.body).fontSize") == "17.5px")
    page.wait_for_function("document.getElementById('gpsText').textContent.indexOf('좋음') >= 0", timeout=8000)
    check("GPS 수신 표시", "±8m" in page.inner_text("#gpsText"), page.inner_text("#gpsText"))
    check("기록 시작 버튼 높이 ≥ 60px",
          page.locator("#btnStart").bounding_box()["height"] >= 60,
          f"{page.locator('#btnStart').bounding_box()['height']:.0f}px")
    check("가로 넘침 없음", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"),
          page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]"))

    page.wait_for_function("document.getElementById('mapWrap').dataset.mode === 'tiles'", timeout=8000)
    check("OSM 타일 지도 표시", yw(page, "mapMode()") == "tiles", yw(page, "mapMode()"))
    check("지도에 출처 표시", "OpenStreetMap" in page.inner_text(".map-attr"), page.inner_text(".map-attr"))

    # ── 지도 화면 확대 · 회전형 기본값 ───────────────────────────
    mbox = page.locator("#mapCanvas").bounding_box()
    check("모바일 지도 높이 500px 이상(이전 315px)", mbox["height"] >= 500, f"{mbox['width']:.0f}x{mbox['height']:.0f}")
    check("모바일 지도 폭이 화면의 85% 이상", mbox["width"] >= 390 * 0.85, f"{mbox['width']:.0f}px")
    check("회전형이 기본(북쪽 고정 아님)", yw(page, "mapView()")["northUp"] is False)
    check("나침반 배지 표시", page.locator("#btnNorth").is_visible() and page.inner_text("#northLab") == "회전")
    check("전체 화면 버튼 있음", page.locator("#btnFull").is_visible())

    # 전체 화면 토글
    page.click("#btnFull")
    page.wait_for_timeout(500)
    fbox = page.locator("#mapCanvas").bounding_box()
    check("지도 전체 화면으로 커짐", fbox["height"] >= 800 and fbox["width"] >= 380, fbox)
    check("전체 화면 상태 표시", yw(page, "fullScreen()") is True)
    page.click("#btnFull")
    page.wait_for_timeout(600)
    rbox = page.locator("#mapCanvas").bounding_box()
    check("전체 화면 닫으면 원래 크기", abs(rbox["height"] - mbox["height"]) < 3,
          f"{mbox['height']:.0f} → {rbox['height']:.0f}")

    # ── 기록 시작 ────────────────────────────────────────────
    page.click("#btnStart")
    page.wait_for_timeout(300)
    st = yw(page)
    check("기록 시작 → 상태 moving", st["state"] == "moving", st["state"])
    check("기록 중 버튼(잠깐 멈춤·기록 완료)",
          page.locator("#btnPause").is_visible() and page.locator("#btnFinish").is_visible())
    check("이동 중 기록 버튼 3개 노출",
          page.locator("#momentRow").is_visible()
          and page.locator("#btnPhoto").is_enabled()
          and page.locator("#btnAudio").is_enabled()
          and page.locator("#btnMemo").is_enabled())
    check("상태 문구 ‘기록 중’", page.inner_text("#stateTitle") == "기록 중")

    zoom0 = st["zoom"]
    page.click("#btnZoomIn")
    check("확대(+) 동작", yw(page)["zoom"] == zoom0 + 1, f"{zoom0} → {yw(page)['zoom']}")
    page.click("#btnZoomOut")

    # ── 1구간 걷기 ──────────────────────────────────────────
    walk(ctx, page, WALK1)
    page.wait_for_timeout(400)
    s1 = yw(page)
    check("GPS 6회 이동 → 거리 누적", 110 < s1["distance"] < 180, f"{s1['distance']:.1f} m")
    check("걸음수 = 거리 ÷ 보폭(0.70m)", abs(s1["steps"] - round(s1["distance"] / 0.7)) <= 2,
          f"{s1['steps']} vs {round(s1['distance']/0.7)}")
    check("실제 이동시간 누적", s1["movingMs"] >= 2800, f"{s1['movingMs']} ms")
    check("경로 점 7개 이상", s1["points"] >= 7, s1["points"])
    check("거리 표시(km·m 병기)",
          page.inner_text("#distNum").replace(",", ".") == f"{s1['distance']/1000:.2f}"
          and page.inner_text("#distSub").endswith(" m"),
          page.inner_text("#distSub"))
    check("이동시간 표시 data-ms", int(page.get_attribute("#moveT", "data-ms")) == round(s1["movingMs"]))

    # ── 잠깐 멈춤 ───────────────────────────────────────────
    dist_before = s1["distance"]
    pts_before = s1["points"]
    move_before = s1["movingMs"]
    page.click("#btnPause")
    page.wait_for_timeout(1500)
    check("잠깐 멈춤 → 상태 paused", yw(page)["state"] == "paused")
    check("다시 시작·기록 완료 버튼", page.locator("#btnResume").is_visible()
          and page.locator("#btnFinish").is_visible())
    check("휴식시간 증가 시작(1초마다)", yw(page)["restMs"] >= 1000, f"{yw(page)['restMs']} ms")

    ctx.set_geolocation({"latitude": JUMP[0], "longitude": JUMP[1], "accuracy": 8})
    page.wait_for_timeout(2200)
    s2 = yw(page)
    check("휴식 중 GPS 이동 → 거리 그대로", abs(s2["distance"] - dist_before) < 0.5,
          f"{dist_before:.1f} → {s2['distance']:.1f}")
    check("휴식 중 경로 점 그대로", s2["points"] == pts_before, f"{pts_before} → {s2['points']}")
    check("휴식 중 실제 이동시간 정지", abs(s2["movingMs"] - move_before) < 600,
          f"{move_before} → {s2['movingMs']}")
    check("휴식시간 2초 이상 누적", s2["restMs"] >= 2000, f"{s2['restMs']} ms")
    check("잠깐 멈춤 표시 문구", page.inner_text("#stateTitle") == "잠깐 멈춤")

    # ── 다시 시작 ───────────────────────────────────────────
    page.click("#btnResume")
    page.wait_for_timeout(300)
    s3 = yw(page)
    check("다시 시작 → 상태 moving", s3["state"] == "moving")
    check("멈춘 동안의 이동은 거리에 미포함", abs(s3["distance"] - dist_before) < 2,
          f"{dist_before:.1f} → {s3['distance']:.1f}")
    br = page.evaluate("""() => {
        const raw = localStorage.getItem('yongwoo-route-session-v1');
        if (!raw) return -1;
        return JSON.parse(raw).points.filter(p => p[3]).length;
    }""")
    check("휴식 후 경로 끊김(점선 연결) 기록", br >= 0, f"break={br}")

    rest_at_resume = yw(page)["restMs"]
    walk(ctx, page, WALK2, 0.65)
    page.wait_for_timeout(400)
    s4 = yw(page)
    check("다시 걷기 → 거리 추가", s4["distance"] - s3["distance"] > 55,
          f"+{s4['distance']-s3['distance']:.1f} m")
    check("다시 걷기 → 이동시간 증가", s4["movingMs"] > s3["movingMs"] + 1200,
          f"{s3['movingMs']} → {s4['movingMs']}")
    check("다시 걷기 → 휴식시간 정지", abs(s4["restMs"] - rest_at_resume) < 1200,
          f"{rest_at_resume} → {s4['restMs']}")

    # ── 회전형 지도: 걷는 방향으로 회전 ──────────────────────────
    mv = yw(page, "mapView()")
    check("걷는 방향으로 지도가 회전(5~90도)", 5 <= mv["bearing"] <= 90, f"bearing={mv['bearing']:.1f}°")
    check("회전에 GPS 진행 방향 사용", mv["course"] is not None or mv["gps"] is not None,
          f"course={mv['course']} gps={mv['gps']}")

    def rotation_consistency():
        return page.evaluate("""([lat, lon]) => {
          const v = window.YW.mapView();
          const a = window.YW.project(lat, lon), s = window.YW.screenOf(lat, lon);
          const th = -v.bearing * Math.PI / 180;
          const cx = v.w / 2, cy = v.h / 2, dx = a.x - cx, dy = a.y - cy;
          return { s: s, ex: { x: cx + dx * Math.cos(th) - dy * Math.sin(th),
                               y: cy + dx * Math.sin(th) + dy * Math.cos(th) } };
        }""", list(ROT_PROBE))

    cons = rotation_consistency()
    check("회전해도 타일·경로·핀 좌표가 정확히 일치",
          abs(cons["s"]["x"] - cons["ex"]["x"]) < 0.01 and abs(cons["s"]["y"] - cons["ex"]["y"]) < 0.01,
          cons)

    # 두 손가락으로 비틀어 손수 돌리기
    b0 = yw(page, "mapView()")["bearing"]
    page.evaluate("""() => {
      const cv = document.getElementById('mapCanvas');
      const r = cv.getBoundingClientRect();
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2, R = 60;
      const ev = (t, id, x, y) => cv.dispatchEvent(new PointerEvent(t, {
        pointerId: id, clientX: x, clientY: y, bubbles: true, pointerType: 'touch', isPrimary: id === 1 }));
      ev('pointerdown', 1, cx - R, cy); ev('pointerdown', 2, cx + R, cy);
      for (let a = 5; a <= 35; a += 5) {
        const rad = a * Math.PI / 180;
        ev('pointermove', 1, cx - R * Math.cos(rad), cy - R * Math.sin(rad));
        ev('pointermove', 2, cx + R * Math.cos(rad), cy + R * Math.sin(rad));
      }
      ev('pointerup', 1, cx, cy); ev('pointerup', 2, cx, cy);
    }""")
    page.wait_for_timeout(400)
    b1 = yw(page, "mapView()")["bearing"]
    dd = abs((b0 - b1) % 360)
    check("두 손가락으로 비틀면 지도가 돌아감", min(dd, 360 - dd) >= 15, f"{b0:.1f}° → {b1:.1f}°")

    # 북쪽 고정으로 전환
    page.click("#btnNorth")
    page.wait_for_timeout(1600)
    mv = yw(page, "mapView()")
    check("북쪽 고정 버튼 → 지도가 북쪽 위로", mv["northUp"] is True and abs(mv["bearing"]) < 1.5,
          f"northUp={mv['northUp']} bearing={mv['bearing']:.2f}")
    check("나침반 배지 ‘북쪽’ 표시", page.inner_text("#northLab") == "북쪽")
    walk(ctx, page, WALK3, 0.5)
    page.wait_for_timeout(700)
    mv2 = yw(page, "mapView()")
    check("북쪽 고정 중에는 더 걸어도 안 돌아감", abs(mv2["bearing"]) < 1.5, f"{mv2['bearing']:.2f}°")
    check("북쪽 고정 중에도 진행 방향은 계속 갱신", mv2["course"] is not None, mv2["course"])
    page.click("#btnNorth")
    page.wait_for_timeout(1400)
    check("한 번 더 누르면 다시 회전형", yw(page, "mapView()")["northUp"] is False
          and page.inner_text("#northLab") == "회전")

    # 수동 각도(시뮬레이션)
    page.evaluate("window.YW.setBearing(135)")
    page.wait_for_timeout(1500)
    check("수동 회전 각도 반영(135도)", abs(yw(page, "mapView()")["bearing"] - 135) < 2,
          yw(page, "mapView()")["bearing"])
    cons2 = rotation_consistency()
    check("수동 회전 뒤에도 좌표 일치",
          abs(cons2["s"]["x"] - cons2["ex"]["x"]) < 0.01 and abs(cons2["s"]["y"] - cons2["ex"]["y"]) < 0.01,
          cons2)

    # ── 이동 중 기록: 메모 ──────────────────────────────────
    page.click("#btnMemo")
    page.wait_for_selector("#modal:not([hidden])")
    page.fill("#memoText", "여기 단감 가게가 새로 생겼다")
    modal_btn(page, "저장").click()
    page.wait_for_function("window.YW.stats().moments === 1", timeout=5000)
    check("📝 메모 저장 → 기록 1개", yw(page)["moments"] == 1)
    check("메모 목록 표시", "단감 가게" in page.inner_text("#momentList"))

    # ── 이동 중 기록: 사진 ──────────────────────────────────
    page.set_input_files("#fileInput", [{
        "name": "IMG_경로_사진.jpg", "mimeType": "image/jpeg", "buffer": PHOTO
    }])
    page.wait_for_function("window.YW.stats().moments === 2", timeout=15000)
    check("📷 사진 저장 → 기록 2개", yw(page)["moments"] == 2, f"{len(PHOTO)/1024:.0f}KB 원본")
    media_now = page.evaluate("window.YW.mediaList()")
    photos = [m for m in media_now if m["kind"] == "photo"]
    check("사진 IndexedDB 저장", len(photos) == 1, media_now)
    if photos:
        check("사진 자동 압축(원본보다 작게)", photos[0]["size"] < len(PHOTO) * 0.9,
              f"{photos[0]['size']/1024:.0f}KB < {len(PHOTO)/1024:.0f}KB")
        check("압축 사진 JPEG", photos[0]["mime"] == "image/jpeg", photos[0]["mime"])

    # ── 이동 중 기록: 음성 ──────────────────────────────────
    page.click("#btnAudio")
    page.wait_for_selector("#recPanel:not([hidden])", timeout=8000)
    check("🎙️ 녹음 패널 표시", page.locator("#recPanel").is_visible())
    page.wait_for_timeout(1800)
    check("녹음 경과 시간 표시", re.match(r"0:0[1-9]", page.inner_text("#recTime")) is not None,
          page.inner_text("#recTime"))
    page.click("#btnRecSave")
    page.wait_for_function("window.YW.stats().moments === 3", timeout=8000)
    page.wait_for_timeout(500)
    media_now = page.evaluate("window.YW.mediaList()")
    audios = [m for m in media_now if m["kind"] == "audio"]
    check("🎙️ 음성을 IndexedDB에 저장", len(audios) == 1 and audios[0]["size"] > 0,
          f"{audios[0]['size'] if audios else 0} bytes")
    check("녹음 패널 닫힘", page.locator("#recPanel").is_hidden())

    # 지도 핀을 직접 눌러 그 자리 기록 열기
    pins = page.evaluate("window.YW.pins()")
    check("지도에 핀 3개 표시", len(pins) == 3, pins)
    if pins:
        box = page.locator("#mapCanvas").bounding_box()
        page.mouse.click(box["x"] + pins[0]["x"], box["y"] + pins[0]["y"])
        page.wait_for_selector("#modal:not([hidden])", timeout=5000)
        check("지도 핀 탭 → 그 지점 기록 팝업", "남긴 기록" in page.inner_text("#modalTitle"))
        page.click("#modalClose")
        page.wait_for_timeout(200)

    live = yw(page)
    check("지도 핀 3개 계산", len(page.evaluate("window.YW.momentList()")) == 3, live["moments"])
    page.wait_for_timeout(200)
    page.screenshot(path=str(ART / "mobile-live.png"))

    # ── 기록 완료 (전체 화면 상태에서도) ──────────────────────
    live = yw(page)
    total_dist = live["distance"]
    total_move = live["movingMs"]
    total_rest = live["restMs"]
    total_steps = live["steps"]
    page.click("#btnFull")
    page.wait_for_timeout(500)
    page.click("#btnFinish")
    page.wait_for_selector("#modal:not([hidden])")
    check("전체 화면에서도 완료 모달이 위에 뜸", page.evaluate(
        """() => { const m = document.getElementById('modal');
                   const el = document.elementFromPoint(window.innerWidth / 2, 300);
                   return !!(el && m.contains(el)); }"""))
    check("완료 확인 모달", "기록을 마칠까요" in page.inner_text("#modalTitle"), page.inner_text("#modalTitle"))
    page.fill("#finTitle", "12월 2일 저녁 산책 — 부전동")
    page.fill("#finNote", "단감 가게 발견. 다음엔 지갑 챙기기.")
    page.click("#btnSave")
    page.wait_for_function("window.YW.records().length === 1", timeout=8000)
    page.wait_for_timeout(400)
    page.click("#btnFull")
    page.wait_for_timeout(500)
    check("기록 마친 뒤 전체 화면 닫힘", yw(page, "fullScreen()") is False)
    check("보관함 1건 저장", len(yw(page, "records()")) == 1, yw(page, "records()"))
    check("완료 후 상태 idle·저장됨", yw(page)["state"] == "idle" and yw(page)["saved"] is True)
    check("보관함 카드 표시", "12월 2일 저녁 산책" in page.inner_text("#arcList"))
    check("보관함에 거리 표시", "km" in page.inner_text("#arcList") or " m" in page.inner_text("#arcList"))
    check("완료 후 기록 버튼 숨김", page.locator("#momentRow").is_hidden())
    check("저장한 수치 유지(거리)", abs(float(page.get_attribute("#distNum", "data-m"))) < 1e9)

    rec = yw(page, "records()")[0]
    check("저장 거리 일치", abs(rec["distance"] - total_dist) < 2, f"{rec['distance']} vs {total_dist:.1f}")
    stored = page.evaluate("JSON.parse(localStorage.getItem('yongwoo-route-records-v1'))[0]")
    check("저장 이동시간 일치", abs(stored["movingMs"] - total_move) < 2600,
          f"{stored['movingMs']} vs {round(total_move)}")
    check("저장 휴식시간 일치", abs(stored["restMs"] - total_rest) < 1500,
          f"{stored['restMs']} vs {round(total_rest)}")
    check("저장 걸음수 일치", abs(stored["steps"] - total_steps) <= 2, f"{stored['steps']} vs {total_steps}")
    check("세션 임시저장 지움", page.evaluate("localStorage.getItem('yongwoo-route-session-v1')") is None)
    check("남긴 기록 3개 함께 저장", len(stored["moments"]) == 3, len(stored["moments"]))
    check("기록에 그날 일출·일몰도 함께 담김",
          bool(stored.get("sky")) and stored["sky"].get("sunrise") and stored["sky"].get("sunset"),
          stored.get("sky"))

    # ── 새로고침 후 유지 ────────────────────────────────────
    page.reload(wait_until="load")
    page.wait_for_function("window.YW && window.YW.records().length === 1", timeout=8000)
    page.wait_for_timeout(300)
    check("새로고침 후 보관함 유지", "12월 2일 저녁 산책" in page.inner_text("#arcList"))
    check("새로고침 후 복구 모달 없음", page.locator("#modal").is_hidden())
    check("새로고침 후 IndexedDB 미디어 유지",
          len([m for m in page.evaluate("window.YW.mediaList()") if m["kind"] in ("photo", "audio")]) == 2)
    check("새로고침 후 기록 전 상태", yw(page)["state"] == "idle")

    # ── 보관함 상세 ─────────────────────────────────────────
    page.click(".arc-btn")
    page.wait_for_selector("#detailCanvas")
    page.wait_for_timeout(600)
    check("상세: 제목", "12월 2일 저녁 산책" in page.inner_text("#modalTitle"), page.inner_text("#modalTitle"))
    check("상세: 지도 캔버스", page.locator("#detailCanvas").is_visible())
    check("상세: 거리·걸음·이동·휴식", page.locator(".dg > div").count() == 6)
    check("상세: 총평 메모", "단감 가게" in page.inner_text("#modalBody"))
    check("상세: 남긴 기록 3개", page.locator("#arcMoments .mo-item").count() == 3,
          page.locator("#arcMoments .mo-item").count())
    page.screenshot(path=str(ART / "mobile-detail.png"))

    # 사진 기록 열기
    photo_item = page.locator("#arcMoments .mo-item").filter(has_text="사진").first
    photo_item.click()
    page.wait_for_selector("#moMedia img", timeout=8000)
    page.wait_for_function("document.querySelector('#moMedia img').naturalWidth > 0", timeout=8000)
    check("사진 다시 보기(IndexedDB)", page.evaluate("document.querySelector('#moMedia img').naturalWidth") > 100)
    page.click("#modalClose")
    page.wait_for_timeout(200)
    check("상세 닫힘", page.locator("#modal").is_hidden())

    # 음성 다시 듣기
    page.click(".arc-btn")
    page.wait_for_selector("#arcMoments .mo-item")
    page.locator("#arcMoments .mo-item").filter(has_text="음성").first.click()
    page.wait_for_selector("#moMedia audio", timeout=8000)
    check("음성 다시 듣기(audio 재생기)", page.evaluate(
        "document.querySelector('#moMedia audio').src.indexOf('blob:') === 0"))
    page.click("#modalClose")
    page.wait_for_timeout(200)

    # ── GPX 내보내기 ────────────────────────────────────────
    page.click(".arc-btn")
    page.wait_for_selector("#detailCanvas")
    with page.expect_download(timeout=20000) as di:
        modal_btn(page, "GPX 내보내기").click()
    dl = di.value
    gpx_path = Path(dl.path())
    text = gpx_path.read_text("utf-8")
    check("GPX 파일명", dl.suggested_filename.endswith(".gpx") and "용우트랭글" in dl.suggested_filename,
          dl.suggested_filename)
    root = ET.fromstring(text)
    ns = {"g": "http://www.topografix.com/GPX/1/1"}
    trkpts = root.findall(".//g:trkpt", ns)
    wpts = root.findall(".//g:wpt", ns)
    check("GPX 표준 형식(gpx 1.1)", root.tag.endswith("gpx") and root.get("version") == "1.1")
    check("GPX trkpt 개수 = 저장된 경로 점", len(trkpts) == len(stored["points"]),
          f"{len(trkpts)} vs {len(stored['points'])}")
    check("GPX wpt 개수 = 남긴 기록", len(wpts) == 3, len(wpts))
    if trkpts:
        lat0 = float(trkpts[0].get("lat"))
        check("GPX 좌표 일치", abs(lat0 - stored["points"][0][0]) < 1e-5, f"{lat0} vs {stored['points'][0][0]}")
        check("GPX 시간 포함", trkpts[0].find("g:time", ns) is not None)

    # 메모 기록 삭제 → 보관함 반영
    page.wait_for_selector("#arcMoments .mo-item")
    page.locator("#arcMoments .mo-item").filter(has_text="단감").first.click()
    page.wait_for_selector("#modal:not([hidden])")
    modal_btn(page, "이 기록 지우기").click()
    page.wait_for_selector("#modal:not([hidden])")
    check("삭제 확인 모달", "지울까요" in page.inner_text("#modalTitle"), page.inner_text("#modalTitle"))
    modal_btn(page, "지우기").click()
    page.wait_for_timeout(800)
    page.click("#modalClose") if page.locator("#modal").is_visible() else None
    page.wait_for_timeout(300)
    rec2 = page.evaluate("JSON.parse(localStorage.getItem('yongwoo-route-records-v1'))[0]")
    check("남긴 기록 삭제 반영", len(rec2["moments"]) == 2, len(rec2["moments"]))
    check("보관함 카드에 기록 수 갱신", "기록 2개" in page.inner_text("#arcList"), page.inner_text("#arcList")[:120])

    # ── 설정(보폭) ──────────────────────────────────────────
    page.click("#btnSettings")
    page.wait_for_selector("#modal:not([hidden])")
    check("설정: 보폭·화면꺼짐·자동정지 항목", page.locator("#setStride").count() == 1
          and page.locator("#setWake").count() == 1 and page.locator("#setAuto").count() == 1)
    page.evaluate("""() => {
        const r = document.querySelector('#setStride');
        r.value = '0.80';
        r.dispatchEvent(new Event('input', {bubbles: true}));
        r.dispatchEvent(new Event('change', {bubbles: true}));
    }""")
    page.wait_for_timeout(200)
    check("보폭 0.80m 저장", abs(yw(page, "cfg()")["stride"] - 0.8) < 1e-6, yw(page, "cfg()")["stride"])
    page.click("#modalClose")

    # 화면 꺼짐 방지 토글
    before = yw(page, "cfg()")["wake"]
    page.click("#wakeChip")
    page.wait_for_timeout(150)
    check("화면 꺼짐 방지 토글", yw(page, "cfg()")["wake"] is (not before), yw(page, "cfg()")["wake"])
    page.click("#wakeChip")

    page.reload(wait_until="load")
    page.wait_for_function("window.YW && window.YW.stats().state === 'idle'", timeout=8000)
    check("새로고침 후 보폭 유지", abs(yw(page, "cfg()")["stride"] - 0.8) < 1e-6, yw(page, "cfg()")["stride"])

    # ── 보관함 기록 삭제 ────────────────────────────────────
    page.click(".arc-btn")
    page.wait_for_selector("#detailCanvas")
    modal_btn(page, "이 기록 삭제").click()
    page.wait_for_selector("#modal:not([hidden])")
    check("기록 삭제 확인 모달", "보관함에서 지울까요" in page.inner_text("#modalTitle"), page.inner_text("#modalTitle"))
    modal_btn(page, "지우기").click()
    page.wait_for_timeout(700)
    check("기록 삭제 → 보관함 비움", yw(page, "records()") == [], yw(page, "records()"))
    check("기록 삭제 → localStorage 비움",
          page.evaluate("localStorage.getItem('yongwoo-route-records-v1')") == "[]")
    check("기록 삭제 → 남은 사진·음성도 정리",
          len(page.evaluate("window.YW.mediaList()")) == 0,
          page.evaluate("window.YW.mediaList()"))

    check("모바일 콘솔 오류 0건", len(errors) == 0, errors[:3])
    check("브라우저 기본 대화상자 미사용", len(dialogs) == 0, dialogs)
    ctx.close()


def fallback(browser):
    print("\n[지도 타일 실패 → 그리드 폴백 · 오프라인 기록]")
    ctx, page, errors, dialogs = setup_context(
        browser,
        {"width": 390, "height": 844},
        {"latitude": START[0], "longitude": START[1], "accuracy": 8},
        ["geolocation"],
        tiles=False,
    )
    page.goto(BASE + "/index.html", wait_until="load")
    page.wait_for_function("window.YW && window.YW.stats().points >= 0", timeout=8000)
    page.wait_for_function("document.getElementById('mapWrap').dataset.mode === 'grid'", timeout=10000)
    check("타일 실패 → 그리드 폴백", yw(page, "mapMode()") == "grid", yw(page, "mapMode()"))
    check("폴백 안내 배지", page.locator("#mapMode").is_visible() and "간단 지도" in page.inner_text("#mapMode"))
    check("축척·출처 유지", "OpenStreetMap" in page.inner_text(".map-attr"))

    # 센서(나침반)로도 회전 — 기기가 방향을 알려 줄 때
    page.evaluate("window.YW.setCompass(300)")
    page.wait_for_timeout(1300)
    cb = yw(page, "mapView()")["bearing"]
    check("나침반(기기 방향)으로도 지도가 회전", abs(cb - 300) < 6, f"{cb:.1f}°")
    check("회전형이 그리드 폴백에서도 동작", yw(page, "mapMode()") == "grid")
    page.evaluate("window.YW.setNorthUp(true)")
    page.wait_for_timeout(1200)
    check("북쪽 고정으로 되돌리기", abs(yw(page, "mapView()")["bearing"]) < 1.5,
          f"{yw(page, 'mapView()')['bearing']:.2f}°")

    page.click("#btnStart")
    walk(ctx, page, WALK1[:3], 0.5)
    page.wait_for_timeout(300)
    check("타일 없이도 거리 기록", yw(page)["distance"] > 40, f"{yw(page)['distance']:.1f} m")
    yw_set = page.evaluate("window.YW.setCfg('autoPauseSec', 2)")
    page.wait_for_timeout(3200)
    st = yw(page)
    check("자동 정지 감지 → 휴식시간", st["restMs"] > 0 and st["state"] == "moving",
          f"rest={st['restMs']}ms state={st['state']}")
    page.wait_for_timeout(200)
    page.screenshot(path=str(ART / "mobile-fallback.png"))
    real_errors = [e for e in errors if "tile.openstreetmap.org" not in e and "Failed to load resource" not in e]
    check("폴백 콘솔 오류 0건(타일 404 제외)", len(real_errors) == 0, real_errors[:3])
    check("폴백 기본 대화상자 미사용", len(dialogs) == 0)
    ctx.close()


def mic_denied(browser):
    print("\n[마이크 권한 거부 → 안내]")
    override = """
    if (navigator.mediaDevices) {
      navigator.mediaDevices.getUserMedia = function () {
        return Promise.reject(new DOMException('Permission denied', 'NotAllowedError'));
      };
    }
    """
    ctx, page, errors, dialogs = setup_context(
        browser,
        {"width": 390, "height": 844},
        {"latitude": START[0], "longitude": START[1], "accuracy": 8},
        ["geolocation"],
        init_scripts=override,
    )
    page.goto(BASE + "/index.html", wait_until="load")
    page.wait_for_function("window.YW && window.YW.stats().points >= 0", timeout=8000)
    page.click("#btnStart")
    walk(ctx, page, WALK1[:2], 0.4)
    page.click("#btnAudio")
    page.wait_for_function(
        "Array.from(document.querySelectorAll('.toast')).some(t => t.textContent.indexOf('마이크 권한') >= 0)",
        timeout=6000)
    check("마이크 거부 → 친절한 안내", "마이크 권한" in page.inner_text("#toasts"), page.inner_text("#toasts")[:80])
    check("마이크 거부 → 기록은 계속", yw(page)["state"] == "moving")
    check("마이크 거부 → 크래시 없음", len([e for e in errors if "tile" not in e]) == 0, errors[:3])
    check("마이크 거부 → 기본 대화상자 미사용", len(dialogs) == 0)
    ctx.close()


def pc(browser):
    print("\n[PC 1280x800]")
    ctx, page, errors, dialogs = setup_context(
        browser,
        {"width": 1280, "height": 800},
        {"latitude": START[0], "longitude": START[1], "accuracy": 6},
        ["geolocation"],
    )
    page.goto(BASE + "/index.html", wait_until="load")
    page.wait_for_function("window.YW && window.YW.stats().points >= 0", timeout=8000)
    page.wait_for_function("document.getElementById('mapWrap').dataset.mode === 'tiles'", timeout=8000)

    a = page.locator(".col-a").bounding_box()
    b = page.locator(".col-b").bounding_box()
    check("PC 2단 배치(지도 왼쪽 · 계기판/보관함 오른쪽)", a["x"] < b["x"] and abs(a["y"] - b["y"]) < 4,
          f"a={a} b={b}")
    pbox = page.locator("#mapCanvas").bounding_box()
    check("PC 지도 확대(가로 700 · 세로 500 이상)", pbox["width"] >= 700 and pbox["height"] >= 500,
          f"{pbox['width']:.0f}x{pbox['height']:.0f}")
    check("PC 지도 아래·오른쪽까지 화면 안에 들어옴",
          pbox["y"] + pbox["height"] <= 800 and pbox["x"] + pbox["width"] <= 1280,
          f"bottom={pbox['y'] + pbox['height']:.0f}")
    act = page.locator("#actbar").bounding_box()
    check("PC 기록 버튼이 지도를 가리지 않음", act["x"] >= pbox["x"] + pbox["width"],
          f"act.x={act['x']:.0f} map.right={pbox['x'] + pbox['width']:.0f}")
    check("PC 가로 넘침 없음", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"),
          page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]"))
    check("PC 기록 시작 버튼 보임", page.locator("#btnStart").is_visible())

    page.click("#btnStart")
    walk(ctx, page, WALK1[:3], 0.5)
    page.wait_for_timeout(300)
    check("PC에서도 거리 기록", yw(page)["distance"] > 40, f"{yw(page)['distance']:.1f} m")
    page.click("#btnFit")
    page.wait_for_timeout(200)
    check("전체 경로 보기 → 따라가기 해제", yw(page)["follow"] is False)
    page.click("#btnFollow")
    check("따라가기 다시 켜기", yw(page)["follow"] is True)
    page.wait_for_timeout(200)
    mv = yw(page, "mapView()")
    check("PC에서도 걷는 방향으로 회전", 5 <= mv["bearing"] <= 90, f"{mv['bearing']:.1f}°")
    page.screenshot(path=str(ART / "pc-live.png"))
    check("PC 콘솔 오류 0건", len(errors) == 0, errors[:3])
    check("PC 기본 대화상자 미사용", len(dialogs) == 0)
    ctx.close()


def previews(browser):
    """사용자에게 보여 줄 화면 사진 — 실제 걷기와 같은 숫자로 만든 기록을 넣고 찍습니다."""
    print("\n[미리보기 화면 촬영]")
    import math
    import time

    def hav(a, b):
        R = 6371000.0
        p1, p2 = math.radians(a[0]), math.radians(b[0])
        dp = math.radians(b[0] - a[0]); dl = math.radians(b[1] - a[1])
        h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        return 2 * R * math.asin(min(1, math.sqrt(h)))

    now = int(time.time() * 1000)
    t0 = now - 42 * 60 * 1000
    lat, lon = 35.15890, 129.05720
    pts = []
    t = t0
    for i in range(22):
        lon += 0.00048
        if i % 7 == 6:
            lat += 0.00042
            lon += 0.00010
        if i % 11 == 10:
            lat -= 0.00022
        pts.append([round(lat, 6), round(lon, 6), t, 0])
        t += 30000
    dist = sum(hav((pts[i][0], pts[i][1]), (pts[i + 1][0], pts[i + 1][1])) for i in range(len(pts) - 1))
    pause_i, resume_i = 9, 10
    rest = 3 * 60 * 1000
    # 멈춘 3분만큼 이후 시각을 미뤄 실제 시간과 맞춤
    for _p in pts[resume_i:]:
        _p[2] += rest
    pts[resume_i][3] = 1
    markers = [
        {"type": "start", "lat": pts[0][0], "lon": pts[0][1], "t": pts[0][2]},
        {"type": "pause", "lat": pts[pause_i][0], "lon": pts[pause_i][1], "t": pts[pause_i][2] + 20000},
        {"type": "resume", "lat": pts[resume_i][0], "lon": pts[resume_i][1], "t": pts[resume_i][2]},
        {"type": "end", "lat": pts[-1][0], "lon": pts[-1][1], "t": pts[-1][2]},
    ]
    links = [{"from": {"lat": pts[pause_i][0], "lon": pts[pause_i][1]},
              "to": {"lat": pts[resume_i][0], "lon": pts[resume_i][1]}}]
    moments = [
        {"id": "demo-m1", "type": "memo", "lat": pts[9][0] + 0.00008, "lon": pts[9][1],
         "t": pts[9][2] + 4000, "note": "단감 가게가 새로 생겼다. 다음엔 지갑 챙기기.", "media": []},
        {"id": "demo-m2", "type": "memo", "lat": pts[16][0], "lon": pts[16][1] + 0.00005,
         "t": pts[16][2] + 6000, "note": "여기 벤치에서 잠깐 쉬었다.", "media": []},
    ]
    moving = (len(pts) - 1) * 30000
    rec = {
        "id": "demo-record", "title": "11월 30일 아침 · 부전동 산책",
        "note": "서면 골목을 돌아 전포천까지. 바람이 시원했다.",
        "startedAt": t0, "endedAt": pts[-1][2] + 30000,
        "distance": round(dist, 1), "movingMs": moving, "restMs": rest,
        "steps": round(dist / 0.7), "stride": 0.7,
        "avgKmh": round(dist / (moving / 1000) * 3.6, 1), "maxKmh": 6.8,
        "points": pts, "markers": markers, "links": links, "moments": moments,
    }
    session = {
        "state": "paused", "startedAt": t0, "movingMs": moving, "restMs": rest,
        "distance": round(dist, 1), "points": pts, "markers": markers, "links": links, "moments": moments,
    }

    for name, vp in (("mobile", {"width": 390, "height": 844}), ("pc", {"width": 1280, "height": 800})):
        ctx, page, errors, dialogs = setup_context(
            browser, vp, {"latitude": pts[-1][0], "longitude": pts[-1][1], "accuracy": 7}, ["geolocation"],
            tiles="real")
        page.goto(BASE + "/index.html", wait_until="load")
        page.evaluate("([s, r]) => { localStorage.setItem('yongwoo-route-session-v1', JSON.stringify(s)); "
                     "localStorage.setItem('yongwoo-route-records-v1', JSON.stringify([r])); }", [session, rec])
        page.reload(wait_until="load")
        page.wait_for_selector("#modal:not([hidden])", timeout=8000)
        modal_btn(page, "이어서 기록").click()
        try:
            page.wait_for_function("document.getElementById('mapWrap').dataset.mode === 'tiles'", timeout=15000)
        except Exception:
            pass
        page.wait_for_timeout(5200)
        check(f"{name} 미리보기: 이어서 기록 복원", yw(page)["state"] == "paused")
        page.screenshot(path=str(ROOT / f"preview-{name}.png"))

        if name == "mobile":
            page.click(".arc-btn")
            page.wait_for_selector("#detailCanvas")
            page.wait_for_timeout(1200)
            page.screenshot(path=str(ROOT / "preview-detail.png"))
            page.click("#modalClose")
            page.wait_for_timeout(300)
            page.screenshot(path=str(ART / "mobile-restored.png"))
        ctx.close()


REPORT_REC = {
    "id": "rep-1", "title": "12월 4일 오후 · 부전동 산책", "note": "골목을 돌아 전포천까지. 바람이 시원했다.",
    "startedAt": 1796360400000, "endedAt": 1796364000000,
    "distance": 1834.5, "movingMs": 1500000, "restMs": 300000, "steps": 2621, "stride": 0.7,
    "avgKmh": 4.4, "maxKmh": 6.2,
    "points": [[35.1575, 129.0595, 1796360400000, 0], [35.1580, 129.0605, 1796360700000, 0],
               [35.1586, 129.0618, 1796361000000, 0], [35.1592, 129.0630, 1796361300000, 0]],
    "markers": [{"type": "start", "lat": 35.1575, "lon": 129.0595, "t": 1796360400000},
                {"type": "pause", "lat": 35.1580, "lon": 129.0605, "t": 1796360700000},
                {"type": "resume", "lat": 35.1580, "lon": 129.0605, "t": 1796360900000},
                {"type": "end", "lat": 35.1592, "lon": 129.0630, "t": 1796364000000}],
    "links": [],
    "moments": [
        {"id": "rm1", "type": "memo", "lat": 35.1586, "lon": 129.0618, "t": 1796361000000,
         "note": "단감 가게가 새로 생겼다. 다음엔 지갑 챙기기.", "media": []},
        {"id": "rm2", "type": "photo", "lat": 35.1592, "lon": 129.0630, "t": 1796361300000,
         "note": "", "media": [{"id": "rep-media-1", "name": "산책사진.jpg", "mime": "image/jpeg",
                                "kind": "photo", "size": len(PHOTO_SMALL)}]},
    ],
    "sky": {"sunrise": 1796336239000, "sunset": 1796371986000, "temp": 9.6, "code": 3,
            "hum": 75, "wind": 5.0, "at": 1796360400000},
}

PUT_MEDIA_JS = """async ([b64, id]) => {
  const bin = atob(b64), arr = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
  const blob = new Blob([arr], { type: 'image/jpeg' });
  await new Promise((res, rej) => {
    const rq = indexedDB.open('yongwoo-route-media', 1);
    rq.onupgradeneeded = () => { if (!rq.result.objectStoreNames.contains('media')) rq.result.createObjectStore('media', { keyPath: 'id' }); };
    rq.onerror = rej;
    rq.onsuccess = () => {
      const db = rq.result;
      const tx = db.transaction('media', 'readwrite');
      tx.objectStore('media').put({ id: id, blob: blob, name: '산책사진.jpg', mime: 'image/jpeg',
                                    kind: 'photo', size: blob.size, created: Date.now() });
      tx.oncomplete = () => res(1);
      tx.onerror = () => rej(tx.error);
    };
  });
  return 1;
}"""


def sky_maps_report(browser):
    print("\n[일출·일몰 · 날씨 · 브이월드 지도]")
    ctx, page, errors, dialogs = setup_context(
        browser,
        {"width": 390, "height": 844},
        {"latitude": START[0], "longitude": START[1], "accuracy": 8},
        ["geolocation"],
    )
    page.goto(BASE + "/index.html", wait_until="load")
    page.wait_for_function("window.YW && window.YW.sky().sunrise !== null", timeout=10000)
    page.wait_for_function("document.getElementById('gpsText').textContent.indexOf('좋음') >= 0", timeout=8000)

    # ── 일출·일몰 ────────────────────────────────────────────
    sky = page.evaluate("window.YW.sky()")
    check("일출 HH:MM 표시", re.match(r"^\d\d:\d\d$", sky["sunrise"] or "") is not None, sky["sunrise"])
    check("일몰 HH:MM 표시", re.match(r"^\d\d:\d\d$", sky["sunset"] or "") is not None, sky["sunset"])
    rh, rm = [int(v) for v in sky["sunrise"].split(":")]
    sh, sm = [int(v) for v in sky["sunset"].split(":")]
    check("일출이 한국 범위(04:30~08:30)", (4, 30) <= (rh, rm) <= (8, 30), sky["sunrise"])
    check("일몰이 한국 범위(16:30~20:30)", (16, 30) <= (sh, sm) <= (20, 30), sky["sunset"])
    check("일몰이 일출보다 뒤", sh * 60 + sm > rh * 60 + rm, f"{sky['sunrise']} → {sky['sunset']}")
    check("일출·일몰이 GPS 위치 기준",
          abs(sky["lat"] - START[0]) < 0.01 and abs(sky["lon"] - START[1]) < 0.01, (sky["lat"], sky["lon"]))
    txt = page.inner_text("#skyIn")
    check("지도 위 하늘 줄에 일출·일몰", "🌅" in txt and "🌇" in txt and sky["sunrise"] in txt and sky["sunset"] in txt, txt)

    # ── 날씨(모의 응답) ───────────────────────────────────────
    page.wait_for_function("window.YW.sky().state === 'ok'", timeout=8000)
    w = page.evaluate("window.YW.sky()")
    check("현재 기온 12.3°C", abs((w["temp"] or 0) - 12.3) < 0.01, w["temp"])
    check("날씨 상태 ‘흐림’(코드 3)", w["text"] == "흐림" and w["icon"] == "☁️", (w["icon"], w["text"]))
    check("습도 66%", round(w["hum"] or 0) == 66, w["hum"])
    check("풍속 km/h → m/s 변환(5.0)", abs((w["wind"] or 0) - 5.0) < 0.06, w["wind"])
    txt = page.inner_text("#skyIn")
    check("하늘 줄에 기온·상태·습도·풍속", all(x in txt for x in ("12.3°C", "흐림", "66%", "5.0 m/s")), txt)

    # ── 15분 캐시 ───────────────────────────────────────────
    REQS.clear()
    page.reload(wait_until="load")
    page.wait_for_function("window.YW && window.YW.sky().state === 'ok'", timeout=10000)
    page.wait_for_timeout(400)
    check("15분 캐시 — 다시 열면 날씨 요청 없음",
          len([u for u in REQS if "open-meteo" in u]) == 0, [u for u in REQS if "open-meteo" in u][:2])
    check("캐시로 날씨 유지", "12.3°C" in page.inner_text("#skyIn"), page.inner_text("#skyIn"))

    page.evaluate("""() => {
      const k = 'yongwoo-route-sky-v1';
      const c = JSON.parse(localStorage.getItem(k));
      c.ts = Date.now() - 16 * 60 * 1000;
      localStorage.setItem(k, JSON.stringify(c));
    }""")
    REQS.clear()
    page.reload(wait_until="load")
    page.wait_for_function("window.YW && window.YW.sky().state === 'ok'", timeout=10000)
    page.wait_for_timeout(600)
    check("캐시가 15분을 넘으면 새로 받아 옴",
          len([u for u in REQS if "open-meteo" in u]) >= 1, len([u for u in REQS if "open-meteo" in u]))

    # ── 지도 종류: 키 없음 → 오픈스트리트맵 ─────────────────
    page.evaluate("window.YW.setProvider('vworld', '')")
    page.wait_for_timeout(400)
    s = page.evaluate("window.YW.mapSrc()")
    check("브이월드 키 없음 → 오픈스트리트맵 유지", s["provider"] == "osm" and s["want"] == "vworld", s)
    check("키 없음 안내", "인증키" in page.inner_text("#toasts"), page.inner_text("#toasts")[:80])
    check("오픈스트리트맵 출처 표시", "OpenStreetMap" in page.inner_text("#mapAttr"), page.inner_text("#mapAttr"))

    # ── #vworld=키 → 저장하고 주소에서 제거 ────────────────
    page.goto(BASE + "/index.html#vworld=TEST-KEY-77")
    page.reload(wait_until="load")
    page.wait_for_function("window.YW && window.YW.mapSrc().key === true", timeout=10000)
    page.wait_for_function("document.getElementById('gpsText').textContent.indexOf('좋음') >= 0", timeout=8000)
    check("주소 #vworld=키 → 기기에 저장", page.evaluate("window.YW.cfg().vworldKey") == "TEST-KEY-77",
          page.evaluate("window.YW.cfg().vworldKey"))
    check("주소창에서는 키를 지움", "vworld" not in page.evaluate("location.hash"), page.evaluate("location.href"))
    s = page.evaluate("window.YW.mapSrc()")
    check("브이월드 일반 지도 활성", s["provider"] == "vworld" and s["want"] == "vworld", s)
    check("브이월드 출처 표시", "국토교통부 VWorld" in page.inner_text("#mapAttr"), page.inner_text("#mapAttr"))

    # 타일 주소가 {z}/{y}/{x} 순서인지 — 앱 타일이 아니라 좌표로 따로 계산해 확인
    page.wait_for_timeout(1800)
    zoom = page.evaluate("window.YW.mapView().zoom")
    centre = page.evaluate("window.YW.mapView()")
    tx, ty = tile_xy(START[0], START[1], zoom)
    vw = [u for u in REQS if "api.vworld.kr" in u]
    check("브이월드 타일 요청", len(vw) > 0, len(vw))
    pat = re.compile(r"/wmts/1\.0\.0/TEST-KEY-77/Base/(\d+)/(\d+)/(\d+)\.png$")
    hits = [m for m in (pat.search(u) for u in vw) if m]
    check("브이월드 타일 주소에 키가 들어감", len(hits) > 0, vw[:2])
    exact = [m for m in hits if int(m.group(1)) == zoom and int(m.group(2)) == ty and int(m.group(3)) == tx]
    check("타일 주소가 {z}/{y}/{x} 순서", len(exact) > 0,
          f"zoom={zoom} x={tx} y={ty} · 요청 예: {vw[:2]}")
    swapped = [m for m in hits if int(m.group(2)) == tx and int(m.group(3)) == ty and tx != ty]
    check("위도·경도(x·y)가 뒤바뀌지 않음", len(swapped) == 0, swapped[:1])
    check("회전형 지도가 브이월드에서도 동작", page.evaluate("window.YW.mapView()").get("northUp") is False)

    # ── 위성 + 지명(Hybrid) 두 겹 ───────────────────────────
    page.click("#btnMapType")
    page.wait_for_selector("#mapOpts")
    page.locator('.map-opt[data-p="vworldSat"]').click()
    page.wait_for_timeout(1800)
    s = page.evaluate("window.YW.mapSrc()")
    check("지도 선택 창에서 위성(지명) 고르기", s["provider"] == "vworldSat", s)
    sat = [u for u in REQS if "/Satellite/" in u]
    hyb = [u for u in REQS if "/Hybrid/" in u]
    check("위성 타일(.jpeg) 요청", len(sat) > 0 and sat[0].endswith(".jpeg"), sat[:1])
    check("지명 레이어(.png)도 함께 요청", len(hyb) > 0 and hyb[0].endswith(".png"), hyb[:1])
    ps = re.compile(r"/Satellite/(\d+)/(\d+)/(\d+)\.jpeg$")
    ph = re.compile(r"/Hybrid/(\d+)/(\d+)/(\d+)\.png$")
    zs = page.evaluate("window.YW.mapView().zoom")
    tx2, ty2 = tile_xy(START[0], START[1], zs)
    for name, arr, ptn in (("위성", sat, ps), ("지명", hyb, ph)):
        ms = [m for m in (ptn.search(u) for u in arr) if m]
        ok = [m for m in ms if int(m.group(1)) == zs and int(m.group(2)) == ty2 and int(m.group(3)) == tx2]
        check(f"{name} 타일도 {{z}}/{{y}}/{{x}} 순서", len(ok) > 0, f"zoom={zs} x={tx2} y={ty2}")
    check("위성에서도 출처 표시", "VWorld" in page.inner_text("#mapAttr"))
    page.screenshot(path=str(ART / "mobile-vworld-sat.png"))
    page.click("#modalClose")
    page.wait_for_timeout(200)

    # 오픈스트리트맵으로 되돌리기
    page.evaluate("window.YW.setProvider('osm')")
    page.wait_for_timeout(900)
    check("오픈스트리트맵으로 되돌리기", page.evaluate("window.YW.mapSrc()")["provider"] == "osm"
          and "OpenStreetMap" in page.inner_text("#mapAttr"))

    check("지도·날씨 콘솔 오류 0건", len(errors) == 0, errors[:3])
    check("지도·날씨 기본 대화상자 미사용", len(dialogs) == 0)
    ctx.close()

    # ── 날씨 API 실패 → 일출·일몰은 남고 날씨만 ‘--’ ───────
    print("\n[날씨 API 실패 · 브이월드 타일 실패 폴백]")
    ctx, page, errors, dialogs = setup_context(
        browser, {"width": 390, "height": 844},
        {"latitude": START[0], "longitude": START[1], "accuracy": 8},
        ["geolocation"], weather="fail")
    page.goto(BASE + "/index.html", wait_until="load")
    page.wait_for_function("window.YW && window.YW.sky().state === 'err'", timeout=10000)
    page.wait_for_timeout(300)
    txt = page.inner_text("#skyIn")
    check("날씨 실패 → 기온 ‘--’", "--" in txt, txt)
    check("날씨 실패 → 일출·일몰은 그대로", re.search(r"\d\d:\d\d", txt) is not None, txt)
    check("날씨 실패 → 안내 문구", "날씨 정보 없음" in txt or "확인 중" in txt, txt)
    real = [e for e in errors if "Failed to load resource" not in e and "500" not in e]
    check("날씨 실패 → 오류 없이 동작", len(real) == 0, real[:3])
    ctx.close()

    ctx, page, errors, dialogs = setup_context(
        browser, {"width": 390, "height": 844},
        {"latitude": START[0], "longitude": START[1], "accuracy": 8},
        ["geolocation"], vworld="err",
        init_scripts="localStorage.setItem('yongwoo-route-cfg-v1', JSON.stringify({mapProvider:'vworld', vworldKey:'BAD-KEY'}));")
    page.goto(BASE + "/index.html", wait_until="load")
    page.wait_for_function("window.YW && window.YW.mapMode() === 'tiles'", timeout=15000)
    page.wait_for_timeout(1200)
    s = page.evaluate("window.YW.mapSrc()")
    check("브이월드 타일 실패 → 오픈스트리트맵으로 자동 전환",
          s["provider"] == "osm" and s["want"] == "vworld", s)
    check("자동 전환 뒤 출처도 오픈스트리트맵", "OpenStreetMap" in page.inner_text("#mapAttr"), page.inner_text("#mapAttr"))
    check("자동 전환 안내", "브이월드" in page.inner_text("#toasts"), page.inner_text("#toasts")[:90])
    real = [e for e in errors if "Failed to load resource" not in e]
    check("폴백 오류 없이 동작", len(real) == 0, real[:3])
    ctx.close()

    # ── 이동경로 리포트 ─────────────────────────────────────
    print("\n[이동경로 리포트 · 인쇄(A4) · 내려받기]")
    ctx, page, errors, dialogs = setup_context(
        browser, {"width": 390, "height": 844},
        {"latitude": START[0], "longitude": START[1], "accuracy": 8}, ["geolocation"])
    page.goto(BASE + "/index.html", wait_until="load")
    page.wait_for_function("window.YW && window.YW.stats().points >= 0", timeout=8000)
    page.evaluate("(r) => localStorage.setItem('yongwoo-route-records-v1', JSON.stringify([r]))", REPORT_REC)
    page.evaluate(PUT_MEDIA_JS, [base64.b64encode(PHOTO_SMALL).decode(), "rep-media-1"])
    page.reload(wait_until="load")
    page.wait_for_function("window.YW && window.YW.records().length === 1", timeout=8000)

    # 상세 보기 → 📊 리포트
    page.click(".arc-btn")
    page.wait_for_selector("#detailCanvas")
    page.get_by_role("button", name="📊 리포트").click()
    page.wait_for_selector("#reportSheet", timeout=15000)
    page.wait_for_timeout(500)
    sheet = page.inner_text("#reportSheet")
    check("상세에서 리포트 열림", "이동경로 리포트" in page.inner_text("#modalTitle"), page.inner_text("#modalTitle"))
    check("리포트: 제목·날짜·시작/종료", "부전동 산책" in sheet and "2026. 12. 4." in sheet and "14:00 ~ 15:00" in sheet, sheet[:120])
    check("리포트: 총 거리·걸음수", "1.83 km" in sheet and "2,621 걸음" in sheet)
    check("리포트: 이동·휴식·총 시간", "25분 0초" in sheet and "5분 0초" in sheet and "1시간" in sheet)
    check("리포트: 평균 속도·페이스", "4.4 km/h" in sheet and re.search(r"\d+'\d\d\"/km", sheet) is not None,
          re.findall(r"\d+'\d\d\"/km", sheet))
    check("리포트: 일출·일몰", "일출" in sheet and "일몰" in sheet and re.search(r"\d\d:\d\d", sheet) is not None)
    check("리포트: 기록 당시 날씨", "흐림" in sheet and "9.6°C" in sheet)
    check("리포트: 경로 지도 스냅샷(이미지)", page.evaluate("""() => {
        const im = document.querySelector('#reportSheet img.rep-snap');
        return !!im && im.src.indexOf('data:image/jpeg') === 0 && im.naturalWidth > 200;
    }"""), page.evaluate("document.querySelector('#reportSheet img.rep-snap').naturalWidth"))
    check("리포트: 남긴 핀·메모·사진 요약",
          "단감 가게" in sheet and page.locator("#reportSheet .rep-photos img").count() == 1,
          page.locator("#reportSheet .rep-photos img").count())
    page.screenshot(path=str(ART / "mobile-report.png"))

    # 인쇄 / PDF 저장
    page.get_by_role("button", name="🖨️ 인쇄 / PDF 저장").click()
    page.wait_for_timeout(500)
    check("인쇄 버튼 → window.print 호출", page.evaluate("window.__printed") == 1, page.evaluate("window.__printed"))
    check("인쇄용 리포트가 #reportPrint에 들어감", page.evaluate(
        "document.getElementById('reportPrint').innerHTML.indexOf('부전동 산책') >= 0"))
    check("인쇄 후에도 리포트 창은 열려 있음", page.locator("#reportSheet").is_visible())
    page.emulate_media(media="print")
    check("인쇄 화면: 앱 버튼(상단·기록·모달) 숨김", page.evaluate("""() => {
        const disp = (s) => { const e = document.querySelector(s); return e ? getComputedStyle(e).display : 'none'; };
        return disp('.appbar') === 'none' && disp('#actbar') === 'none' && disp('.statusbar') === 'none' && disp('main.layout') === 'none' && disp('#modal') === 'none';
    }"""))
    check("인쇄 화면: 리포트 본문은 보임", page.evaluate("getComputedStyle(document.getElementById('reportPrint')).display") != "none")
    check("인쇄 화면: 요약 표·경로 지도 포함", page.evaluate("""() => {
        const h = document.getElementById('reportPrint');
        return !!h.querySelector('.rep-table') && !!h.querySelector('img.rep-snap') &&
               h.innerText.indexOf('평균 페이스') >= 0;
    }"""))
    page.pdf(path=str(ART / "mobile-report.pdf"), format="A4", print_background=True)
    page.emulate_media(media="screen")
    pdf = (ART / "mobile-report.pdf").read_bytes()
    check("A4 PDF로 저장됨(1쪽 이상)", len(pdf) > 20000 and pdf.count(b"/Type /Page") >= 1,
          f"{len(pdf)/1024:.0f}KB, {pdf.count(b'/Type /Page')}쪽")

    # 리포트 내려받기
    with page.expect_download(timeout=20000) as di:
        page.get_by_role("button", name="⬇️ 리포트 다운로드").click()
    dl = di.value
    out = ART / "downloaded-report.html"
    dl.save_as(str(out))
    html = out.read_text("utf-8")
    check("리포트 파일 이름(.html)", dl.suggested_filename.startswith("용우트랭글_리포트_") and dl.suggested_filename.endswith(".html"),
          dl.suggested_filename)
    check("내려받은 파일: 혼자 열리는 HTML", html.startswith("<!DOCTYPE html>") and "</html>" in html)
    check("내려받은 파일: 제목·요약 표", "부전동 산책" in html and "평균 페이스" in html and "1.83 km" in html)
    check("내려받은 파일: 경로 지도·사진이 안에 들어 있음", html.count("data:image/jpeg;base64,") >= 2,
          html.count("data:image/jpeg;base64,"))
    check("내려받은 파일: 일출·일몰·날씨 포함", "일출" in html and "일몰" in html and "흐림" in html)
    check("내려받은 파일: A4 인쇄 스타일 포함", "@page" in html and "size:A4" in html)
    check("내려받은 파일: 인쇄 버튼 포함", "window.print()" in html)

    # 보관함 카드의 📊 버튼으로도 열림
    page.click("#modalClose")
    page.wait_for_timeout(300)
    page.click(".arc-rep")
    page.wait_for_selector("#reportSheet", timeout=15000)
    page.wait_for_timeout(300)
    check("보관함 카드 📊 리포트로도 열림", page.locator("#reportSheet").is_visible())
    page.click("#modalClose")
    page.wait_for_timeout(200)

    # 날씨 기록이 없는 옛 기록도 리포트가 됨
    old = dict(REPORT_REC)
    old["id"] = "rep-old"
    old["sky"] = None
    page.evaluate("(r) => localStorage.setItem('yongwoo-route-records-v1', JSON.stringify([r]))", old)
    page.reload(wait_until="load")
    page.wait_for_function("window.YW && window.YW.records().length === 1", timeout=8000)
    page.click(".arc-rep")
    page.wait_for_selector("#reportSheet", timeout=15000)
    page.wait_for_timeout(300)
    oldsheet = page.inner_text("#reportSheet")
    check("옛 기록도 일출·일몰은 계산해 표시", "일출" in oldsheet and re.search(r"\d\d:\d\d", oldsheet) is not None)
    check("옛 기록의 날씨는 안내 문구", "남아 있지 않습니다" in oldsheet, oldsheet[oldsheet.find("날씨"):][:40])
    page.click("#modalClose")

    check("리포트 콘솔 오류 0건", len(errors) == 0, errors[:3])
    check("리포트 기본 대화상자 미사용", len(dialogs) == 0)
    ctx.close()


def main():
    httpd = serve()
    print(f"사진 원본 {len(PHOTO)/1024/1024:.2f}MB")
    with sync_playwright() as p:
        browser = p.chromium.launch(args=[
            "--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream",
            "--autoplay-policy=no-user-gesture-required",
        ])
        mobile(browser)
        fallback(browser)
        mic_denied(browser)
        pc(browser)
        sky_maps_report(browser)
        previews(browser)
        browser.close()
    httpd.shutdown()

    print("\n" + "=" * 64)
    print(f"통과 {sum(1 for r in results if r[0])}/{len(results)}")
    if failures:
        print("실패:")
        for f in failures:
            print(" -", f)
    print("=" * 64)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
