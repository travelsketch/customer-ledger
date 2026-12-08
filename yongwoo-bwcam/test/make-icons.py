from playwright.sync_api import sync_playwright
import pathlib
root = pathlib.Path('/workspace/work/bwcam-repo/yongwoo-bwcam')
svg_raw = (root / 'icon.svg').read_text()


def page_html(size, maskable):
    svg = svg_raw.replace('width="512" height="512"', f'width="{size}" height="{size}" style="display:block"', 1)
    if maskable:
        inner_size = int(size*0.78)
        svg = svg_raw.replace('width="512" height="512"', f'width="{inner_size}" height="{inner_size}" style="display:block"', 1)
        inner = svg
        return f'<!doctype html><html><body style="margin:0;width:{size}px;height:{size}px;background:#141416;display:flex;align-items:center;justify-content:center;overflow:hidden">{inner}</body></html>'
    return f'<!doctype html><html><body style="margin:0;width:{size}px;height:{size}px;background:transparent;overflow:hidden">{svg}</body></html>'


with sync_playwright() as p:
    b = p.chromium.launch()
    for size, name, mask in [(192, 'icon-192.png', False), (512, 'icon-512.png', False), (512, 'icon-512-maskable.png', True)]:
        pg = b.new_page(viewport={'width': size, 'height': size}, device_scale_factor=1)
        pg.set_content(page_html(size, mask))
        pg.screenshot(path=str(root / name), omit_background=not mask, clip={'x': 0, 'y': 0, 'width': size, 'height': size})
        pg.close()
    b.close()
print('ok')
