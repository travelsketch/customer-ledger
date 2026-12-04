"""YW 전송함 아이콘 만들기 — 폰 화면과 PC 화면 사이를 오가는 사진.
실행: python3 apps/yongwoo-transfer/test/make-icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
S = 512
BLUE_TOP = (46, 96, 232)
BLUE_BOT = (22, 57, 158)
GOLD = (255, 201, 60)


def gradient(size):
    img = Image.new("RGB", (size, size), BLUE_TOP)
    px = img.load()
    for y in range(size):
        t = y / max(1, size - 1)
        r = int(BLUE_TOP[0] + (BLUE_BOT[0] - BLUE_TOP[0]) * t)
        g = int(BLUE_TOP[1] + (BLUE_BOT[1] - BLUE_TOP[1]) * t)
        b = int(BLUE_TOP[2] + (BLUE_BOT[2] - BLUE_TOP[2]) * t)
        for x in range(size):
            px[x, y] = (r, g, b)
    return img


def rounded_mask(size, radius):
    m = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return m


def draw_glyph(d, scale=1.0, dy=0, inset=0):
    """512 기준 좌표로 그리되 scale/inset 으로 안전영역을 맞춘다."""
    def X(v):
        return (v - 256) * scale + 256 + inset

    def Y(v):
        return (v - 256) * scale + 256 + dy + inset

    def box(x0, y0, x1, y1, r, fill, outline=None, width=0):
        d.rounded_rectangle([X(x0), Y(y0), X(x1), Y(y1)], radius=r * scale, fill=fill, outline=outline, width=int(width * scale))

    # 휴대폰 (왼쪽)
    box(78, 120, 210, 392, 26, None, (255, 255, 255), 20)
    box(98, 158, 190, 342, 10, (255, 255, 255))
    # 휴대폰 안의 사진 (산과 해)
    d.ellipse([X(120) , Y(182), X(146), Y(208)], fill=(46, 96, 232))
    d.polygon([(X(104), Y(300)), (X(146), Y(238)), (X(184), Y(300))], fill=(46, 96, 232))
    # 휴대폰 스피커
    box(128, 136, 160, 144, 4, (255, 255, 255))

    # PC 모니터 (오른쪽)
    box(262, 136, 442, 320, 16, None, (255, 255, 255), 20)
    box(284, 158, 420, 296, 8, (255, 255, 255))
    # 모니터 받침
    box(316, 320, 388, 340, 6, (255, 255, 255))
    box(290, 340, 414, 356, 8, (255, 255, 255))
    # PC 화면 속 사진 표시 (파란 사각)
    box(316, 196, 388, 258, 8, (46, 96, 232))

    # 가운데 화살표 (금색)
    d.rounded_rectangle([X(196), Y(250), X(268), Y(276)], radius=13 * scale, fill=GOLD)
    d.polygon([(X(258), Y(236)), (X(292), Y(263)), (X(258), Y(290))], fill=GOLD)


def make(size, maskable=False):
    base = gradient(S)
    d = ImageDraw.Draw(base)
    if maskable:
        draw_glyph(d, scale=0.62, dy=0, inset=0)
    else:
        draw_glyph(d, scale=0.86, dy=0, inset=0)
    if maskable:
        return base.resize((size, size), Image.LANCZOS)
    mask = rounded_mask(S, 112)
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    out.paste(base, (0, 0), mask)
    return out.resize((size, size), Image.LANCZOS)


def main():
    make(192).save(ROOT / "icon-192.png")
    make(512).save(ROOT / "icon-512.png")
    make(512, maskable=True).save(ROOT / "icon-512-maskable.png")
    print("saved icons to", ROOT)


if __name__ == "__main__":
    main()
