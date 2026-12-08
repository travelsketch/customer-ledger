"""YW 카메라 3종 촬영 가이드(3×3 격자·수직수평선) 검증 — 로컬·실서버 공통 실행기.

  python3 test/camera-guides-test.py                 # 세 앱 모두 (로컬 저장소)
  python3 test/camera-guides-test.py bwcam           # 하나만
  YW_BASE=https://travelsketch.github.io/customer-ledger YW_TAG=live \
      python3 test/camera-guides-test.py             # 실서버
결과: artifacts/yw-cam-guides/*.png, report-local.json / report-live.json
"""
import os, json, sys
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")
import functools, threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

ROOT = os.environ.get("YW_ROOT", "/workspace/work/promptcam-repo")
BASE = os.environ.get("YW_BASE", "")          # 비우면 로컬 서버
PORT = int(os.environ.get("YW_PORT", "8891"))
Y4M = os.environ.get("YW_Y4M", "/workspace/artifacts/yw-cam-guides/scene.y4m")
OUT = "/workspace/artifacts/yw-cam-guides"
TAG = os.environ.get("YW_TAG", "local")
os.makedirs(OUT, exist_ok=True)

ARGS = [
    "--use-fake-device-for-media-stream",
    "--use-fake-ui-for-media-stream",
    f"--use-file-for-fake-video-capture={Y4M}",
    "--autoplay-policy=no-user-gesture-required",
]

report = {"base": BASE or "(local)", "checks": []}


def check(name, ok, detail=""):
    report["checks"].append({"name": name, "ok": bool(ok), "detail": str(detail)[:500]})
    print(("PASS " if ok else "FAIL ") + name + (" — " + str(detail)[:230] if detail else ""))


if not BASE:
    class Q(SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Q, directory=ROOT))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    BASE = f"http://127.0.0.1:{PORT}"

# 저장된 사진(원본)에서 3분할·중앙 위치의 세로/가로 밝기 단면을 재는 페이지 함수
PROFILE_JS = """
async ([dbName, storeName, metaStore, field]) => {
  const all = (name) => new Promise((res, rej) => {
    const r = indexedDB.open(dbName);
    r.onerror = () => rej(r.error);
    r.onsuccess = () => {
      const db = r.result;
      if (!db.objectStoreNames.contains(name)) return res([]);
      const g = db.transaction(name, 'readonly').objectStore(name).getAll();
      g.onerror = () => rej(g.error);
      g.onsuccess = () => res(g.result || []);
    };
  });
  const rowsMeta = await all(metaStore);
  rowsMeta.sort((a, b) => (b.createdAt || 0) - (a.createdAt || 0));
  const newest = rowsMeta[0];
  let blob = null;
  if (storeName === metaStore) {
    blob = newest ? newest[field] : null;
  } else if (newest) {
    const files = await all(storeName);
    const hit = files.find(x => x.id === newest.id);
    blob = hit ? hit[field] : null;
  }
  if (!blob) return null;
  const img = new Image();
  img.src = URL.createObjectURL(blob);
  await img.decode();
  const W = 320, H = Math.max(1, Math.round(320 * img.height / img.width));
  const cv = document.createElement('canvas');
  cv.width = W; cv.height = H;
  const ctx = cv.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(img, 0, 0, W, H);
  const d = ctx.getImageData(0, 0, W, H).data;
  const cols = new Array(W).fill(0), rows = new Array(H).fill(0);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const i = (y * W + x) * 4;
    const v = (d[i] + d[i + 1] + d[i + 2]) / 3;
    cols[x] += v / H; rows[y] += v / W;
  }
  const spike = (arr, at) => {
    const n = arr.length, c = Math.round(at * n);
    const near = [];
    for (let k = -10; k <= 10; k++) {
      const idx = c + k;
      if (k === 0 || Math.abs(k) < 2 || idx < 0 || idx >= n) continue;
      near.push(arr[idx]);
    }
    near.sort((a, b) => a - b);
    const med = near[Math.floor(near.length / 2)];
    return { at: +at.toFixed(3), line: +arr[c].toFixed(2), base: +med.toFixed(2), diff: +(arr[c] - med).toFixed(2) };
  };
  return {
    w: W, h: H, mean: +(cols.reduce((a, b) => a + b, 0) / W).toFixed(2),
    cols: [spike(cols, 1 / 3), spike(cols, 2 / 3), spike(cols, 0.5)],
    rows: [spike(rows, 1 / 3), spike(rows, 2 / 3), spike(rows, 0.5)]
  };
}
"""

