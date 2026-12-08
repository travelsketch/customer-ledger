#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YW 웹앱 12종 — 음성 입력 제거 · 한글 입력 힌트 확인 (2026-12-08)

    python3 test/korean-input-test.py [--root <저장소 경로>] [--shots <사진 저장 폴더>]

- 12개 앱 모두: 🎤 음성 입력 단추·막대·모듈(window.YWVoice) 0건,
  `shared/yw-voice-input.*` 요청 0건, 콘솔·페이지 오류 0건
- 글자·검색 칸과 여러 줄 칸에 lang="ko" · inputmode="text" (한글 기본 입력 유지)
- 숫자·전화·날짜 칸의 키패드 속성은 그대로
- 한글 입력 힌트 모듈(shared/yw-korean-input.js) 로드 · 서비스 워커 캐시에 포함
- 📎 첨부파일 검색이 그대로 열리는지(6개 앱)
- 모바일 390px · PC 1280px 스크린샷
"""
import os
import sys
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
PORT = 8899
BASE = f"http://127.0.0.1:{PORT}"

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append((name, detail))
    line = ("  통과 " if ok else "  실패 ") + name
    if not ok and detail:
        line += "  → " + str(detail)[:400]
    print(line, flush=True)


APPS = [
    ("/", "ledger", "YW고객관리대장", True),
    ("/yongwoo-schedule/", "schedule", "YW일정표2.0", True),
    ("/yongwoo-cashbook/", "cashbook", "YW입출금관리대장", True),
    ("/seolcheon-cashbook/", "seolcheon", "재부설천면향우회 입출금관리", True),
    ("/yongwoo-note/", "note", "YW노트", True),
    ("/yw-minutes/", "minutes", "YW회의록", True),
    ("/yongwoo-planner/", "planner", "YW웹앱기획", False),
    ("/yongwoo-consult/", "consult", "보험 상담 도우미", False),
    ("/yongwoo-disease/", "disease", "예외질환 검색기", False),
    ("/yongwoo-ga-checklist/", "ga", "GA 업무 체크리스트", False),
    ("/yongwoo-route/", "route", "YW트랭글", False),
    ("/yongwoo-transfer/", "transfer", "YW 전송함", False),
]

JS_STATE = r"""() => {
  const isText = (e) => e.tagName === 'TEXTAREA' ||
      ['text', 'search', ''].includes((e.getAttribute('type') || 'text').toLowerCase());
  const all = [...document.querySelectorAll('input,textarea')];
  const textFields = all.filter(isText).filter(e => e.getAttribute('data-lang') !== 'en'
      && !(e.closest && e.closest('[data-lang="en"]')));
  const notKo = textFields.filter(e => e.getAttribute('lang') !== 'ko')
      .map(e => e.id || e.name || e.getAttribute('placeholder') || e.tagName);
  const noIm = textFields.filter(e => !e.getAttribute('inputmode'))
      .map(e => e.id || e.name || e.getAttribute('placeholder') || e.tagName);
  const special = all.filter(e => !isText(e))
      .map(e => ({ id: e.id || e.name || '', type: (e.getAttribute('type') || ''), im: e.getAttribute('inputmode'), lang: e.getAttribute('lang') }));
  const mic = [...document.querySelectorAll('*')].filter(n =>
      n.children.length === 0 && (n.textContent || '').trim() === '🎤').length;
  return {
    rootLang: document.documentElement.lang,
    textFields: textFields.length,
    notKo: notKo.slice(0, 8), noIm: noIm.slice(0, 8),
    special: special,
    micText: mic,
    voiceNodes: document.querySelectorAll('.ywv-chip,.ywv-layer,.ywv-bar,.ywv-toast,#ywvLayer,#ywvBar,#ywvToast').length,
    voiceApi: !!(window.YWVoice),
    koreanApi: !!(window.YWKoreanInput && window.YWKoreanInput.version),
    koreanFields: window.YWKoreanInput ? window.YWKoreanInput.fields().length : -1,
    sw: navigator.serviceWorker ? true : false,
    body: (document.body.innerText || '').trim().length
  };
}"""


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
                              locale="ko-KR", device_scale_factor=2)
    reqs = []
    ctx.on("request", lambda r: reqs.append(r.url))
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    pg.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
    return ctx, pg, errs, reqs


def app_check(browser, path, key, label, attach, shots, w=390, h=844, tag="mobile"):
    ctx, pg, errs, reqs = new_page(browser, w, h)
    try:
        pg.goto(BASE + path, wait_until="load")
        pg.wait_for_timeout(1600)
        st = pg.evaluate(JS_STATE)

        check(f"{label}: 화면 열림", st["body"] > 0, st["body"])
        check(f"{label}: 🎤 음성 입력 단추 없음",
              st["micText"] == 0 and st["voiceNodes"] == 0 and st["voiceApi"] is False,
              {"mic": st["micText"], "nodes": st["voiceNodes"], "api": st["voiceApi"]})
        bad_req = [u for u in reqs if "yw-voice-input" in u]
        check(f"{label}: yw-voice-input 요청 0건", len(bad_req) == 0, bad_req[:3])
        check(f"{label}: 콘솔·페이지 오류 0건", len(errs) == 0, errs[:3])

        check(f"{label}: <html lang=\"ko\">", st["rootLang"] == "ko", st["rootLang"])
        check(f"{label}: 한글 입력 힌트 모듈 로드 · 글자 칸 lang=ko · inputmode 지정",
              st["koreanApi"] and not st["notKo"] and not st["noIm"],
              {"api": st["koreanApi"], "text": st["textFields"], "notKo": st["notKo"], "noIm": st["noIm"]})
        check(f"{label}: 한글 칸 수 = 힌트 붙은 칸 수",
              st["koreanFields"] == st["textFields"], {"hint": st["koreanFields"], "text": st["textFields"]})

        # 앱이 나중에 그리는 입력칸에도 붙는지(MutationObserver)
        dyn = pg.evaluate("""async () => {
            const box = document.createElement('div');
            box.id = '__dynBox';
            box.innerHTML = '<input id="__dynText"><input id="__dynNum" type="number"><input id="__dynEn" data-lang="en">';
            document.body.appendChild(box);
            await new Promise(r => setTimeout(r, 350));
            const g = (id) => { const e = document.getElementById(id);
                return [e.getAttribute('lang'), e.getAttribute('inputmode')]; };
            const out = { text: g('__dynText'), num: g('__dynNum'), en: g('__dynEn') };
            box.remove();
            return out;
        }""")
        check(f"{label}: 나중에 그린 글자 칸에도 한글 힌트",
              dyn["text"] == ["ko", "text"] and dyn["num"] == [None, None] and dyn["en"] == [None, None], dyn)

        # 숫자·전화·날짜 칸의 키패드 속성을 덮어쓰지 않았는지
        keep = [s for s in st["special"]
                if s["type"] in ("number", "tel", "date", "time", "email", "url")
                and s["im"] == "text" and s["lang"] == "ko" and s["id"]]
        check(f"{label}: 숫자·전화·날짜 칸 키패드 속성 유지", len(keep) == 0, keep[:4])

        if attach:
            ok = False
            try:
                ok = pg.evaluate(r"""() => {
                    const btns = [...document.querySelectorAll('button,a,[role="button"]')];
                    const b = btns.find(x => (x.textContent || '').includes('📎') && x.offsetParent !== null);
                    if (!b) return false;
                    b.click();
                    return true;
                }""")
                pg.wait_for_timeout(900)
                opened = pg.evaluate("() => { const m = document.getElementById('ywaBack'); return !!m && !m.hidden; }")
                check(f"{label}: 📎 첨부파일 검색 열림", ok and opened, {"click": ok, "opened": opened})
                if opened:
                    pg.evaluate("() => { const c = document.getElementById('ywaClose'); if (c) c.click(); }")
                    pg.wait_for_timeout(300)
            except Exception as e:  # noqa
                check(f"{label}: 📎 첨부파일 검색 열림", False, str(e)[:160])

        # 서비스 워커 캐시에 한글 입력 힌트 모듈 포함, 음성 모듈 없음
        pg.wait_for_timeout(500)
        cac = pg.evaluate("""async () => {
            if (!window.caches) return { names: [], keys: [] };
            const names = await caches.keys();
            let keys = [];
            for (const n of names) { const c = await caches.open(n); keys = keys.concat((await c.keys()).map(r => r.url)); }
            return { names: names, keys: keys };
        }""")
        knames = [k for k in cac["keys"] if "yw-korean-input" in k]
        vkeys = [k for k in cac["keys"] if "yw-voice-input" in k]
        check(f"{label}: 서비스 워커 캐시에 한글 모듈 · 음성 모듈 없음",
              len(knames) >= 1 and len(vkeys) == 0, {"korean": len(knames), "voice": vkeys[:2], "caches": cac["names"]})

        pg.evaluate("() => window.scrollTo(0, 0)")
        pg.wait_for_timeout(200)
        pg.screenshot(path=f"{shots}/{tag}-{key}.png", full_page=False)
    except Exception as e:  # noqa
        check(f"{label}: 점검 실행", False, str(e)[:200])
    finally:
        ctx.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--shots", default=os.path.join(os.getcwd(), "artifacts", "yw-korean-input"))
    args = ap.parse_args()
    os.makedirs(args.shots, exist_ok=True)
    serve(os.path.abspath(args.root))
    t0 = time.time()
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        for path, key, label, attach in APPS:
            app_check(browser, path, key, label, attach, args.shots, 390, 844, "mobile")
        for path, key, label, attach in APPS:
            app_check(browser, path, key, label, attach, args.shots, 1280, 900, "pc")
        browser.close()

    print()
    print(f"통과 {len(PASS)} · 실패 {len(FAIL)}  ({time.time() - t0:.1f}초)")
    if FAIL:
        print("\n실패 항목:")
        for n, d in FAIL:
            print("  -", n, "→", str(d)[:300])
        sys.exit(1)


if __name__ == "__main__":
    main()
