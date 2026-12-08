import functools, os, threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ.get("LD_LIBRARY_PATH", "") if os.environ.get("LD_LIBRARY_PATH") else "")

ROOT = "/workspace/work/landcam-repo"
PORT = 8901
BASE = f"http://127.0.0.1:{PORT}/yongwoo-landcam/"
OUT = "/workspace/work/landcam-repo/artifacts/yw-landcam"
os.makedirs(OUT, exist_ok=True)


class Q(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Q, directory=ROOT))
    threading.Thread(target=srv.serve_forever, daemon=True).start()


def main():
    serve()
    with sync_playwright() as p:
        b = p.chromium.launch(args=[
            "--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream",
            "--use-file-for-fake-video-capture=/workspace/work/landcam-repo/yongwoo-landcam/test/scene.y4m",
            "--autoplay-policy=no-user-gesture-required",
        ])
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                            permissions=["camera"], has_touch=True, accept_downloads=True)
        pg = ctx.new_page()
        errs = []
        pg.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
        pg.goto(BASE, wait_until="load")
        pg.wait_for_timeout(1200)
        print("ready attr:", pg.evaluate("document.body.dataset.ready"))
        pg.screenshot(path=OUT + "/_smoke-01-start.png")
        pg.click("#btnStart")
        pg.wait_for_timeout(2500)
        print("camera:", pg.evaluate("window.YWLC && YWLC.ready()"))
        print("state:", pg.evaluate("YWLC.state"))
        print("devices:", pg.evaluate("YWLC.devices()"))
        pg.screenshot(path=OUT + "/_smoke-02-camera.png")
        print("overflow:", pg.evaluate("({sw:document.documentElement.scrollWidth, iw:window.innerWidth, bw:document.body.scrollWidth})"))
        print("errors:", errs[:8])
        b.close()


if __name__ == "__main__":
    main()
