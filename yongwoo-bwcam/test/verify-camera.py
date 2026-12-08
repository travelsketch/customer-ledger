"""카메라 4기능(전면·ISO·WB·줌) 수치 검증 — 페이크 카메라(y4m) 사용.

결과: artifacts/yw-bwcam/verify-v110-camera.json + 스크린샷 v2-*.png
"""
import os, json
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")
import functools, threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

ROOT = "/workspace/work/bwcam-repo"
PORT = 8881
BASE = f"http://127.0.0.1:{PORT}/yongwoo-bwcam/"
Y4M = ROOT + "/yongwoo-bwcam/test/scene.y4m"
OUT = "/workspace/artifacts/yw-bwcam"
R = {"checks": {}, "errors": []}


class Q(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Q, directory=ROOT))
threading.Thread(target=srv.serve_forever, daemon=True).start()

ARGS = [
    "--use-fake-device-for-media-stream",
    "--use-fake-ui-for-media-stream",
    f"--use-file-for-fake-video-capture={Y4M}",
    "--autoplay-policy=no-user-gesture-required",
]


def mean(pg):
    return pg.evaluate("()=>{const s=YWBW.stats(); return s && +s.mean.toFixed(2);}")


with sync_playwright() as p:
    b = p.chromium.launch(args=ARGS)
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                        permissions=["camera"], has_touch=True, service_workers="block")
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    pg.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
    pg.goto(BASE)
    pg.wait_for_timeout(3000)
    R["checks"]["version"] = pg.evaluate("YWBW.version")
    R["checks"]["filmCount"] = pg.evaluate("YWBW.films.length")
    R["checks"]["caps"] = pg.evaluate("YWBW.caps().flags")

    # ── 1. 전면/후면 전환 ─────────────────────────────
    st0 = pg.evaluate("YWBW.state")
    R["checks"]["facingStart"] = {"facing": st0["facing"], "label": pg.inner_text("#lensLabel"),
                                  "hudLens": pg.inner_text("#hudLens"), "mirrorOn": pg.evaluate("YWBW.mirrorOn()")}
    pg.screenshot(path=OUT + "/v2-01-back.png")
    pg.click("#btnSwap")
    pg.wait_for_timeout(1800)
    st1 = pg.evaluate("YWBW.state")
    R["checks"]["facingFront"] = {"facing": st1["facing"], "label": pg.inner_text("#lensLabel"),
                                  "hudLens": pg.inner_text("#hudLens"), "mirrorOn": pg.evaluate("YWBW.mirrorOn()"),
                                  "btnLabel": pg.get_attribute("#btnSwap", "aria-label"),
                                  "toast": pg.inner_text("#toast")}
    R["checks"]["facingChanged"] = st0["facing"] != st1["facing"]
    pg.screenshot(path=OUT + "/v2-02-front.png")
    pg.click("#btnSwap")
    pg.wait_for_timeout(1500)
    R["checks"]["facingBackAgain"] = pg.evaluate("YWBW.state.facing")

    # 셀카 반전 옵션과 연동되는지 + 실제 픽셀이 좌우 반전되는지
    flip = pg.evaluate("""async ()=>{
      const img=new Image(); img.src='test/sample-scene.jpg'; await img.decode();
      const cv=document.createElement('canvas'); cv.width=600; cv.height=400;
      cv.getContext('2d').drawImage(img,0,0,600,400);
      const a=YWBW.developSource(cv,'trix400',{aspect:null,mirror:false});
      const m=YWBW.developSource(cv,'trix400',{aspect:null,mirror:true});
      const S=120;
      const da=document.createElement('canvas'); da.width=S; da.height=80;
      da.getContext('2d').drawImage(a,0,0,S,80);
      const dm=document.createElement('canvas'); dm.width=S; dm.height=80;
      dm.getContext('2d').drawImage(m,0,0,S,80);
      const A=da.getContext('2d').getImageData(0,0,S,80).data;
      const M=dm.getContext('2d').getImageData(0,0,S,80).data;
      let sameFlip=0, plain=0, n=0;
      for(let y=0;y<80;y++){for(let x=0;x<S;x++){
        const i=(y*S+x)*4, j=(y*S+(S-1-x))*4;
        sameFlip+=Math.abs(A[i]-M[j]); plain+=Math.abs(A[i]-M[i]); n++;
      }}
      return {mirrorMatchesFlip:+(sameFlip/n).toFixed(2), mirrorVsPlain:+(plain/n).toFixed(2), n:n};
    }""")
    R["checks"]["mirrorPixelFlip"] = flip
    pg.evaluate("YWBW.switchFacing ? 0 : 0")

    # ── 2. ISO ───────────────────────────────────────
    iso = {}
    pg.evaluate("YWBW.setIso('auto')")
    pg.wait_for_timeout(700)
    iso["auto"] = mean(pg)
    for v in (100, 800, 3200):
        pg.evaluate(f"YWBW.setIso({v})")
        pg.wait_for_timeout(700)
        iso[str(v)] = mean(pg)
    R["checks"]["isoPreviewMean"] = iso
    pg.evaluate("YWBW.setIso(1600)")
    pg.wait_for_timeout(400)
    R["checks"]["isoHud"] = {"hudIso": pg.inner_text("#hudIso"), "dkIso": pg.inner_text("#dkIsoTx"),
                             "deck": pg.inner_text("#deckMeta")}
    pg.evaluate("YWBW.capture()")
    pg.wait_for_function("YWBW.getRoll().length>=1", timeout=40000)
    pg.wait_for_timeout(500)
    rec = pg.evaluate("YWBW.getRoll()[0]")
    iso1600 = pg.evaluate("id=>YWBW.rollStat(id)", rec["id"])
    pg.evaluate("YWBW.setIso(100)")
    pg.wait_for_timeout(600)
    pg.evaluate("YWBW.capture()")
    pg.wait_for_function("YWBW.getRoll().length>=2", timeout=40000)
    pg.wait_for_timeout(500)
    rec2 = pg.evaluate("YWBW.getRoll()[0]")
    iso100 = pg.evaluate("id=>YWBW.rollStat(id)", rec2["id"])
    R["checks"]["isoCapture"] = {"iso1600": iso1600, "iso100": iso100,
                                 "meta1600": {k: rec.get(k) for k in ("iso", "wb", "zoom", "facing")}}
    pg.evaluate("YWBW.setIso('auto')")

    # ── 3. 화이트밸런스 ──────────────────────────────
    wb = {}
    for wid in ("awb", "day", "cloud", "tungsten", "fluorescent"):
        pg.evaluate(f"YWBW.setWb('{wid}')")
        pg.wait_for_timeout(600)
        wb[wid] = {"mean": mean(pg), "hud": pg.inner_text("#hudWb"), "dk": pg.inner_text("#dkWbTx")}
    R["checks"]["wbPreview"] = wb
    # 같은 사진을 현상실 경로로 → 하늘(파랑)·땅(초록) 톤 변화
    wbdiff = pg.evaluate("""async ()=>{
      const img=new Image(); img.src='test/sample-scene.jpg'; await img.decode();
      const cv=document.createElement('canvas'); cv.width=700; cv.height=467;
      cv.getContext('2d').drawImage(img,0,0,700,467);
      const out={};
      for(const wb of ['awb','tungsten','cloud','fluorescent']){
        YWBW.setWb(wb);
        const o=YWBW.developSource(cv,'trix400',{aspect:null});
        const d=o.getContext('2d').getImageData(0,0,o.width,o.height).data;
        let sky=0,land=0,n1=0,n2=0;
        for(let y=0;y<o.height;y+=2){for(let x=0;x<o.width;x+=2){
          const v=d[(y*o.width+x)*4];
          if(y<o.height*0.35){sky+=v;n1++;} else if(y>o.height*0.7){land+=v;n2++;}
        }}
        out[wb]={sky:+(sky/n1).toFixed(1), land:+(land/n2).toFixed(1)};
      }
      return out;
    }""")
    R["checks"]["wbDevelop"] = wbdiff
    pg.evaluate("YWBW.setWb('awb')")

    # ── 4. 줌 ────────────────────────────────────────
    # 4-1 크롭 계산이 정확한가 (중앙 크롭)
    R["checks"]["zoomRect"] = pg.evaluate("""()=>{
      const a=YWBW.frameRect(1200,800,1.5,1), b=YWBW.frameRect(1200,800,1.5,2), c=YWBW.frameRect(1200,800,1.5,3);
      return {z1:a, z2:b, z3:c};
    }""")
    # 4-2 중성 필름으로 1배 중심부 = 2배 전체 인지 픽셀 비교
    R["checks"]["zoomCropPixel"] = pg.evaluate("""async ()=>{
      if(!YWBW.films.some(f=>f.id==='__neutral')){
        YWBW.films.push({id:'__neutral',name:'N',meta:'',desc:'',traits:{contrast:'',grain:'',best:''},
          iso:400,shutter:'1/125',aperture:'F2',w:[0.3,0.55,0.15],black:0,white:1,k:0,gamma:1,lift:0,rolloff:0,
          toneS:[0,0,0],toneH:[0,0,0],grain:0,gsize:1,vig:0});
      }
      const img=new Image(); img.src='test/sample-scene.jpg'; await img.decode();
      const cv=document.createElement('canvas'); cv.width=1200; cv.height=800;
      cv.getContext('2d').drawImage(img,0,0,1200,800);
      const a=YWBW.developSource(cv,'__neutral',{aspect:1.5,zoom:1,maxEdge:900});
      const z=YWBW.developSource(cv,'__neutral',{aspect:1.5,zoom:2,maxEdge:900});
      const W=a.width,H=a.height;
      const t=document.createElement('canvas'); t.width=W;t.height=H;
      t.getContext('2d').drawImage(a, Math.round(W*0.25), Math.round(H*0.25), Math.round(W*0.5), Math.round(H*0.5), 0,0,W,H);
      const da=a.getContext('2d').getImageData(0,0,W,H).data;
      const dz=z.getContext('2d').getImageData(0,0,W,H).data;
      const dt=t.getContext('2d').getImageData(0,0,W,H).data;
      let crop=0, full=0, n=0;
      for(let i=0;i<dz.length;i+=4){ crop+=Math.abs(dt[i]-dz[i]); full+=Math.abs(da[i]-dz[i]); n++; }
      return {centerCropVsZoom2:+(crop/n).toFixed(2), zoom1VsZoom2:+(full/n).toFixed(2), w:W, h:H};
    }""")
    # 4-3 1x/2x/3x 미리보기 화각이 실제로 바뀌는가 (칸별 밝기 상관)
    def preview_grid():
        return pg.evaluate("YWBW.previewGrid(6,4)")
    pg.evaluate("YWBW.setZoom(1)")
    pg.wait_for_timeout(800)
    g1 = preview_grid()
    pg.evaluate("YWBW.setZoom(2)")
    pg.wait_for_timeout(800)
    g2 = preview_grid()
    pg.evaluate("YWBW.setZoom(3)")
    pg.wait_for_timeout(800)
    g3 = preview_grid()
    def corr(a, b):
        ma, mb = sum(a) / len(a), sum(b) / len(b)
        num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
        da = sum((x - ma) ** 2 for x in a) ** 0.5
        db = sum((y - mb) ** 2 for y in b) ** 0.5
        return round(num / (da * db + 1e-9), 3)
    R["checks"]["zoomPreview"] = {"grid1": g1, "grid2": g2, "grid3": g3,
                                 "corr1_2": corr(g1, g2), "corr1_3": corr(g1, g3)}
    # 4-4 2배로 촬영 → 메타와, 미리보기와 같은 화각인지 (칸별 밝기 비교)
    pg.evaluate("YWBW.setZoom(2)")
    pg.wait_for_timeout(700)
    pg.evaluate("YWBW.capture()")
    pg.wait_for_function("YWBW.getRoll().length>=3", timeout=40000)
    pg.wait_for_timeout(600)
    rec3 = pg.evaluate("YWBW.getRoll()[0]")
    cap_grid = pg.evaluate("id=>YWBW.rollGrid(id,6,4)", rec3["id"])
    prev_grid = preview_grid()
    R["checks"]["zoomCapture"] = {"meta": {k: rec3.get(k) for k in ("zoom", "w", "h")},
                                  "captureGrid": cap_grid, "previewGrid": prev_grid,
                                  "corr": corr(cap_grid, prev_grid)}
    pg.screenshot(path=OUT + "/v2-03-zoom2.png")
    pg.evaluate("YWBW.setZoom(1)")
    pg.wait_for_timeout(400)

    # ── 독 UI 동작 ──────────────────────────────────
    pg.click("#dkIso")
    pg.wait_for_timeout(300)
    R["checks"]["dockOpen"] = {"optHidden": pg.evaluate("document.getElementById('dkOpt').hidden"),
                               "expanded": pg.get_attribute("#dkIso", "aria-expanded")}
    pg.screenshot(path=OUT + "/v2-04-dock-iso.png")
    pg.click("#dkIsoOpt button[data-iso='800']")
    pg.wait_for_timeout(500)
    R["checks"]["dockIsoPick"] = {"state": pg.evaluate("YWBW.state.iso"), "mode": pg.evaluate("YWBW.state.isoMode"),
                                  "pressed": pg.get_attribute("#dkIsoOpt button[data-iso='800']", "aria-pressed")}
    pg.click("#dkWb")
    pg.wait_for_timeout(300)
    pg.screenshot(path=OUT + "/v2-05-dock-wb.png")
    pg.click("#dkZoom")
    pg.wait_for_timeout(300)
    pg.screenshot(path=OUT + "/v2-06-dock-zoom.png")
    pg.click("#dkZoomOpt button[data-zoom='3']")
    pg.wait_for_timeout(500)
    R["checks"]["dockZoomPick"] = {"zoom": pg.evaluate("YWBW.state.zoom"), "hud": pg.inner_text("#hudZoomTx")}
    pg.click("#dkZoom")
    pg.wait_for_timeout(200)

    R["checks"]["overflow"] = pg.evaluate("document.documentElement.scrollWidth-document.documentElement.clientWidth")
    R["checks"]["vOverflow"] = pg.evaluate("document.documentElement.scrollHeight-document.documentElement.clientHeight")
    R["checks"]["errors"] = errs
    ctx.close()
    b.close()

with open(OUT + "/verify-v110-camera.json", "w") as f:
    json.dump(R, f, ensure_ascii=False, indent=2)
print(json.dumps(R, ensure_ascii=False, indent=1))