APPS = {
    "bwcam": {
        "path": "/yongwoo-bwcam/",
        "title": "YW모노카메라",
        "ready": "window.YWBW && YWBW.ready()",
        "state": "(() => ({g: YWBW.state.grid, l: YWBW.state.level}))()",
        "grid_off": "document.getElementById('qGrid').click()",
        "grid_on": "document.getElementById('qGrid').click()",
        "grid_btn": "#qGrid", "level_btn": "#qLevel",
        "lvl_off": "document.querySelector('#qLevel').click()",
        "lvl_on": "document.querySelector('#qLevel').click()",
        "grid_sel": "#ywg .ywg-grid", "lvl_sel": "#ywg .ywg-lvl",
        "shot": "YWBW.capture()",
        "count": "YWBW.getRoll().length",
        "db": ["ywMonoCamera", "files", "roll", "orig"],
    },
    "landcam": {
        "path": "/yongwoo-landcam/",
        "title": "YW풍경카메라",
        "ready": "window.YWLC && YWLC.ready()",
        "start": "#btnStart",
        "state": "(() => ({g: YWLC.state.grid, l: YWLC.state.level}))()",
        "grid_off": "YWLC.setPro('grid','off')",
        "grid_on": "YWLC.setPro('grid','third')",
        "grid_btn": "#pbtnGrid", "level_btn": "#pbtnLevel",
        "lvl_off": "document.querySelector('#pbtnLevel').click()",
        "lvl_on": "document.querySelector('#pbtnLevel').click()",
        "grid_sel": "#grid", "lvl_sel": "#level .ywg-lvl",
        "shot": "YWLC.capture()",
        "count": "YWLC.galleryCount()",
        "db": ["ywLandCam", "files", "roll", "orig"],
    },
    "promptcam": {
        "path": "/yongwoo-promptcam/",
        "title": "YW프롬프트카메라",
        "ready": "window.YWPC_APP && YWPC_APP.guides()",
        "state": "(() => ({g: YWPC_APP.state.grid, l: YWPC_APP.state.level}))()",
        "grid_off": "document.getElementById('btnGrid').click()",
        "grid_on": "document.getElementById('btnGrid').click()",
        "grid_btn": "#btnGrid", "level_btn": "#btnLevel",
        "lvl_off": "document.querySelector('#btnLevel').click()",
        "lvl_on": "document.querySelector('#btnLevel').click()",
        "grid_sel": "#ywg .ywg-grid", "lvl_sel": "#ywg .ywg-lvl",
        "shot": "document.getElementById('btnShutter').click()",
        "count": "Number(document.getElementById('libCount').textContent || 0)",
        "db": ["ywPromptCam", "shots", "shots", "orig"],
    },
}


def opacity(pg, sel):
    return pg.evaluate("s => { const e = document.querySelector(s); return e ? +getComputedStyle(e).opacity : -1 }", sel)


