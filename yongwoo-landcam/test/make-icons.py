"""YW풍경카메라 아이콘 PNG(192·512·maskable)을 icon.svg에서 만듭니다."""
import os
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SVG = open(os.path.join(APP, "icon.svg"), encoding="utf-8").read()


def svg_at(size):
    return SVG.replace('width="512" height="512"', 'width="%d" height="%d"' % (size, size), 1)


def main():
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 700, "height": 700}, device_scale_factor=1)

        for size in (192, 512):
            pg.set_content(
                "<body style='margin:0;background:transparent;width:%dpx;height:%dpx'>%s</body>"
                % (size, size, svg_at(size)),
                wait_until="load")
            pg.wait_for_timeout(250)
            pg.screenshot(path=os.path.join(APP, "icon-%d.png" % size),
                          clip={"x": 0, "y": 0, "width": size, "height": size},
                          omit_background=True)
            print("icon-%d.png" % size)

        pg.set_content(
            "<body style='margin:0;background:#0B1220;width:512px;height:512px;display:flex;"
            "align-items:center;justify-content:center'>%s</body>" % svg_at(410),
            wait_until="load")
        pg.wait_for_timeout(250)
        pg.screenshot(path=os.path.join(APP, "icon-512-maskable.png"),
                      clip={"x": 0, "y": 0, "width": 512, "height": 512})
        print("icon-512-maskable.png")
        b.close()


if __name__ == "__main__":
    main()
