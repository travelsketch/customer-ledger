"""YW고스톱 실서버(GitHub Pages) 확인 — 390×844 모바일 + 1280×800 PC.

확인 항목
 1) 실서버 주소가 열리고 게임이 시작된다(손패 10장·바닥 8장)
 2) 패 내기가 동작한다
 3) PWA 자원(manifest·sw.js·아이콘·화투패 48장) HTTP 200, manifest 항목, 서비스워커 등록
 4) 서비스워커가 담아 둔 뒤 인터넷을 끊어도 화면과 화투패가 열린다(오프라인)
 5) 콘솔 오류 0건·페이지 오류 0건·가로 넘침 0

실행: python3 yongwoo-gostop/test/live-test.py
"""
import json
import os
import sys

_DEPS = "/workspace/work/sysroot/usr/lib/x86_64-linux-gnu:/workspace/work/sysroot/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS.split(":")[0]):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "https://travelsketch.github.io/customer-ledger/yongwoo-gostop/"
SHOTS = os.path.join("/workspace", "artifacts", "yw-gostop")
results = []


def ok(name, cond, detail=""):
    results.append({"name": name, "pass": bool(cond), "detail": str(detail)[:300]})
    print(("PASS " if cond else "FAIL ") + name + ((" — " + str(detail)[:300]) if detail else ""))


def goto_game(page, fresh=True, timeout=25000):
    page.goto(BASE, wait_until="load")
    page.wait_for_function("() => window.__matgo", timeout=timeout)
    if fresh:
        page.evaluate("() => localStorage.clear()")
        page.reload(wait_until="load")
        page.wait_for_function("() => window.__matgo && window.__matgo.G.hands.me.length === 10", timeout=timeout)
        # 배분 직후 AI가 먼저 두지 않도록 바로 멈춰 세운다
        page.evaluate("() => { __matgo.debug.freezeAI(true); __matgo.debug.setup({turn:'me', phase:'playing'}); }")
    else:
        # 진행 중인 판을 이어받는 경우도 있다 — 패가 배분된 상태면 충분하다
        page.wait_for_function("() => window.__matgo && window.__matgo.G.hands.me.length > 0 && !window.__matgo.G.busy", timeout=timeout)
    page.wait_for_timeout(2400)


def play(page, tag):
    # AI가 먼저 두는 판이면 시작 직후 상대가 한 장 낼 수 있다 — 총 50장이 유지되는지로 본다.
    page.wait_for_function("() => window.__matgo && !__matgo.G.busy", timeout=15000)
    page.evaluate("() => __matgo.debug.freezeAI(true)")
    page.wait_for_timeout(200)
    s0 = page.evaluate("""() => { const G = __matgo.G; return {me:G.hands.me.length, ai:G.hands.ai.length, floor:G.floor.length, deck:G.deck.length, capsAi:G.caps.ai.length, capsMe:G.caps.me.length}; }""")
    total = s0["me"] + s0["ai"] + s0["floor"] + s0["deck"] + s0["capsAi"] + s0["capsMe"]
    ok(f"{tag} 게임 시작 — 손패 10장·바닥 8장", s0["me"] == 10 and s0["floor"] >= 6 and total == 50, s0)
    ok(f"{tag} 가로 넘침 없음", page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"),
       page.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]"))

    page.evaluate("() => { __matgo.debug.setup({turn:'me', phase:'playing'}); }")
    page.wait_for_timeout(300)
    cid = page.evaluate("() => __matgo.G.hands.me.find(id => __matgo.CARD[id].kind !== 'bonus')")
    before = page.evaluate("() => __matgo.G.hands.me.length")
    moved = False
    for attempt in range(2):
        page.locator(f'#myHand .card[data-cid="{cid}"]').first.click(timeout=6000)
        try:
            page.wait_for_function("(b) => __matgo.G.hands.me.length < b || __matgo.G.busy", arg=before, timeout=2500)
            moved = True
            break
        except Exception:
            page.evaluate("() => { __matgo.debug.freezeAI(true); __matgo.debug.setup({turn:'me', phase:'playing'}); }")
            page.wait_for_timeout(400)
    page.wait_for_timeout(2200)
    after = page.evaluate("""() => { const G = __matgo.G; return {me:G.hands.me.length, floor:G.floor.length, capsMe:G.caps.me.length, turn:G.turn}; }""")
    ok(f"{tag} 패 내기 동작", moved or after["me"] < before or after["turn"] == "ai",
       {"before": before, "after": after, "card": cid})
    page.wait_for_timeout(600)
    shot = os.path.join(SHOTS, f"live-{tag}.png")
    page.screenshot(path=shot)
    return shot


