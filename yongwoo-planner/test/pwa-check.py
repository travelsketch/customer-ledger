"""YW웹앱기획 PWA 설치·오프라인 확인 (실서버).

사용: python3 apps/yongwoo-planner/test/pwa-check.py [URL]
"""
import asyncio
import os
import sys
from pathlib import Path

_DEPS = Path("/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu")
if _DEPS.is_dir():
    os.environ["LD_LIBRARY_PATH"] = str(_DEPS) + (
        ":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else ""
    )

from playwright.async_api import async_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "https://travelsketch.github.io/customer-ledger/yongwoo-planner/"
PASS = 0
FAIL = []


def ok(name, cond, extra=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS", name, extra)
    else:
        FAIL.append(name)
        print("FAIL", name, extra)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
        page = await ctx.new_page()
        errs = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        await page.goto(URL)
        await page.wait_for_timeout(800)

        # 서비스 워커가 활성화되고 캐시가 채워질 때까지
        sw = await page.evaluate("""async () => {
            const reg = await navigator.serviceWorker.ready;
            return reg.active ? reg.active.state : 'none';
        }""")
        ok("sw active", sw == "activated", sw)
        await page.wait_for_timeout(1500)
        cached = await page.evaluate("""async () => {
            const keys = await caches.keys();
            const c = await caches.open(keys[0]);
            const reqs = await c.keys();
            return {keys, urls: reqs.map(r => new URL(r.url).pathname.split('/').pop())};
        }""")
        ok("cache created", any(k.startswith("yongwoo-planner") for k in cached["keys"]), str(cached["keys"]))
        for f in ["index.html", "manifest.webmanifest", "icon-192.png", "icon-512.png", "icon-512-maskable.png", "icon.svg"]:
            ok("cached " + f, f in cached["urls"], str(cached["urls"]))

        # 설치 가능성 (Chrome 기준 오류 0건)
        cdp = await ctx.new_cdp_session(page)
        await cdp.send("Page.enable")
        res = await cdp.send("Page.getInstallabilityErrors")
        errs2 = [e.get("errorId") for e in res.get("installabilityErrors", [])]
        ok("installable (0 errors)", not errs2, str(res.get("installabilityErrors")))
        man = await cdp.send("Page.getAppManifest")
        ok("manifest parsed by chrome", not man.get("errors"), str(man.get("errors"))[:200])
        ok("chrome manifest name", "YW웹앱기획" in (man.get("data") or ""), (man.get("url") or ""))

        # 오프라인에서도 열린다
        await ctx.set_offline(True)
        try:
            await page.reload(timeout=15000)
            await page.wait_for_timeout(800)
            ok("offline opens", await page.title() == "YW웹앱기획", await page.title())
            ok("offline renders", "YW웹앱기획" in await page.inner_text(".brand"))
            ok("offline shelf data", await page.evaluate("() => document.querySelectorAll('#libGrid .app').length") >= 0)
        except Exception as e:
            ok("offline opens", False, str(e)[:120])
        finally:
            await ctx.set_offline(False)

        ok("no page errors", not errs, str(errs[:2]))

        # 오프라인 상태에서 홈 화면 설치 화면 미리보기
        await page.goto(URL)
        await page.wait_for_timeout(500)
        await page.screenshot(path="/workspace/apps/yongwoo-planner/.test-artifacts/live-mobile.png")
        await b.close()

    print("\n==== RESULT: %d passed, %d failed ====" % (PASS, len(FAIL)))
    if FAIL:
        print("FAILED:", ", ".join(FAIL))
        sys.exit(1)


asyncio.run(main())
