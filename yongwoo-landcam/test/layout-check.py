import functools, os, threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright
_DEPS="/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS): os.environ["LD_LIBRARY_PATH"]=_DEPS+(":"+os.environ.get("LD_LIBRARY_PATH",""))
class Q(SimpleHTTPRequestHandler):
    def log_message(self,*a): pass
srv=ThreadingHTTPServer(("127.0.0.1",8904), functools.partial(Q, directory="/workspace/work/landcam-repo"))
threading.Thread(target=srv.serve_forever,daemon=True).start()
OUT="/workspace/work/landcam-repo/artifacts/yw-landcam"
sizes=[(390,844),(360,640),(430,932),(1280,800),(1366,768),(1280,1024)]
with sync_playwright() as p:
    b=p.chromium.launch(args=["--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream","--autoplay-policy=no-user-gesture-required"])
    for w,h in sizes:
        ctx=b.new_context(viewport={"width":w,"height":h}, device_scale_factor=1, permissions=["camera"])
        pg=ctx.new_page()
        pg.goto("http://127.0.0.1:8904/yongwoo-landcam/", wait_until="load")
        pg.wait_for_timeout(700)
        g=pg.evaluate("""() => {
          const r = s => { const e=document.querySelector(s); if(!e) return null; const b=e.getBoundingClientRect(); return {t:Math.round(b.top),b:Math.round(b.bottom),l:Math.round(b.left),r:Math.round(b.right),w:Math.round(b.width),h:Math.round(b.height)}; };
          return {shutter:r('#btnShutter'), deck:r('.deck'), meta:r('.deck-meta'), probar:r('#probar'), vf:r('#vf'), frame:r('#vfFrame'), aside:r('.aside'),
                  scrollH:document.documentElement.scrollHeight, innerH:innerHeight, scrollW:document.documentElement.scrollWidth, innerW:innerWidth};
        }""")
        print(w,'x',h,':', {k:g[k] for k in ('scrollH','innerH','scrollW','innerW')})
        print('   shutter', g['shutter'], 'vf', g['vf'], 'aside', g['aside'])
        pg.screenshot(path=f"{OUT}/_layout-{w}x{h}.png", full_page=False)
        ctx.close()
    b.close()