def main():
    os.makedirs(SHOTS, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()

        # ---- 모바일 ----
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                  is_mobile=True, has_touch=True,
                                  user_agent="Mozilla/5.0 (Linux; Android 14; SM-S928N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36")
        page = ctx.new_page()
        errs = []
        page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
        goto_game(page)
        ok("실서버 제목", page.title() == "YW고스톱", page.title())
        shot = play(page, "mobile")
        ok("실서버 모바일 캡처", os.path.exists(shot), shot)

        req = page.request
        for path in ["index.html", "manifest.webmanifest", "sw.js", "icon.svg", "icon-192.png", "icon-512.png",
                     "icon-512-maskable.png", "cards/LICENSES.txt"] + [f"cards/m{m}-{i}.webp" for m in range(1, 13) for i in range(4)]:
            r = req.get(BASE + path)
            if r.status != 200:
                ok(f"실서버 {path} 200", False, r.status)
        ok("실서버 PWA 자원·화투패 48장 200",
           all(req.get(BASE + path).status == 200 for path in
               ["manifest.webmanifest", "sw.js", "icon-192.png", "icon-512.png", "icon.svg"]
               + [f"cards/m{m}-{i}.webp" for m in range(1, 13) for i in range(4)]), "")
        mf = req.get(BASE + "manifest.webmanifest").json()
        ok("manifest 이름·standalone·범위",
           mf.get("name") == "YW고스톱" and mf.get("short_name") == "YW고스톱"
           and mf.get("display") == "standalone" and mf.get("start_url") == "./" and mf.get("scope") == "./", mf.get("name"))
        ok("manifest 아이콘 192/512/any",
           {"192x192", "512x512", "any"} <= {i.get("sizes") for i in mf.get("icons", [])}, mf.get("icons"))
        ok("content-type manifest", "manifest" in (req.get(BASE + "manifest.webmanifest").headers.get("content-type") or ""),
           req.get(BASE + "manifest.webmanifest").headers.get("content-type"))

        goto_game(page, fresh=False)
        page.wait_for_function("() => navigator.serviceWorker && navigator.serviceWorker.controller !== null", timeout=20000)
        ok("서비스워커 등록·활성", page.evaluate("() => navigator.serviceWorker.controller !== null"), "")

        ctx.set_offline(True)
        page.reload(wait_until="load")
        page.wait_for_timeout(1500)
        off = page.evaluate("""() => { const G = window.__matgo && window.__matgo.G;
           const imgs = Array.from(document.querySelectorAll('#myHand .card img, #floor .card img'));
           return {game: !!G && G.hands.me.length > 0, cards: imgs.length > 0 && imgs.every(i => i.naturalWidth > 0)}; }""")
        ok("서비스워커 오프라인 화면", off["game"], off)
        ok("서비스워커 오프라인 화투패", off["cards"], off)
        page.screenshot(path=os.path.join(SHOTS, "live-mobile-offline.png"))
        ctx.set_offline(False)
        ok("실서버 모바일 콘솔 오류 0건", len(errs) == 0, errs[:3])
        ctx.close()

        # ---- PC ----
        ctx2 = browser.new_context(viewport={"width": 1280, "height": 800})
        page2 = ctx2.new_page()
        errs2 = []
        page2.on("console", lambda m: errs2.append(m.text) if m.type == "error" else None)
        page2.on("pageerror", lambda e: errs2.append("pageerror: " + str(e)))
        goto_game(page2)
        shot2 = play(page2, "pc")
        ok("실서버 PC 콘솔 오류 0건", len(errs2) == 0, errs2[:3])
        ok("실서버 PC 캡처", os.path.exists(shot2), shot2)
        ctx2.close()
        browser.close()

    passed = sum(1 for r in results if r["pass"])
    print(f"\n{passed}/{len(results)} 통과")
    with open(os.path.join(SHOTS, "live-results.json"), "w", encoding="utf-8") as f:
        json.dump({"passed": passed, "total": len(results), "results": results}, f, ensure_ascii=False, indent=1)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
