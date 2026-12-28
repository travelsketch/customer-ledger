#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YW 3D일정표 (yongwoo-schedule-3d) 검증 — 로컬·실서버 공통

    python3 test/yongwoo-schedule-3d-test.py            # 로컬 저장소(127.0.0.1)
    YW_BASE=https://travelsketch.github.io/customer-ledger python3 test/yongwoo-schedule-3d-test.py --live

- 월간 2026-12: 음력(12-09 '11.1', 12-30 '22') · 24절기(12-07 대설, 12-22 동지) · 공휴일(12-25 크리스마스)
- 오늘(28)·선택일(30) 표시, 3D 달력 칸 35개, 390px 가로 넘침 없음
- 일정 추가 → 점 · 하단 일정 바 → 수정 → 하루 목록 → 삭제
- 주간 보기 전환 · 주 이동 · 주간 일정 클릭 편집
- 설정: 캘린더 상호 연동(구글·삼성·네이버) 안내, 음력/절기/공휴일 토글
- .ics 내보내기(유효한 iCalendar · 75바이트 줄 접기 · CRLF) / 가져오기(중복 건너뜀 · 새 일정 추가)
- 콘솔·페이지 오류 0건
※ 시험용 일정은 이 파일이 그때그때 만드는 가짜 자료입니다.
"""
import os
import sys
import json
import threading
import functools
import argparse

DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(DEPS):
    os.environ["LD_LIBRARY_PATH"] = DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ROOT = os.path.dirname(HERE)
PORT = 8893
OUT = os.environ.get("YW_OUT", "/workspace/artifacts/yw-schedule-3d")
os.makedirs(OUT, exist_ok=True)

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append((name, detail))
    line = ("  통과 " if ok else "  실패 ") + name
    if not ok and detail:
        line += "  → " + str(detail)[:400]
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


def events_in_page(pg):
    raw = pg.evaluate("() => localStorage.getItem('yongwooSchedule.events.v1') || '[]'")
    try:
        return json.loads(raw)
    except Exception:
        return []


def live_events(pg):
    return [e for e in events_in_page(pg) if not e.get("deletedAt")]


def cell(pg, ds):
    return pg.locator('.grid .cell[data-ds="%s"]' % ds)


def run(base, live, tag):
    print("■ YW 3D일정표 검증 — %s (%s)" % (tag, base), flush=True)
    ics_out = os.path.join(OUT, "yw3d-export-%s.ics" % tag)
    ics_in = os.path.join(OUT, "yw3d-naver-import-%s.ics" % tag)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        # ── 휴대폰 390×844 ──────────────────────────────
        ctx, pg, errs = new_page(browser, 390, 844)
        pg.goto(base + "/yongwoo-schedule-3d/?view=month&date=2026-12-30")
        pg.wait_for_timeout(1200)

        check("앱 제목", pg.title() == "YW 3D일정표", pg.title())
        check("머리글: 큰 날짜 30", pg.locator("#bigDay").inner_text().strip() == "30", pg.locator("#bigDay").inner_text())
        check("머리글: 수요일", pg.locator("#hDow").inner_text() == "수요일", pg.locator("#hDow").inner_text())
        check("머리글: 2026년 12월", pg.locator("#hYm").inner_text() == "2026년 12월", pg.locator("#hYm").inner_text())
        check("머리글: 음력 11월 22일", "음력 11월 22일" in pg.locator("#hLunar").inner_text(), pg.locator("#hLunar").inner_text())
        check("달력 칸 35개(11-29~01-02)", pg.locator(".grid .cell").count() == 35, pg.locator(".grid .cell").count())
        check("12-09 음력 '11.1'", cell(pg, "2026-12-09").locator(".lun").inner_text() == "11.1", cell(pg, "2026-12-09").inner_text())
        check("12-22 음력 14 + 절기 동지",
              cell(pg, "2026-12-22").locator(".lun").inner_text() == "14" and cell(pg, "2026-12-22").locator(".tag").inner_text() == "동지",
              cell(pg, "2026-12-22").inner_text())
        check("12-07 절기 대설", cell(pg, "2026-12-07").locator(".tag").inner_text() == "대설", cell(pg, "2026-12-07").inner_text())
        check("12-25 공휴일 크리스마스", cell(pg, "2026-12-25").locator(".tag").inner_text() == "크리스마스", cell(pg, "2026-12-25").inner_text())
        check("12-28 오늘 표시", "today" in cell(pg, "2026-12-28").get_attribute("class"), cell(pg, "2026-12-28").get_attribute("class"))
        check("12-30 선택 표시", "sel" in cell(pg, "2026-12-30").get_attribute("class"), cell(pg, "2026-12-30").get_attribute("class"))
        check("1월 1일 신정(다음 달 칸)", cell(pg, "2027-01-01").locator(".tag").inner_text() == "신정")
        sw = pg.evaluate("() => document.documentElement.scrollWidth")
        check("390px 가로 넘침 없음", sw <= 390, sw)
        check("뉴모피즘 3D 그림자 적용",
              "inset" in pg.evaluate("() => getComputedStyle(document.querySelector('.cal-frame')).boxShadow"))
        check("월간 탭 활성", "on" in pg.locator('.seg-btn[data-view="month"]').get_attribute("class"))
        pg.screenshot(path=os.path.join(OUT, "m-01-month-%s.png" % tag))

        # ── 일정 추가 ───────────────────────────────────
        pg.click("#btnAdd")
        pg.wait_for_timeout(300)
        check("편집 창 열림 · 날짜 2026-12-30", pg.locator("#edDate").input_value() == "2026-12-30", pg.locator("#edDate").input_value())
        pg.fill("#edStart", "08:00")
        pg.fill("#edEndTime", "08:30")
        pg.fill("#edTitle", "보라안과방문")
        pg.screenshot(path=os.path.join(OUT, "m-02-editor-%s.png" % tag))
        pg.click("#edSave")
        pg.wait_for_timeout(400)
        check("추가: 12-30 점 1개", cell(pg, "2026-12-30").locator(".dots i").count() == 1)
        check("추가: 하단 바 08:00 보라안과방문",
              pg.locator("#aTime").inner_text() == "08:00" and pg.locator("#aTitle").inner_text() == "보라안과방문",
              pg.locator("#agenda").inner_text())
        evs = live_events(pg)
        check("추가: 저장소에 1건 · 구글 반영 표시(gcalDirty)", len(evs) == 1 and evs[0].get("gcalDirty", 0) > 0, evs)
        check("추가: 같은 저장 키(yongwooSchedule.events.v1)", evs and evs[0]["title"] == "보라안과방문")

        # 두 번째 일정 (14:00)
        pg.click("#btnAdd")
        pg.wait_for_timeout(250)
        pg.fill("#edStart", "14:00")
        pg.fill("#edEndTime", "15:00")
        pg.fill("#edTitle", "은행 방문")
        pg.click("#edSave")
        pg.wait_for_timeout(400)
        check("두 번째 일정: 12-30 점 2개", cell(pg, "2026-12-30").locator(".dots i").count() == 2)
        check("하단 바 '외 1건' 표시", pg.locator("#aMore").inner_text() == "외 1건", pg.locator("#aMore").inner_text())

        # ── 하루 목록 → 수정 ────────────────────────────
        pg.click("#agenda")
        pg.wait_for_timeout(300)
        check("하루 목록: 2건", pg.locator("#dayBody .day-item").count() == 2, pg.locator("#dayBody .day-item").count())
        pg.screenshot(path=os.path.join(OUT, "m-03-daylist-%s.png" % tag))
        pg.locator("#dayBody .day-item").first.click()
        pg.wait_for_timeout(300)
        check("목록에서 누르면 편집 창 · 제목 보임", pg.locator("#edTitle").input_value() == "보라안과방문", pg.locator("#edTitle").input_value())
        pg.fill("#edTitle", "보라안과 방문(수정)")
        pg.click("#edSave")
        pg.wait_for_timeout(400)
        check("수정 반영", pg.locator("#aTitle").inner_text() == "보라안과 방문(수정)", pg.locator("#aTitle").inner_text())

        # ── 삭제 ────────────────────────────────────────
        pg.click("#agenda")
        pg.wait_for_timeout(250)
        pg.locator("#dayBody .day-item").first.click()
        pg.wait_for_timeout(250)
        pg.click("#edDelete")
        pg.wait_for_timeout(250)
        check("삭제 확인창", pg.locator("#confirmBack").is_visible())
        pg.click("#confirmYes")
        pg.wait_for_timeout(500)
        le = live_events(pg)
        check("삭제: 남은 일정 1건(은행 방문)", len(le) == 1 and le[0]["title"] == "은행 방문", [e["title"] for e in le])
        check("삭제 뒤 하단 바 14:00 은행 방문",
              pg.locator("#aTime").inner_text() == "14:00" and pg.locator("#aTitle").inner_text() == "은행 방문",
              pg.locator("#agenda").inner_text())
        check("삭제: 12-30 점 1개", cell(pg, "2026-12-30").locator(".dots i").count() == 1)

        # ── 주간 보기 ───────────────────────────────────
        pg.click('.seg-btn[data-view="week"]')
        pg.wait_for_timeout(400)
        check("주간 보기: 칩 7개", pg.locator("#weekStrip .wchip").count() == 7, pg.locator("#weekStrip .wchip").count())
        check("주간 보기: 12-27~01-02",
              pg.locator("#weekStrip .wchip").first.get_attribute("data-ds") == "2026-12-27" and
              pg.locator("#weekStrip .wchip").last.get_attribute("data-ds") == "2027-01-02")
        check("주간 보기: 7일 행", pg.locator("#weekList .wday").count() == 7)
        check("주간 보기: 선택한 날 칩 30", "sel" in pg.locator('#weekStrip .wchip[data-ds="2026-12-30"]').get_attribute("class"))
        check("주간 보기: 12-30 일정 보임", "은행 방문" in pg.locator("#weekList").inner_text(), pg.locator("#weekList").inner_text()[:200])
        pg.screenshot(path=os.path.join(OUT, "m-04-week-%s.png" % tag))
        pg.click("#btnPrev")
        pg.wait_for_timeout(300)
        check("주간 이전 주: 첫 칩 12-20", pg.locator("#weekStrip .wchip").first.get_attribute("data-ds") == "2026-12-20")
        check("주간 이전 주: 12-22 동지 표시", "동지" in pg.locator('#weekList .wday:has(.wdate[data-ds="2026-12-22"])').inner_text(),
              pg.locator('#weekList .wday:has(.wdate[data-ds="2026-12-22"])').inner_text()[:120])
        pg.click("#btnNext")
        pg.wait_for_timeout(300)
        pg.locator('#weekList .wev').first.click()
        pg.wait_for_timeout(300)
        check("주간 일정 누르면 편집 창", pg.locator("#edTitle").input_value() == "은행 방문", pg.locator("#edTitle").input_value())
        pg.click("#edCancel")
        pg.wait_for_timeout(200)
        pg.click('.seg-btn[data-view="month"]')
        pg.wait_for_timeout(300)

        # ── 설정 시트 ───────────────────────────────────
        pg.click("#btnSettings")
        pg.wait_for_timeout(400)
        body = pg.locator("#settingsBody").inner_text()
        check("설정: 캘린더 상호 연동 섹션", "캘린더 상호 연동" in body)
        check("설정: 구글 · 삼성 캘린더 안내", "구글 · 삼성 캘린더" in body and "삼성 캘린더" in body and "bluewind312@gmail.com" in body)
        check("설정: 네이버 캘린더 .ics 안내", "네이버 캘린더" in body and ".ics" in body)
        check("설정: 망고(피클) 안내 문구", "망고(피클)에게 맡기시면 네이버 캘린더까지 함께 맞춰 드립니다" in body)
        check("설정: 구글 캘린더 연결 버튼", pg.locator('[data-act="gOn"]').count() == 1 and "구글 캘린더 연결" in pg.locator('[data-act="gOn"]').inner_text())
        check("설정: .ics 내보내기/가져오기 버튼", pg.locator('[data-act="icsExport"]').count() == 1 and pg.locator('[data-act="icsImport"]').count() == 1)
        check("설정: 연동 상태 '미연결'", pg.locator("#gDriveState").inner_text() == "미연결" and pg.locator("#gCalState").inner_text() == "미연결")
        check("설정: 표시 토글 3개", pg.locator("#settingsBody .sw").count() == 3, pg.locator("#settingsBody .sw").count())
        check("설정: JSON 백업/복원 버튼", pg.locator('[data-act="jsonExport"]').count() == 1 and pg.locator('[data-act="jsonRestore"]').count() == 1)
        pg.screenshot(path=os.path.join(OUT, "m-05-settings-top-%s.png" % tag))
        pg.evaluate("() => { const b=document.querySelector('#settingsBody'); }")
        pg.locator("#settingsBody").evaluate("el => el.scrollTo(0, el.scrollHeight)")
        pg.wait_for_timeout(200)
        pg.screenshot(path=os.path.join(OUT, "m-06-settings-bottom-%s.png" % tag))

        # 표시 토글: 공휴일 끄기 → 크리스마스 라벨 사라짐 → 다시 켜기
        pg.locator("#settingsBody").evaluate("el => el.scrollTo(0,0)")
        pg.click('[data-act="toggle"][data-key="showHolidays"]')
        pg.wait_for_timeout(300)
        pg.locator("#settingsBack .sheet-x").click()
        pg.wait_for_timeout(200)
        check("공휴일 끄면 라벨 없음", cell(pg, "2026-12-25").locator(".tag").count() == 0, cell(pg, "2026-12-25").inner_text())
        check("절기는 그대로(12-22 동지)", cell(pg, "2026-12-22").locator(".tag").inner_text() == "동지")
        pg.click("#btnSettings")
        pg.wait_for_timeout(300)
        pg.click('[data-act="toggle"][data-key="showHolidays"]')
        pg.wait_for_timeout(300)
        check("공휴일 다시 켜면 라벨 복귀", cell(pg, "2026-12-25").locator(".tag").inner_text() == "크리스마스")

        # ── .ics 내보내기 ──────────────────────────────
        with pg.expect_download() as dl:
            pg.click('[data-act="icsExport"]')
        d = dl.value
        check("ICS 내려받기 파일 이름(.ics)", d.suggested_filename.endswith(".ics"), d.suggested_filename)
        d.save_as(ics_out)
        raw = open(ics_out, "rb").read()
        text = raw.decode("utf-8")
        lines = text.split("\r\n")
        maxb = max(len(l.encode("utf-8")) for l in lines)
        check("ICS: BEGIN/END VCALENDAR", text.startswith("BEGIN:VCALENDAR\r\n") and text.rstrip("\r\n").endswith("END:VCALENDAR"), text[:40])
        check("ICS: VERSION:2.0 · PRODID · VTIMEZONE", "VERSION:2.0" in text and "PRODID:" in text and "TZID:Asia/Seoul" in text)
        check("ICS: VEVENT 1건(은행 방문)", text.count("BEGIN:VEVENT") == 1 and "SUMMARY:은행 방문" in text, text.count("BEGIN:VEVENT"))
        check("ICS: 시각 DTSTART/DTEND", "DTSTART;TZID=Asia/Seoul:20261230T140000" in text and "DTEND;TZID=Asia/Seoul:20261230T150000" in text)
        check("ICS: CRLF 줄바꿈만 사용", text.replace("\r\n", "").count("\n") == 0)
        check("ICS: 줄 길이 75바이트 이하", maxb <= 75, maxb)
        n_parsed = pg.evaluate("(t) => ICS.parse(t).length", text)
        check("ICS: 앱 파서로 다시 읽으면 1건", n_parsed == 1, n_parsed)

        # ── .ics 가져오기 ──────────────────────────────
        naver = "\r\n".join([
            "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//NAVER Corp.//NAVER Calendar//KO", "CALSCALE:GREGORIAN",
            "BEGIN:VEVENT", "UID:naver-dup-1", "SUMMARY:은행 방문",
            "DTSTART;TZID=Asia/Seoul:20261230T140000", "DTEND;TZID=Asia/Seoul:20261230T150000", "END:VEVENT",
            "BEGIN:VEVENT", "UID:naver-new-2", "SUMMARY:신년 계획 회의 — 아주 긴 제목 줄 접기 확인용",
            "  길게 이어지는 제목입니다", "LOCATION:부산 시청", "DESCRIPTION:자료 챙겨가기\\n오전 10시 시작",
            "DTSTART;TZID=Asia/Seoul:20270105T100000", "DTEND;TZID=Asia/Seoul:20270105T110000", "END:VEVENT",
            "BEGIN:VEVENT", "UID:naver-new-3", "SUMMARY:설 연휴 가족 여행",
            "DTSTART;VALUE=DATE:20270206", "DTEND;VALUE=DATE:20270209", "END:VEVENT",
            "END:VCALENDAR", ""
        ])
        open(ics_in, "w", encoding="utf-8", newline="").write(naver)
        pg.set_input_files("#icsPick", ics_in)
        pg.wait_for_timeout(700)
        le = live_events(pg)
        titles = [e["title"] for e in le]
        check("ICS 가져오기: 새 2건 추가(중복 1건 건너뜀)", len(le) == 3 and "신년 계획 회의 — 아주 긴 제목 줄 접기 확인용 길게 이어지는 제목입니다" in titles and "설 연휴 가족 여행" in titles, titles)
        nv = [e for e in le if e["title"].startswith("신년 계획")][0]
        check("ICS 가져오기: 시각 10:00~11:00 · 메모(📍 장소)", nv["start"] == "10:00" and nv["end"] == "11:00" and "📍 부산 시청" in nv["memo"] and "오전 10시 시작" in nv["memo"], nv)
        al = [e for e in le if e["title"] == "설 연휴 가족 여행"][0]
        check("ICS 가져오기: 종일 여러 날(2/6~2/8)", al["allDay"] is True and al["date"] == "2027-02-06" and al["endDate"] == "2027-02-08", al)
        check("ICS 가져오기: 같은 저장소(yongwooSchedule.events.v1)에 저장", len(le) == 3 and len(events_in_page(pg)) >= 3)
        check("ICS 가져오기: 가져온 일정 gcalDirty 표시", nv.get("gcalDirty", 0) > 0)
        pg.locator("#settingsBack .sheet-x").click()
        pg.wait_for_timeout(200)
        pg.click("#btnNext")   # 2027년 1월
        pg.wait_for_timeout(300)
        check("2027-01-05 가져온 일정 점 표시", "2027-01-05" in cell(pg, "2027-01-05").get_attribute("data-ds") and cell(pg, "2027-01-05").locator(".dots i").count() == 1)
        pg.screenshot(path=os.path.join(OUT, "m-07-month-2027-01-%s.png" % tag))

        # ── 1280px PC ───────────────────────────────────
        ctx2, pg2, errs2 = new_page(browser, 1280, 900)
        pg2.goto(base + "/yongwoo-schedule-3d/?view=month&date=2026-12-30")
        pg2.wait_for_timeout(900)
        check("PC 1280px: 가로 넘침 없음", pg2.evaluate("() => document.documentElement.scrollWidth") <= 1280)
        pg2.screenshot(path=os.path.join(OUT, "pc-01-month-%s.png" % tag))
        check("PC 콘솔·페이지 오류 0건", len(errs2) == 0, errs2[:3])
        ctx2.close()

        # ── 기본 샘플 모양 확인용(설계 이미지와 비교) ────
        ctx3, pg3, errs3 = new_page(browser, 390, 844)
        seed = []
        def ev(i, date, start, end, title, color="blue"):
            return {"id": "s%d" % i, "date": date, "endDate": "", "allDay": False, "start": start, "end": end,
                    "title": title, "memo": "", "color": color, "createdAt": 1766000000000 + i, "updatedAt": 1766000000000 + i,
                    "deletedAt": 0, "gcalId": "", "gcalEventKey": "", "gcalUpdated": "", "gcalDirty": 0, "gcalAliasIds": []}
        seed = [ev(1, "2026-11-29", "10:00", "11:00", "가족 모임"), ev(2, "2026-12-05", "09:00", "10:00", "병원 정기검진"),
                ev(3, "2026-12-05", "15:00", "16:00", "세미나 참석"), ev(4, "2026-12-11", "14:00", "15:00", "상담 약속"),
                ev(5, "2026-12-13", "11:00", "12:00", "점심 약속"), ev(6, "2026-12-26", "10:00", "11:00", "송년 모임"),
                ev(7, "2026-12-28", "09:30", "10:30", "은행 방문"), ev(8, "2026-12-30", "08:00", "08:30", "보라안과방문", "orange")]
        pg3.goto(base + "/yongwoo-schedule-3d/?view=month&date=2026-12-30")
        pg3.wait_for_timeout(600)
        pg3.evaluate("(s) => localStorage.setItem('yongwooSchedule.events.v1', JSON.stringify(s))", seed)
        pg3.reload()
        pg3.wait_for_timeout(1000)
        pg3.evaluate("() => { const m=document.querySelector('.main'); if(m) m.scrollTop=0; }")
        pg3.screenshot(path=os.path.join(OUT, "m-08-sample-month-%s.png" % tag))
        pg3.click('.seg-btn[data-view="week"]')
        pg3.wait_for_timeout(400)
        pg3.screenshot(path=os.path.join(OUT, "m-09-sample-week-%s.png" % tag))
        ctx3.close()

        check("390px 콘솔·페이지 오류 0건", len(errs) == 0, errs[:5])
        ctx.close()
        browser.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--base", default="")
    a = ap.parse_args()
    base = a.base or os.environ.get("YW_BASE", "")
    srv = None
    if a.live or base.startswith("http"):
        base = (base or "https://travelsketch.github.io/customer-ledger").rstrip("/")
        tag = "live"
    else:
        srv = serve(a.root)
        base = "http://127.0.0.1:%d" % PORT
        tag = "local"
    try:
        run(base, tag == "live", tag)
    finally:
        if srv:
            srv.shutdown()
    print("\n결과: 통과 %d · 실패 %d" % (len(PASS), len(FAIL)), flush=True)
    if FAIL:
        for n, d in FAIL:
            print("  ✗ " + n + (" — " + str(d)[:200] if d else ""))
        sys.exit(1)


if __name__ == "__main__":
    main()
