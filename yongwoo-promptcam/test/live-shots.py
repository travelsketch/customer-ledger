"""실서버 화면 갤러리 — 모바일·PC 에서 실제 사진으로 결과를 만들어 저장합니다."""
import os
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

from playwright.sync_api import sync_playwright

URL = "https://travelsketch.github.io/customer-ledger/yongwoo-promptcam/"
OUT = "/workspace/artifacts/yw-promptcam"
HERE = os.path.dirname(os.path.abspath(__file__))
PHOTO = os.path.join(HERE, "sample-landscape.jpg")
os.makedirs(OUT, exist_ok=True)

with sync_playwright() as p:
    b = p.chromium.launch()
    for name, vp, dpr in [("mobile", {"width": 390, "height": 844}, 2), ("pc", {"width": 1280, "height": 800}, 1)]:
        ctx = b.new_context(viewport=vp, device_scale_factor=dpr, is_mobile=(name == "mobile"),
                            has_touch=(name == "mobile"), service_workers="allow")
        pg = ctx.new_page()
        pg.goto(URL, wait_until="networkidle")
        pg.wait_for_function("window.YWPC_APP", timeout=20000)
        pg.wait_for_timeout(900)
        pg.screenshot(path=f"{OUT}/live-{name}-home.png")
        pg.set_input_files("#fileInput", PHOTO)
        pg.wait_for_selector("#viewer:not([hidden])", timeout=60000)
        pg.wait_for_timeout(900)
        pg.screenshot(path=f"{OUT}/live-{name}-photo.png")
        ctx.close()
    # 프리셋 8종 견본 (실서버 번들 엔진)
    ctx = b.new_context(viewport={"width": 390, "height": 844})
    pg = ctx.new_page()
    pg.goto(URL, wait_until="networkidle")
    pg.wait_for_function("window.YWPC_APP", timeout=20000)
    data = pg.evaluate("""async () => {
      const img = new Image(); img.src = 'test/sample-landscape.jpg'; await img.decode();
      const c = document.createElement('canvas'); c.width = img.naturalWidth; c.height = img.naturalHeight;
      c.getContext('2d').drawImage(img, 0, 0);
      const out = {};
      for (const p of YWPC.presets) {
        const cv = YWPC_ENGINE.render(c, {style: p.style, flags: {}, phrase: '', seed: 4321, maxEdge: 900});
        out[p.id] = cv.toDataURL('image/jpeg', 0.86);
      }
      return out;
    }""")
    import base64
    from PIL import Image
    tiles = []
    for k, v in data.items():
        f = f"{OUT}/preset-{k}.jpg"
        open(f, "wb").write(base64.b64decode(v.split(",")[1]))
        tiles.append(Image.open(f))
    w, h = tiles[0].size
    sheet = Image.new("RGB", (w * 4, h * 2), "#111")
    for i, im in enumerate(tiles):
        sheet.paste(im, ((i % 4) * w, (i // 4) * h))
    sheet.save(f"{OUT}/presets-8.jpg", quality=86)
    ctx.close()
    b.close()
print("saved", OUT)
