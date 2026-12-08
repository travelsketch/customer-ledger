"""YW고스톱 앱 아이콘 생성 (icon.svg 도안 → icon-192 / icon-512 / icon-512-maskable PNG).

도안: 짙은 초록(고스톱 판) 바탕 + 금테 + 부채처럼 겹친 화투 세 장,
앞장은 3월 벚꽃 광(붉은 해 + 분홍 꽃 + 금색 광채).
갤럭시 홈 화면에서 한눈에 띄도록 큰 면적의 흰 패와 붉은 원으로 그립니다.

실행: python3 yongwoo-gostop/test/make-icons.py
"""
import os
import re
from pathlib import Path

_DEPS = "/workspace/work/sysroot/usr/lib/x86_64-linux-gnu:/workspace/work/sysroot/lib/x86_64-linux-gnu"
if os.path.isdir(_DEPS.split(":")[0]):
    os.environ["LD_LIBRARY_PATH"] = _DEPS + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else "")

from playwright.sync_api import sync_playwright  # noqa: E402

APP = Path(__file__).resolve().parents[1]
SRC = APP / "icon.svg"


def svg_text() -> str:
    return SRC.read_text(encoding="utf-8")


def maskable_svg(text: str) -> str:
    """Maskable: 바탕을 화면 끝까지 채우고, 그림은 가운데 84% 안전영역에 넣는다."""
    head, body = text.split("</defs>", 1)
    body = body.replace("</svg>", "")
    # 둥근 모서리 바탕 → 화면 전체 바탕
    body = body.replace(
        '<rect width="512" height="512" rx="104" fill="url(#bg)"/>',
        '<rect x="-120" y="-120" width="752" height="752" fill="url(#bg)"/>',
    )
    body = body.replace(
        '<rect width="512" height="512" rx="104" fill="url(#glow)"/>',
        '<rect x="-120" y="-120" width="752" height="752" fill="url(#glow)"/>',
    )
    # 안쪽 금테는 마스크에서 잘리므로 뺀다
    body = re.sub(r'\s*<rect x="16" y="16"[^/]*/>', "", body)
    return (
        head
        + "</defs>\n"
        + '<g transform="translate(256 256) scale(0.84) translate(-256 -256)">'
        + body
        + "</g>\n</svg>\n"
    )


def render(svg: str, size: int, out: Path, scale: int = 1):
    markup = svg.replace('width="512" height="512"', f'width="{size}" height="{size}"', 1)
    html = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<style>html,body{margin:0;padding:0;background:transparent}"
        "svg{display:block;width:100%;height:100%}</style></head><body>"
        + markup
        + "</body></html>"
    )
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": size, "height": size},
                                device_scale_factor=scale)
        page.set_content(html)
        page.wait_for_timeout(150)
        page.screenshot(path=str(out), omit_background=True,
                        clip={"x": 0, "y": 0, "width": size, "height": size})
        browser.close()
    print("wrote", out)


def main():
    base = svg_text()
    render(base, 512, APP / "icon-512.png")
    render(base, 192, APP / "icon-192.png")
    render(maskable_svg(base), 512, APP / "icon-512-maskable.png")


if __name__ == "__main__":
    main()
