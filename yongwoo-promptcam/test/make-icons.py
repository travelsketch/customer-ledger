"""YW프롬프트카메라 아이콘 PNG 만들기 — icon.svg 에서 192/512/maskable 렌더."""
import os
_DEPS = "/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")
from playwright.sync_api import sync_playwright
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SVG = os.path.join(APP, "icon.svg")


def render(page, html, out, size=512):
    page.set_viewport_size({"width": size, "height": size})
    page.set_content(html)
    page.wait_for_timeout(150)
    page.screenshot(path=out, omit_background=True)


def main():
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 512, "height": 512})
        # 보통 아이콘 : 둥근 모서리 바깥은 투명
        pg.goto("file://" + SVG)
        pg.wait_for_timeout(250)
        pg.screenshot(path=os.path.join(APP, "icon-512.png"), omit_background=True)

        # maskable : 꽉 찬 배경 + 안전 영역(78%)
        b.close()

    big = Image.open(os.path.join(APP, "icon-512.png")).convert("RGBA")
    big.resize((192, 192), Image.LANCZOS).save(os.path.join(APP, "icon-192.png"))
    # maskable : 안전 영역(80%) 안에 아이콘, 바탕은 꽉 차게
    mask = Image.new("RGB", (512, 512), "#0d0f14")
    inner = big.resize((400, 400), Image.LANCZOS)
    mask.paste(inner, (56, 56), inner)
    mask.save(os.path.join(APP, "icon-512-maskable.png"))
    for f in ("icon-192.png", "icon-512.png", "icon-512-maskable.png"):
        im = Image.open(os.path.join(APP, f))
        print(f, im.size, im.mode, os.path.getsize(os.path.join(APP, f)))


if __name__ == "__main__":
    main()
