"""보고용 스크린샷 — 수묵·수채화 미리보기/촬영 결과."""
import os, json
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")
import functools, threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

ROOT = "/workspace/work/bwcam-repo"
PORT = 8884
Y4M = ROOT + "/yongwoo-bwcam/test/scene.y4m"
OUT = "/workspace/artifacts/yw-bwcam"


class Q(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Q, directory=ROOT))
threading.Thread(target=srv.serve_forever, daemon=True).start()

with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
                                f"--use-file-for-fake-video-capture={Y4M}",
                                "--autoplay-policy=no-user-gesture-required"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                        permissions=["camera"], has_touch=True, service_workers="block")
    pg = ctx.new_page()
    pg.add_init_script("try{localStorage.setItem('ywMonoCamera.v1', JSON.stringify({sound:false}))}catch(e){}")
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append("c:" + m.text) if m.type == "error" else None)
    pg.goto(f"http://127.0.0.1:{PORT}/yongwoo-bwcam/")
    pg.wait_for_timeout(2800)

    # 필름 스트립을 수묵 구간으로
    for fid, shot in (("sumiDamo", "v4-01-sumi-damo"), ("sumiJinmuk", "v4-02-sumi-jinmuk"),
                      ("sumiBal", "v4-03-sumi-bal"), ("monoWash", "v4-04-mono-wash"),
                      ("paleWash", "v4-05-pale-wash"), ("vividWash", "v4-06-vivid-wash")):
        pg.evaluate("id=>YWBW.selectFilm(id)", fid)
        pg.wait_for_timeout(700)
        pg.screenshot(path=f"{OUT}/{shot}.png")

    # 촬영 → 필름 롤 → 크게 보기
    pg.evaluate("YWBW.selectFilm('sumiJinmuk')")
    pg.wait_for_timeout(500)
    n0 = pg.evaluate("YWBW.getRoll().length")
    pg.evaluate("YWBW.capture()")
    pg.wait_for_function(f"YWBW.getRoll().length>{n0}", timeout=60000)
    pg.wait_for_timeout(700)
    pg.screenshot(path=OUT + "/v4-07-after-capture.png")
    pg.click("#btnRoll")
    pg.wait_for_timeout(700)
    pg.screenshot(path=OUT + "/v4-08-roll.png")
    pg.click("#rollGrid .shot")
    pg.wait_for_timeout(700)
    pg.screenshot(path=OUT + "/v4-09-viewer.png")
    pg.click("#vwClose")
    pg.evaluate("YWBW.closeSheet('sheetRoll')")
    pg.wait_for_timeout(300)

    # 현상실에 사진을 넣고 수채화 미리보기
    pg.evaluate("YWBW.openSheet('sheetDevelop')")
    pg.wait_for_timeout(400)
    pg.set_input_files("#fileInput", ROOT + "/yongwoo-bwcam/test/sample-scene.jpg")
    pg.wait_for_timeout(1200)
    for fid, shot in (("monoWash", "v4-10-dev-mono"), ("vividWash", "v4-11-dev-vivid")):
        pg.evaluate("id=>YWBW.selectFilm(id)", fid)
        pg.wait_for_timeout(700)
        pg.screenshot(path=f"{OUT}/{shot}.png")
    pg.evaluate("YWBW.closeSheet('sheetDevelop')")

    # 설정 시트
    pg.click("#btnSettings")
    pg.wait_for_timeout(600)
    pg.screenshot(path=OUT + "/v4-12-settings.png")

    print("errs", errs)
    ctx.close()
    b.close()