def run(p, name, cfg):
    b = p.chromium.launch(args=ARGS)
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                        permissions=["camera"], is_mobile=True, has_touch=True,
                        service_workers="block")
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    pg.on("console", lambda m: errs.append("console: " + m.text) if m.type == "error" else None)
    url = BASE + cfg["path"]
    pg.goto(url, wait_until="load")
    pg.wait_for_timeout(2600)
    if cfg.get("start"):
        try:
            pg.click(cfg["start"], timeout=4000)
        except Exception:
            pass
        pg.wait_for_timeout(2200)

    check(f"{name}: 제목", pg.title() == cfg["title"], pg.title())
    check(f"{name}: 카메라 준비", bool(pg.evaluate(cfg["ready"])), "")
    pg.screenshot(path=f"{OUT}/{name}-{TAG}-01-mobile.png")

    # 기본값 — 격자·수직수평선 모두 켜짐
    root = pg.evaluate(cfg["state"])
    ok_grid = root["g"] not in (False, "off", 0, "", None)
    check(f"{name}: 가이드 기본 ON", bool(root) and ok_grid and bool(root["l"]), root)
    check(f"{name}: 격자 표시", opacity(pg, cfg["grid_sel"]) > 0.9, opacity(pg, cfg["grid_sel"]))
    check(f"{name}: 수직수평선 표시", opacity(pg, cfg["lvl_sel"]) > 0.9, opacity(pg, cfg["lvl_sel"]))
    lines = pg.evaluate("""() => {
      const h = document.querySelector('.ywg-lvl .ywg-h'), v = document.querySelector('.ywg-lvl .ywg-v');
      const c = document.querySelector('.ywg-cross');
      const r = e => e ? e.getBoundingClientRect() : null;
      return {h: r(h), v: r(v), cross: r(c)};
    }""")
    check(f"{name}: 수평선·수직선 모두 렌더",
          bool(lines["h"] and lines["v"] and lines["cross"]) and lines["h"]["width"] > 100 and lines["v"]["height"] > 100,
          {k: (round(v["width"]), round(v["height"])) for k, v in lines.items() if v})

    # 센서 흉내 — 맞춤 / 기울어짐
    pg.evaluate("() => YWGuides.simulate(0.4)")
    pg.wait_for_timeout(250)
    okc = pg.evaluate("() => { const r = document.getElementById('ywg') || document.getElementById('level'); const rd = document.querySelector('.ywg-rd'); return {ok: r.classList.contains('ok'), rd: rd.textContent, col: getComputedStyle(document.querySelector('.ywg-lvl .ywg-h')).backgroundColor} }")
    check(f"{name}: 수평 맞춤 → 초록 강조", okc["ok"] and okc["rd"] == "수평 · 수직 맞춤", okc)
    pg.screenshot(path=f"{OUT}/{name}-{TAG}-02-level-ok.png")

    pg.evaluate("() => YWGuides.simulate(7.5)")
    pg.wait_for_timeout(250)
    tilt = pg.evaluate("() => { const r = document.getElementById('ywg') || document.getElementById('level'); const rd = document.querySelector('.ywg-rd'); return {ok: r.classList.contains('ok'), rd: rd.textContent, rot: getComputedStyle(document.querySelector('.ywg-lvl')).transform} }")
    check(f"{name}: 기울기 표시·회전", (not tilt["ok"]) and "7.5" in tilt["rd"] and "matrix" in tilt["rot"], tilt)
    pg.screenshot(path=f"{OUT}/{name}-{TAG}-03-level-tilt.png")
    pg.evaluate("() => YWGuides.simulate(0)")

    # 토글 동작
    pg.evaluate(cfg["grid_off"])
    pg.wait_for_timeout(450)
    g_off, l_on = opacity(pg, cfg["grid_sel"]), opacity(pg, cfg["lvl_sel"])
    check(f"{name}: 격자 토글 OFF", g_off < 0.05 and l_on > 0.9, {"grid": g_off, "level": l_on})
    pg.evaluate(cfg["grid_on"])
    pg.wait_for_timeout(400)
    pg.click(cfg["level_btn"])
    pg.wait_for_timeout(400)
    l_off, g_back = opacity(pg, cfg["lvl_sel"]), opacity(pg, cfg["grid_sel"])
    c_off = pg.evaluate("() => { const c = document.querySelector('.ywg-cross'); return c ? +getComputedStyle(c).opacity : -1 }")
    check(f"{name}: 수평계 토글 OFF", l_off < 0.05 and g_back > 0.9 and c_off < 0.05,
          {"grid": g_back, "level": l_off, "cross": c_off})
    pg.screenshot(path=f"{OUT}/{name}-{TAG}-04-guides-off.png")
    pg.click(cfg["level_btn"])
    pg.wait_for_timeout(350)
    check(f"{name}: 다시 켜짐", opacity(pg, cfg["lvl_sel"]) > 0.9, opacity(pg, cfg["lvl_sel"]))

    # 촬영 — 가이드가 사진에 찍히지 않는지 (가이드 ON/OFF 원본 픽셀 단면 비교)
    if cfg["shot"]:
        def snap():
            before = pg.evaluate(cfg["count"])
            pg.evaluate(cfg["shot"])
            pg.wait_for_function(f"{cfg['count']} > {before}", timeout=45000)
            pg.wait_for_timeout(900)
            return pg.evaluate(PROFILE_JS, cfg["db"])
        on_prof = snap()
        pg.evaluate(cfg["grid_off"]); pg.evaluate(cfg["lvl_off"])
        pg.wait_for_timeout(500)
        off_prof = snap()
        pg.evaluate(cfg["grid_on"]); pg.evaluate(cfg["lvl_on"])
        pg.wait_for_timeout(400)
        check(f"{name}: 촬영 저장", bool(on_prof and off_prof), {"on": bool(on_prof), "off": bool(off_prof)})
        if on_prof and off_prof:
            a_all = on_prof["cols"] + on_prof["rows"]
            b_all = off_prof["cols"] + off_prof["rows"]
            delta = max(abs(a["diff"] - b["diff"]) for a, b in zip(a_all, b_all))
            dmean = abs(on_prof["mean"] - off_prof["mean"])
            check(f"{name}: 사진에 격자·수평선 안 찍힘", delta < 2.0 and dmean < 2.0,
                  {"profileDelta": round(delta, 2), "meanDiff": round(dmean, 2), "on": a_all, "off": b_all})

    ov = pg.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    check(f"{name}: 가로 넘침 0px", ov[0] <= ov[1], ov)
    check(f"{name}: 오류 0건", len(errs) == 0, errs[:4])
    pg.screenshot(path=f"{OUT}/{name}-{TAG}-05-final.png")
    ctx.close()
    b.close()


with sync_playwright() as p:
    only = sys.argv[1:] or list(APPS)
    for name in only:
        run(p, name, APPS[name])

report["ok"] = all(c["ok"] for c in report["checks"])
with open(f"{OUT}/report-{TAG}.json", "w") as f:
    json.dump(report, f, ensure_ascii=False, indent=1)
print(f"\n=== {sum(1 for c in report['checks'] if c['ok'])}/{len(report['checks'])} 통과")
raise SystemExit(0 if report["ok"] else 1)
