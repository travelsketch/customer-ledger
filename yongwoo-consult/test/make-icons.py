#!/usr/bin/env python3
"""보험 상담 도우미 아이콘 — 보라→핑크 그라데이션 바탕 위 흰 말풍선 + 하트.
실행: python3 apps/yongwoo-consult/test/make-icons.py
"""
import math  # noqa: F401
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
S = 512
SS = 4
PURPLE = (124, 58, 237)     # #7C3AED
PURPLE_D = (109, 40, 217)   # #6D28D9
PINK = (236, 72, 153)       # #EC4899
WHITE = (255, 255, 255)
LINE = (216, 180, 254)


def gradient(size, a, b):
    img = Image.new("RGB", (size, size), a)
    px = img.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * (size - 1))
            px[x, y] = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
    return img


def cubic(p0, p1, p2, p3, n=24):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        pts.append((
            u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
            u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1],
        ))
    return pts


def heart_points(n=24):
    """하트 곡선 — 0~1 상자에 맞춘 베지어 (y 아래 방향)."""
    p = cubic((0.50, 0.94), (0.42, 0.86), (0.06, 0.60), (0.06, 0.34), n)
    p += cubic((0.06, 0.34), (0.06, 0.18), (0.19, 0.06), (0.35, 0.06), n)
    p += cubic((0.35, 0.06), (0.44, 0.06), (0.49, 0.11), (0.50, 0.19), n)
    p += cubic((0.50, 0.19), (0.51, 0.11), (0.56, 0.06), (0.65, 0.06), n)
    p += cubic((0.65, 0.06), (0.81, 0.06), (0.94, 0.18), (0.94, 0.34), n)
    p += cubic((0.94, 0.34), (0.94, 0.60), (0.58, 0.86), (0.50, 0.94), n)
    return p


def draw_heart(img, box, a, b):
    """box=(x0,y0,x1,y1) 안에 세로 그라데이션 하트."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    m = Image.new("L", (int(w), int(h)), 0)
    d = ImageDraw.Draw(m)
    d.polygon([(px * w, py * h) for px, py in heart_points()], fill=255)
    grad = Image.new("RGB", (int(w), int(h)))
    px = grad.load()
    for yy in range(int(h)):
        t = yy / max(1, int(h) - 1)
        c = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
        for xx in range(int(w)):
            px[xx, yy] = c
    img.paste(grad, (int(x0), int(y0)), m)


def draw_glyph(img, scale=1.0):
    size = img.size[0]
    d = ImageDraw.Draw(img)

    def P(px, py):
        cx = cy = size / 2
        return ((px * size - cx) * scale + cx, (py * size - cy) * scale + cy)

    def box(x0, y0, x1, y1):
        a, b = P(x0, y0), P(x1, y1)
        return [a[0], a[1], b[0], b[1]]

    # 말풍선
    bub = box(0.155, 0.215, 0.845, 0.685)
    r = int((bub[3] - bub[1]) * 0.44)
    d.rounded_rectangle(bub, radius=r, fill=WHITE)
    # 꼬리
    t = [P(0.300, 0.600), P(0.305, 0.800), P(0.520, 0.640)]
    d.polygon(t, fill=WHITE)

    # 하트
    hb = box(0.320, 0.290, 0.680, 0.580)
    draw_heart(img, (hb[0], hb[1], hb[2], hb[3]), (109, 40, 217), (236, 72, 153))


def rounded_mask(size, radius):
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return m


def make(size, maskable=False):
    n = S * SS
    base = gradient(n, PURPLE, PINK)
    draw_glyph(base, scale=0.66 if maskable else 0.94)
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
