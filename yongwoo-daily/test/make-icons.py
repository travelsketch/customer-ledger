"""매일 일정 & 업로드 캘린더 아이콘 — 보라·핑크 달력과 체크 표시.
실행: python3 apps/yongwoo-daily/test/make-icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
S = 512
SS = 4                      # supersampling
PURPLE = (124, 58, 237)     # #7C3AED
PURPLE_D = (109, 40, 217)   # #6D28D9
PINK = (236, 72, 153)       # #EC4899
WHITE = (255, 255, 255)
INK = (37, 27, 54)


def gradient(size, a, b, diagonal=True):
    img = Image.new("RGB", (size, size), a)
    px = img.load()
    for y in range(size):
        for x in range(size):
            t = ((x + y) / (2 * (size - 1))) if diagonal else (y / max(1, size - 1))
            px[x, y] = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
    return img


def hgradient_box(base, box, a, b):
    """박스 안을 가로 그라데이션으로 칠한다."""
    x0, y0, x1, y1 = box
    w = max(1, x1 - x0)
    d = ImageDraw.Draw(base)
    for x in range(x0, x1):
        t = (x - x0) / w
        c = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
        d.line([(x, y0), (x, y1)], fill=c)


def draw_glyph(img, scale=1.0, maskable=False):
    size = img.size[0]
    d = ImageDraw.Draw(img)

    def P(px, py):
        # 0~1 좌표를 중심 기준으로 scale 만큼 줄여 배치
        cx = cy = size / 2
        return ((px * size - cx) * scale + cx, (py * size - cy) * scale + cy)

    def box(x0, y0, x1, y1):
        a = P(x0, y0)
        b = P(x1, y1)
        return [a[0], a[1], b[0], b[1]]

    # 달력 종이
    page = box(0.205, 0.245, 0.795, 0.795)
    r_page = int((page[2] - page[0]) * 0.17)
    d.rounded_rectangle(page, radius=r_page, fill=WHITE)

    # 위쪽 띠 (보라 → 핑크)
    header = [page[0], page[1], page[2], page[1] + int((page[3] - page[1]) * 0.30)]
    hg = Image.new("RGB", (int(header[2] - header[0]), int(header[3] - header[1])), PURPLE)
    hgradient_box(hg, (0, 0, hg.size[0], hg.size[1]), PURPLE_D, PINK)
    mask = Image.new("L", hg.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, hg.size[0] - 1, hg.size[1] + r_page], radius=r_page, fill=255
    )
    img.paste(hg, (int(header[0]), int(header[1])), mask)

    # 고리 두 개
    for cx in (0.365, 0.635):
        a = box(cx - 0.028, 0.165, cx + 0.028, 0.315)
        d.rounded_rectangle(a, radius=int((a[2] - a[0]) / 2), fill=WHITE)

    # 체크 표시
    w = int(size * 0.075 * scale)
    pts = [P(0.335, 0.575), P(0.455, 0.690), P(0.690, 0.425)]
    d.line(pts, fill=PURPLE_D, width=w, joint="curve")
    for p in (pts[0], pts[-1]):
        d.ellipse([p[0] - w / 2, p[1] - w / 2, p[0] + w / 2, p[1] + w / 2], fill=PURPLE_D)

    # 아래쪽 점 세 개
    for cx in (0.345, 0.500, 0.655):
        p = P(cx, 0.735)
        r = size * 0.018 * scale
        d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=(216, 180, 254))


def rounded_mask(size, radius):
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return m


def make(size, maskable=False):
    n = S * SS
    base = gradient(n, PURPLE, PINK)
    draw_glyph(base, scale=0.66 if maskable else 0.94, maskable=maskable)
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
