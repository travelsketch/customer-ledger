"""용우 이동경로 아이콘 만들기 — 걸은 길(금색 선)과 출발·도착 핀.
실행: python3 apps/yongwoo-route/test/make-icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
S = 512
TOP = (20, 155, 142)      # #149b8e
BOT = (10, 90, 83)        # #0a5a53
GOLD = (255, 201, 60)
GREEN = (11, 122, 75)
RED = (179, 38, 30)
WHITE = (255, 255, 255)

ROUTE = [(118, 372), (156, 318), (198, 362), (250, 328), (300, 268), (350, 210), (396, 168)]


def gradient(size):
    img = Image.new("RGB", (size, size), TOP)
    px = img.load()
    for y in range(size):
        t = y / max(1, size - 1)
        c = tuple(int(TOP[i] + (BOT[i] - TOP[i]) * t) for i in range(3))
        for x in range(size):
            px[x, y] = c
    return img


def rounded_mask(size, radius):
    m = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return m


def draw_glyph(d, scale=1.0):
    def P(p):
        return ((p[0] - 256) * scale + 256, (p[1] - 256) * scale + 256)

    pts = [P(p) for p in ROUTE]
    # 은은한 격자
    step = 106
    for v in range(-1, 6):
        x = 256 + (v * step - 256) * scale
        y = 256 + (v * step - 256) * scale
        if 0 <= x <= S:
            d.line([(x, 0), (x, S)], fill=(255, 255, 255, 40), width=max(1, int(3 * scale)))
        if 0 <= y <= S:
            d.line([(0, y), (S, y)], fill=(255, 255, 255, 40), width=max(1, int(3 * scale)))
    # 길 — 흰 테두리 + 금색
    d.line(pts, fill=WHITE, width=int(30 * scale), joint="curve")
    d.line(pts, fill=GOLD, width=int(14 * scale), joint="curve")
    # 출발 (흰 원 + 초록 중심)
    c = P(ROUTE[0])
    r = 36 * scale
    d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=WHITE)
    r2 = 19 * scale
    d.ellipse([c[0] - r2, c[1] - r2, c[0] + r2, c[1] + r2], fill=GREEN)
    # 도착 핀 (흰 물방울 + 빨간 중심)
    cx, cy = P(ROUTE[-1])
    pr = 62 * scale
    d.ellipse([cx - pr, cy - pr, cx + pr, cy + pr], fill=WHITE)
    d.polygon([(cx - pr * 0.62, cy + pr * 0.55), (cx + pr * 0.62, cy + pr * 0.55), (cx, cy + pr * 1.75)], fill=WHITE)
    pr2 = 26 * scale
    d.ellipse([cx - pr2, cy - pr2, cx + pr2, cy + pr2], fill=RED)


def make(size, maskable=False):
    base = gradient(S)
    d = ImageDraw.Draw(base)
    if maskable:
        draw_glyph(d, scale=0.62)
        return base.resize((size, size), Image.LANCZOS)
    draw_glyph(d, scale=0.88)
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
