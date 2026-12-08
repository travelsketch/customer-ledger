"""YW고스톱 로컬 검증 (Playwright) — 390×844 모바일 + 1280×800 PC.

검증 항목
 1) 화면이 뜨고 게임이 시작된다(손패 10장·바닥 8장·남은 패), 가로 넘침 0
 2) 패 내기: 내 손패를 눌러 바닥패를 집고 뒤집기까지 진행된다
 3) 진행 중인 판이 저장되어 새로고침하면 이어서 진행된다
 4) PWA: manifest.webmanifest·sw.js·아이콘·화투패 48장 HTTP 200, manifest 항목, 서비스워커 등록
 5) 오프라인: 서비스워커가 담아 둔 상태에서 인터넷을 끊어도 화면과 화투패 그림이 열린다
 6) 콘솔 오류 0건·페이지 오류 0건

실행: python3 yongwoo-gostop/test/ui-test.py
"""
import json
import os
import re
import sys
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

_DEPS = "/workspace/work/sysroot/usr/lib/x86_64-linux-gnu:/workspace/work/sysroot/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS.split(":")[0]):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

from playwright.sync_api import sync_playwright  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SHOTS = os.path.join("/workspace", "artifacts", "yw-gostop")
PORT = 8931
BASE = f"http://127.0.0.1:{PORT}/yongwoo-gostop/"

results = []


def ok(name, cond, detail=""):
    results.append({"name": name, "pass": bool(cond), "detail": str(detail)[:300]})
    print(("PASS " if cond else "FAIL ") + name + ((" — " + str(detail)[:300]) if detail else ""))


def serve():
    handler = partial(SimpleHTTPRequestHandler, directory=REPO)
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def state(page):
    return page.evaluate(
        """() => { const G = window.__matgo.G;
          return {phase:G.phase, turn:G.turn, busy:G.busy,
            me:G.hands.me.length, ai:G.hands.ai.length, floor:G.floor.length,
            deck:G.deck.length, capsMe:G.caps.me.length, capsAi:G.caps.ai.length,
            money:window.__matgo.S.money, wins:window.__matgo.S.wins,
            losses:window.__matgo.S.losses, bet:G.bet}; }"""
    )


def wait_idle(page, t=12000):
    """AI가 여러 장을 뒤집는 중이면 오래 걸릴 수 있다 — 못 기다려도 치명적이지 않다."""
    try:
        page.wait_for_function("() => window.__matgo && !window.__matgo.G.busy", timeout=t)
        return True
    except Exception:
        return False


def check_screen(page, tag):
    """게임 시작·패 내기·저장 복원까지 한 화면에서 확인."""
    page.goto(BASE, wait_until="load")
    page.wait_for_function("() => window.__matgo && window.__matgo.G.hands.me.length === 10", timeout=15000)
    ok(f"{tag} 제목", page.title() == "YW고스톱", page.title())
    ok(f"{tag} 가로 넘침 없음",
       page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"),
       page.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]"))

    s0 = state(page)
    ok(f"{tag} 게임 시작 — 손패 10장", s0["me"] == 10, s0)
    ok(f"{tag} 게임 시작 — 상대 10장", s0["ai"] == 10, s0)
    ok(f"{tag} 게임 시작 — 바닥 8장", s0["floor"] == 8, s0)
    ok(f"{tag} 게임 시작 — 패 50장(남은 패+보너스)", s0["deck"] + s0["capsMe"] + s0["capsAi"] == 22, s0)
    ok(f"{tag} 첫 머니 1,000,000원", s0["money"] == 1000000, s0["money"])
    page.wait_for_timeout(2600)   # 배분·뒤집기 애니메이션이 끝난 뒤
    ok(f"{tag} 손패·바닥패 그림 표시",
       page.evaluate("() => Array.from(document.querySelectorAll('#myHand .card img, #floor .card img')).every(i => i.complete && i.naturalWidth > 0)"),
       "")
    start_shot = os.path.join(SHOTS, f"local-{tag}-start.png")
    page.screenshot(path=start_shot)

    # 내 차례로 맞춘 뒤 첫 패를 낸다(AI는 잠시 멈춤)
    page.evaluate("() => { __matgo.debug.freezeAI(true); __matgo.debug.setup({turn:'me', phase:'playing'}); }")
    page.wait_for_timeout(300)
    before = state(page)
    cid = page.evaluate("() => __matgo.G.hands.me[0]")
    page.locator(f'#myHand .card[data-cid="{cid}"]').first.click(timeout=5000)
    page.wait_for_timeout(2600)
    after = state(page)
    played = (after["me"] < before["me"]) or after["busy"] or (after["floor"] != before["floor"]) or (after["capsMe"] > before["capsMe"])
    ok(f"{tag} 패 내기 동작", played, {"before": before, "after": after, "card": cid})
    print("  (AI 응수 대기:", "정상" if wait_idle(page) else "계속 진행 중", ")")
    saved = page.evaluate("() => !!localStorage.getItem('matgo:game')")
    ok(f"{tag} 진행 중인 판 저장", saved, "")

    # 새로고침 → 이어하기
    hand_now = page.evaluate("() => __matgo.G.hands.me.slice().sort().join(',')")
    page.reload(wait_until="load")
    page.wait_for_function("() => window.__matgo && window.__matgo.G.hands.me.length > 0", timeout=15000)
    page.wait_for_timeout(500)
    hand_after = page.evaluate("() => __matgo.G.hands.me.slice().sort().join(',')")
    ok(f"{tag} 새로고침 후 이어서 진행", hand_now == hand_after, {"before": hand_now, "after": hand_after})
    page.evaluate("() => localStorage.setItem('matgo:money', '1234567')")
    page.reload(wait_until="load")
    page.wait_for_function("() => window.__matgo && window.__matgo.G.hands.me.length > 0", timeout=15000)
    ok(f"{tag} 저장 키(matgo:*) 그대로 읽힘", page.evaluate("() => __matgo.S.money") == 1234567,
       page.evaluate("() => __matgo.S.money"))
    ok(f"{tag} 머니 표시 반영", page.inner_text("#money").startswith("1,234,567"), page.inner_text("#money"))

    shot = os.path.join(SHOTS, f"local-{tag}-played.png")
    page.screenshot(path=shot, full_page=False)
    return shot


