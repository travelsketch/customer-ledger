"""화이트밸런스 톤 변화와 셀카 좌우 반전을 합성 이미지로 정확히 확인."""
import os, json
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ.get("LD_LIBRARY_PATH") if os.environ.get("LD_LIBRARY_PATH") else "")
import functools, threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

ROOT = "/workspace/work/bwcam-repo"
PORT = 8883
OUT = "/workspace/artifacts/yw-bwcam"


class Q(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Q, directory=ROOT))
threading.Thread(target=srv.serve_forever, daemon=True).start()

R = {}
with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera"], service_workers="block")
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(f"http://127.0.0.1:{PORT}/yongwoo-bwcam/")
    pg.wait_for_timeout(1200)

    R["wbTones"] = pg.evaluate("""async ()=>{
      // 파랑 하늘 / 살구빛 피부 / 초록 잎 — 세 색의 흑백 밝기가 WB에 따라 달라지는지
      const W=600,H=300, cv=document.createElement('canvas'); cv.width=W; cv.height=H;
      const c=cv.getContext('2d');
      c.fillStyle='rgb(40,80,190)'; c.fillRect(0,0,W/3,H);
      c.fillStyle='rgb(225,180,150)'; c.fillRect(W/3,0,W/3,H);
      c.fillStyle='rgb(70,120,60)'; c.fillRect(W*2/3,0,W/3,H);
      const out={};
      for(const wb of ['awb','day','cloud','tungsten','fluorescent']){
        YWBW.setWb(wb);
        const o=YWBW.developSource(cv,'trix400',{aspect:null,mirror:false,maxEdge:600});
        const d=o.getContext('2d').getImageData(0,0,o.width,o.height).data;
        const seg=[];
        for(let i=0;i<3;i++){
          let s=0,n=0;
          const x0=Math.floor(i*o.width/3)+10;
          for(let y=10;y<o.height-10;y+=3) for(let x=x0;x<x0+Math.floor(o.width/3)-20;x+=3){ s+=d[(y*o.width+x)*4]; n++; }
          seg.push(+(s/n).toFixed(1));
        }
        out[wb]={sky:seg[0], skin:seg[1], leaf:seg[2]};
      }
      YWBW.setWb('awb');
      return out;
    }""")

    R["mirror"] = pg.evaluate("""async ()=>{
      const W=400,H=200, cv=document.createElement('canvas'); cv.width=W; cv.height=H;
      const c=cv.getContext('2d');
      c.fillStyle='#111'; c.fillRect(0,0,W/2,H);
      c.fillStyle='#eee'; c.fillRect(W/2,0,W/2,H);
      const a=YWBW.developSource(cv,'trix400',{aspect:null,mirror:false,maxEdge:400});
      const m=YWBW.developSource(cv,'trix400',{aspect:null,mirror:true,maxEdge:400});
      function half(cv){
        const d=cv.getContext('2d').getImageData(0,0,cv.width,cv.height).data;
        let l=0,r=0,n=0;
        for(let y=0;y<cv.height;y+=4)for(let x=0;x<cv.width;x+=4){
          const v=d[(y*cv.width+x)*4];
          if(x<cv.width/2) l+=v; else r+=v; n++;
        }
        return [+(l/n).toFixed(1), +(r/n).toFixed(1)];
      }
      return {normalHalf: half(a), mirroredHalf: half(m)};
    }""")
    R["errors"] = errs
    ctx.close()
    b.close()

with open(OUT + "/verify-wb-mirror.json", "w") as f:
    json.dump(R, f, ensure_ascii=False, indent=2)
print(json.dumps(R, ensure_ascii=False, indent=1))
