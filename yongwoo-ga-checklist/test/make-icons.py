#!/usr/bin/env python3
"""GA 업무 체크리스트 아이콘 — 보라→핑크 그라데이션 바탕 위 흰 클립보드와 체크.
실행: python3 apps/yongwoo-ga-checklist/test/make-icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
S = 512
SS = 4
PURPLE = (124, 58, 237)     # #7C3AED
PURPLE_D = (109, 40, 217)   # #6D28D9
PINK = (236, 72, 153)       # #EC4899
WHITE = (255, 255, 255)
LINE = (228, 214, 246)
FAINT = (203, 185, 229)


def gradient(size, a, b):
    img = Image.new("RGB", (size, size), a)
    px = img.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * (size - 1))
            px[x, y] = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
    return img


def draw_glyph(img, scale=1.0):
    size = img.size[0]
    d = ImageDraw.Draw(img)

    def P(px, py):
        cx = cy = size / 2
        return ((px * size - cx) * scale + cx, (py * size - cy) * scale + cy)

    def box(x0, y0, x1, y1):
        a, b = P(x0, y0), P(x1, y1)
        return [a[0], a[1], b[0], b[1]]

    # 클립보드 본체
    body = box(0.190, 0.150, 0.810, 0.870)
    d.rounded_rectangle(body, radius=int((body[2] - body[0]) * 0.17), fill=WHITE)

    # 위쪽 집게 (그라데이션 조각)
    clip = box(0.385, 0.085, 0.615, 0.225)
    cg = Image.new("RGB", (int(clip[2] - clip[0]), int(clip[3] - clip[1])))
    px = cg.load()
    for yy in range(cg.size[1]):
        for xx in range(cg.size[0]):
            t = (xx / max(1, cg.size[0] - 1) * 0.6 + yy / max(1, cg.size[1] - 1) * 0.4)
            px[xx, yy] = tuple(int(PURPLE_D[i] + (PINK[i] - PURPLE_D[i]) * t) for i in range(3))
    mask = Image.new("L", cg.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, cg.size[0] - 1, cg.size[1] - 1],
                                           radius=int(cg.size[1] * 0.42), fill=255)
    img.paste(cg, (int(clip[0]), int(clip[1])), mask)

    # 체크 박스 세 줄
    rows = [(0.350, True), (0.520, True), (0.690, False)]
    for cy, checked in rows:
        sq = box(0.265, cy - 0.050, 0.365, cy + 0.050)
        if checked:
            g = Image.new("RGB", (int(sq[2] - sq[0]), int(sq[3] - sq[1])))
            gg = g.load()
            for yy in range(g.size[1]):
                for xx in range(g.size[0]):
                    t = (xx + yy) / max(1, g.size[0] + g.size[1] - 2)
                    gg[xx, yy] = tuple(int(PURPLE_D[i] + (PINK[i] - PURPLE_D[i]) * t) for i in range(3))
            m = Image.new("L", g.size, 0)
            ImageDraw.Draw(m).rounded_rectangle([0, 0, g.size[0] - 1, g.size[1] - 1],
                                                radius=int(g.size[0] * 0.30), fill=255)
            img.paste(g, (int(sq[0]), int(sq[1])), m)
            # 흰 체크
            w = max(2, int(size * 0.022 * scale))
            pts = [P(0.288, cy + 0.002), P(0.312, cy + 0.028), P(0.348, cy - 0.028)]
            d.line(pts, fill=WHITE, width=w, joint="curve")
        else:
            d.rounded_rectangle(sq, radius=int((sq[2] - sq[0]) * 0.30), outline=FAINT,
                                width=max(2, int(size * 0.010 * scale)))
        # 줄
        ln = box(0.410, cy - 0.014, 0.700, cy + 0.014)
        d.rounded_rectangle(ln, radius=int((ln[3] - ln[1]) / 2), fill=LINE)


def rounded_mask(size, radius):
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return m


def make(size, maskable=False):
    n = S * SS
    base = gradient(n, PURPLE, PINK)
    draw_glyph(base, scale=0.66 if maskable else 0.92)
    if maskable:
        return base.resize((size, size), Image.LANCZOS)
    out = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    out.paste(base, (0, 0), rounded_mask(n, int(n * 0.205)))
    return out.resize((size, size), Image.LANCZOS)


def main():
    make(192).save(ROOT / "icon-192.png")
    make(512).save(ROOT / "icon-512.png")
    make(512, maskable=True).save(ROOT / "icon-512-maskable.png")
    print("saved icons to", ROOT)


if __name__ == "__main__":
    main()