def main():
    os.makedirs(SHOTS, exist_ok=True)
    httpd = serve()
    time.sleep(0.4)
    console_errors = {}

    with sync_playwright() as p:
        browser = p.chromium.launch()

        # ---- 모바일 390×844 ----
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                  is_mobile=True, has_touch=True,
                                  user_agent="Mozilla/5.0 (Linux; Android 14; SM-S928N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36")
        page = ctx.new_page()
        errs = []
        page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))

        check_screen(page, "mobile")

        # ---- PWA 자원 ----
        req = page.request
        for path in ["manifest.webmanifest", "sw.js", "icon.svg", "icon-192.png", "icon-512.png", "icon-512-maskable.png"]:
            r = req.get(BASE + path)
            ok(f"PWA {path} 200", r.status == 200, r.status)
        mf = req.get(BASE + "manifest.webmanifest").json()
        ok("manifest 이름", mf.get("name") == "YW고스톱", mf.get("name"))
        ok("manifest 짧은 이름", mf.get("short_name") == "YW고스톱", mf.get("short_name"))
        ok("manifest start_url ./", mf.get("start_url") == "./", mf.get("start_url"))
        ok("manifest scope ./", mf.get("scope") == "./", mf.get("scope"))
        ok("manifest display standalone", mf.get("display") == "standalone", mf.get("display"))
        sizes = {i.get("sizes") for i in mf.get("icons", [])}
        ok("manifest 아이콘 192/512", {"192x192", "512x512"} <= sizes, sizes)
        ok("manifest 아이콘 any(svg)",
           any(i.get("sizes") == "any" or i.get("purpose") == "any" for i in mf.get("icons", [])), mf.get("icons"))
        ok("manifest theme/background",
           mf.get("theme_color", "").startswith("#") and mf.get("background_color", "").startswith("#"),
           [mf.get("theme_color"), mf.get("background_color")])

        cards = [f"cards/m{m}-{i}.webp" for m in range(1, 13) for i in range(4)]
        bad = []
        for c in cards:
            r = req.get(BASE + c)
            if r.status != 200:
                bad.append((c, r.status))
        ok("화투패 48장 200", not bad, bad)

        page.evaluate("() => localStorage.clear()")
        page.goto(BASE, wait_until="load")
        page.wait_for_function("() => window.__matgo && window.__matgo.G.hands.me.length === 10", timeout=15000)
        page.wait_for_timeout(2600)
        has_link = page.evaluate("() => !!document.querySelector('link[rel=\"manifest\"][href=\"./manifest.webmanifest\"]')")
        ok("head manifest 연결", has_link, "")
        ok("head apple-touch-icon", page.evaluate("() => !!document.querySelector('link[rel=\"apple-touch-icon\"][href=\"./icon-192.png\"]')"), "")
        ok("head 아이콘(svg)", page.evaluate("() => !!document.querySelector('link[rel=\"icon\"][href=\"./icon.svg\"]')"), "")
        page.wait_for_function("() => navigator.serviceWorker && navigator.serviceWorker.controller !== null", timeout=15000)
        ok("서비스워커 등록·활성", page.evaluate("() => navigator.serviceWorker.controller !== null"), "")

        # ---- 오프라인 ----
        ctx.set_offline(True)
        page.reload(wait_until="load")
        page.wait_for_timeout(1200)
        offline_ok = page.evaluate(
            """() => { const G = window.__matgo && window.__matgo.G;
               const imgs = Array.from(document.querySelectorAll('#myHand .card img'));
               return {game: !!G && G.hands.me.length === 10, cards: imgs.length > 0 && imgs.every(i => i.naturalWidth > 0)}; }"""
        )
        ok("오프라인 화면 열림", offline_ok["game"], offline_ok)
        ok("오프라인 화투패 그림", offline_ok["cards"], offline_ok)
        page.screenshot(path=os.path.join(SHOTS, "local-mobile-offline.png"))
        ctx.set_offline(False)
        ok("모바일 콘솔 오류 0건", len(errs) == 0, errs[:3])
        console_errors["mobile"] = errs
        ctx.close()

        # ---- PC 1280×800 ----
        ctx2 = browser.new_context(viewport={"width": 1280, "height": 800})
        page2 = ctx2.new_page()
        errs2 = []
        page2.on("console", lambda m: errs2.append(m.text) if m.type == "error" else None)
        page2.on("pageerror", lambda e: errs2.append("pageerror: " + str(e)))
        shot = check_screen(page2, "pc")
        ok("PC 콘솔 오류 0건", len(errs2) == 0, errs2[:3])
        ok("PC 화면 캡처", os.path.exists(shot), shot)
        ctx2.close()
        browser.close()

    httpd.shutdown()
    passed = sum(1 for r in results if r["pass"])
    print(f"\n{passed}/{len(results)} 통과")
    with open(os.path.join(SHOTS, "local-results.json"), "w", encoding="utf-8") as f:
        json.dump({"passed": passed, "total": len(results), "results": results,
                   "console_errors": console_errors}, f, ensure_ascii=False, indent=1)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
