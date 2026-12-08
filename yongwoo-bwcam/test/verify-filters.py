"""19종 필터 전수 검증 — 미리보기·촬영·현상실·라이브러리 + 레이아웃.

결과: artifacts/yw-bwcam/verify-v110-filters.json, screenshots v3-*.png
"""
import os, json, statistics
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")
import functools, threading, time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

ROOT = "/workspace/work/bwcam-repo"
PORT = 8882
BASE = f"http://127.0.0.1:{PORT}/yongwoo-bwcam/"
Y4M = ROOT + "/yongwoo-bwcam/test/scene.y4m"
OUT = "/workspace/artifacts/yw-bwcam"
R = {"films": {}, "checks": {}, "errors": []}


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

    films = pg.evaluate("YWBW.films.map(f=>[f.id,f.name,f.kind||'film'])")
    R["checks"]["filmCount"] = len(films)
    R["checks"]["kinds"] = {"sumi": sum(1 for f in films if f[2] == "sumi"),
                            "watercolor": sum(1 for f in films if f[2] == "watercolor"),
                            "film": sum(1 for f in films if f[2] == "film")}

    # 라이브러리 배지
    pg.evaluate("YWBW.openSheet('sheetFilm')")
    pg.wait_for_timeout(500)
    R["checks"]["library"] = pg.evaluate("""()=>({
      cards: document.querySelectorAll('#libSheet .fcard').length,
      sumi: document.querySelectorAll('#libSheet .badge-p.sumi').length,
      wc: document.querySelectorAll('#libSheet .badge-p.wc').length,
      portrait: document.querySelectorAll('#libSheet .badge-p:not(.sumi):not(.wc)').length
    })""")
    pg.screenshot(path=OUT + "/v3-01-library.png")
    pg.evaluate("""()=>{const el=document.querySelector('#libSheet .fcard[data-id="sumiDamo"]'); if(el) el.scrollIntoView({block:'center'});}""")
    pg.wait_for_timeout(600)
    pg.screenshot(path=OUT + "/v3-02-library-sumi.png")
    pg.evaluate("""()=>{const el=document.querySelector('#libSheet .fcard[data-id="vividWash"]'); if(el) el.scrollIntoView({block:'center'});}""")
    pg.wait_for_timeout(600)
    pg.screenshot(path=OUT + "/v3-03-library-wc.png")
    pg.evaluate("YWBW.closeSheet('sheetFilm')")
    pg.wait_for_timeout(300)

    # 칩 배지
    R["checks"]["chips"] = pg.evaluate("""()=>({
      chips: document.querySelectorAll('#filmstrip .fchip').length,
      sumiBadge: [...document.querySelectorAll('#filmstrip .fc-badge.sumi')].map(e=>e.textContent),
      wcBadge: [...document.querySelectorAll('#filmstrip .fc-badge.wc')].map(e=>e.textContent)
    })""")

    # ── 1) 실시간 미리보기 19종 ─────────────────────
    prev = {}
    for fid, name, kind in films:
        pg.evaluate("id=>YWBW.selectFilm(id)", fid)
        pg.wait_for_timeout(420)
        st = pg.evaluate("YWBW.stats()")
        prev[fid] = {"name": name, "kind": kind, "mean": round(st["mean"], 2), "paintMs": round(st["paintMs"], 1)}
        R["films"].setdefault(fid, {})["preview"] = prev[fid]
    means = [v["mean"] for v in prev.values()]
    R["checks"]["preview"] = {"allRendered": all(m > 1 for m in means),
                              "distinctMeans": len({round(m) for m in means}),
                              "maxPaintMs": max(v["paintMs"] for v in prev.values())}
    pg.evaluate("YWBW.selectFilm('trix400')")

    # ── 2) 촬영 19종 ────────────────────────────────
    t0 = time.time()
    for fid, name, kind in films:
        n0 = pg.evaluate("YWBW.getRoll().length")
        pg.evaluate("id=>YWBW.selectFilm(id)", fid)
        pg.evaluate("YWBW.capture()")
        pg.wait_for_function(f"YWBW.getRoll().length>={n0+1}", timeout=60000)
        pg.wait_for_timeout(120)
        rec = pg.evaluate("YWBW.getRoll()[0]")
        st = pg.evaluate("id=>YWBW.rollStat(id)", rec["id"])
        R["films"][fid]["capture"] = {"filmId": rec["filmId"], "ok": rec["filmId"] == fid,
                                      "w": rec["w"], "h": rec["h"], "bytes": rec["bytes"],
                                      "mean": st and st["mean"], "sat": st and st["sat"], "from": rec["from"]}
    R["checks"]["captures"] = {"seconds": round(time.time() - t0, 1),
                               "allSaved": all(R["films"][f[0]]["capture"]["ok"] for f in films),
                               "count": pg.evaluate("YWBW.getRoll().length")}
    pg.screenshot(path=OUT + "/v3-04-roll19.png")

    # ── 3) 현상실 19종 (사진 불러오기 → 현상) ────────
    pg.evaluate("YWBW.openSheet('sheetDevelop')")
    pg.wait_for_timeout(400)
    pg.set_input_files("#fileInput", ROOT + "/yongwoo-bwcam/test/sample-portrait.jpg")
    pg.wait_for_timeout(1200)
    R["checks"]["devLoad"] = pg.evaluate("()=>document.getElementById('devEmpty').hidden")
    dev = {}
    for fid, name, kind in films[:19]:
        pg.evaluate("id=>YWBW.selectFilm(id)", fid)
        pg.wait_for_timeout(300)
        n0 = pg.evaluate("YWBW.getRoll().length")
        pg.evaluate("YWBW.applyDevelop()")
        try:
            pg.wait_for_function(f"YWBW.getRoll().length>={n0+1}", timeout=90000)
        except Exception as e:
            dev[fid] = {"ok": False, "err": str(e)[:80]}
            continue
        pg.wait_for_timeout(120)
        rec = pg.evaluate("YWBW.getRoll()[0]")
        st = pg.evaluate("id=>YWBW.rollStat(id)", rec["id"])
        dev[fid] = {"ok": rec["filmId"] == fid, "source": rec["source"], "w": rec["w"], "h": rec["h"],
                    "mean": st and st["mean"], "sat": st and st["sat"]}
        # 뷰어를 닫고 다음 사진을 위해 유지
        pg.evaluate("()=>{const v=document.getElementById('viewer'); if(!v.hidden){document.getElementById('vwClose').click();}}")
        pg.wait_for_timeout(250)
        if pg.evaluate("()=>document.getElementById('sheetDevelop').hidden"):
            pg.evaluate("YWBW.openSheet('sheetDevelop')")
            pg.wait_for_timeout(200)
    R["checks"]["develop"] = {
        "allOk": all(v.get("ok") for v in dev.values()),
        "count": len(dev),
        "failures": [k for k, v in dev.items() if not v.get("ok")],
    }
    for fid in dev:
        R["films"][fid]["develop"] = dev[fid]
    pg.screenshot(path=OUT + "/v3-05-develop.png")

    # ── 4) 레이아웃 ─────────────────────────────────
    pg.evaluate("()=>{const v=document.getElementById('viewer'); if(!v.hidden)document.getElementById('vwClose').click();}")
    pg.evaluate("()=>{document.querySelectorAll('.sheet:not([hidden])').forEach(s=>YWBW.closeSheet(s.id));}")
    pg.wait_for_timeout(400)
    R["checks"]["layout"] = pg.evaluate("""()=>{
      const sel=['#dkIso','#dkWb','#dkZoom','#btnShutter','#btnSwap','#btnRollThumb','.quick','.filmstrip','.deck-meta'];
      const rects={}; let minH=999, overlaps=[];
      for(const s of sel){const e=document.querySelector(s); const r=e.getBoundingClientRect();
        rects[s]={x:Math.round(r.left),y:Math.round(r.top),w:Math.round(r.width),h:Math.round(r.height)};
        if(r.height+0.5 < minH) minH=Math.round(r.height);
        if(r.width<30||r.height<30) overlaps.push('small:'+s);
        if(r.left<0||r.right>window.innerWidth+0.5) overlaps.push('outside:'+s);
      }
      // 컨트롤 사이 겹침 검사
      const keys=Object.keys(rects);
      for(let i=0;i<keys.length;i++)for(let j=i+1;j<keys.length;j++){
        const a=rects[keys[i]], b=rects[keys[j]];
        const ox=Math.min(a.x+a.w,b.x+b.w)-Math.max(a.x,b.x);
        const oy=Math.min(a.y+a.h,b.y+b.h)-Math.max(a.y,b.y);
        if(ox>2&&oy>2) overlaps.push(keys[i]+'x'+keys[j]);
      }
      return {rects, minControlHeight:minH, overlaps,
        hOverflow: document.documentElement.scrollWidth-document.documentElement.clientWidth,
        vOverflow: document.documentElement.scrollHeight-document.documentElement.clientHeight};
    }""")
    # 옵션 패널을 열었을 때도 넘침/겹침 없는지
    pg.click("#dkWb")
    pg.wait_for_timeout(400)
    R["checks"]["layoutWbOpen"] = pg.evaluate("""()=>{
      const o=document.getElementById('dkOpt').getBoundingClientRect();
      const f=document.getElementById('vfFrame').getBoundingClientRect();
      return {hOverflow: document.documentElement.scrollWidth-document.documentElement.clientWidth,
              panelInsideVf: o.left>=0 && o.right<=window.innerWidth+0.5,
              panelCoversPreview: Math.round(Math.max(0, f.bottom-o.top))};
    }""")
    pg.screenshot(path=OUT + "/v3-06-wb-open.png")
    pg.click("#dkWb")

    # PC 레이아웃
    ctx2 = b.new_context(viewport={"width": 1280, "height": 800}, permissions=["camera"], service_workers="block")
    p2 = ctx2.new_page()
    perrs = []
    p2.on("pageerror", lambda e: perrs.append(str(e)))
    p2.on("console", lambda m: perrs.append("console:" + m.text) if m.type == "error" else None)
    p2.goto(BASE)
    p2.wait_for_timeout(2600)
    R["checks"]["pc"] = {"hOverflow": p2.evaluate("document.documentElement.scrollWidth-document.documentElement.clientWidth"),
                         "errors": perrs, "chips": p2.evaluate("document.querySelectorAll('#libDesktop .fcard').length")}
    p2.screenshot(path=OUT + "/v3-07-pc.png")
    ctx2.close()

    R["checks"]["errors"] = errs
    ctx.close()
    b.close()

with open(OUT + "/verify-v110-filters.json", "w") as f:
    json.dump(R, f, ensure_ascii=False, indent=2)
print(json.dumps({k: R["checks"][k] for k in R["checks"]}, ensure_ascii=False, indent=1)[:4000])
print("films:", {k: {kk: vv for kk, vv in v.items()} for k, v in list(R["films"].items())[:2]})
