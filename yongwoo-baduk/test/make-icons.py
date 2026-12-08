"""YW바둑 앱 아이콘 생성 (icon.svg 와 같은 도안으로 icon-192/512/512-maskable PNG).

도안: 보라 바탕 + 나무 바둑판 격자 + 흑·백 돌 5개 — 홈 화면에서 한눈에 '바둑'으로 보이게.
실행: python3 yongwoo-baduk/test/make-icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SS = 4
S = 512 * SS

PURPLE_TOP = (139, 92, 246)
PURPLE_MID = (124, 58, 237)
PURPLE_BOT = (91, 33, 182)
WOOD_TOP = (249, 226, 182)
WOOD_MID = (239, 203, 143)
WOOD_BOT = (219, 172, 94)
WOOD_EDGE = (138, 90, 30)
GRID = (99, 68, 26)


def T(v):
    return int(round(v * SS))


def gradient(size, top, mid, bot):
    g = Image.new("RGB", (128, 128))
    px = g.load()
    for y in range(128):
        for x in range(128):
            t = (x * 0.35 + y * 0.65) / 127.0
            if t < 0.55:
                k = t / 0.55
                c = [int(top[i] + (mid[i] - top[i]) * k) for i in range(3)]
            else:
                k = (t - 0.55) / 0.45
                c = [int(mid[i] + (bot[i] - mid[i]) * k) for i in range(3)]
            px[x, y] = tuple(c)
    return g.resize((size, size), Image.BICUBIC)


def stone(d, cx, cy, r, color):
    """입체 돌 (cx, cy, r 은 이미 확대 좌표)"""
    d.ellipse([cx - r + T(2.5), cy - r + T(3.5), cx + r + T(2.5), cy + r + T(3.5)], fill=(60, 34, 6, 75))
    steps = 48
    for i in range(steps, 0, -1):
        k = i / steps
        rr = r * k
        if color == "black":
            c = int(12 + 34 * (1 - k))
            fill = (c + 6, c + 6, c + 6)
        else:
            c = int(204 + 51 * k)
            fill = (c, c, c)
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=fill)
    hi = r * 0.32
    d.ellipse(
        [cx - r * 0.34 - hi, cy - r * 0.38 - hi, cx - r * 0.34 + hi, cy - r * 0.38 + hi],
        fill=(255, 255, 255, 70 if color == "black" else 150),
    )


def content_layer(scale=1.0):
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(c)
    bx = 74 * scale + (512 - 512 * scale) / 2
    by = bx
    bw = 364 * scale

    # 보드 테두리 + 나무판
    d.rounded_rectangle([T(bx), T(by), T(bx + bw), T(by + bw)], radius=T(38 * scale), fill=WOOD_EDGE)
    board = [T(bx + 3), T(by + 3), T(bx + bw - 3), T(by + bw - 3)]
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle(board, radius=T(34 * scale), fill=255)
    wood = gradient(S, WOOD_TOP, WOOD_MID, WOOD_BOT).convert("RGBA")
    c.alpha_composite(Image.composite(wood, Image.new("RGBA", (S, S), (0, 0, 0, 0)), mask))

    # 격자 (5×5 선)
    fracs = [0.145, 0.3225, 0.5, 0.6775, 0.855]
    lw = max(T(4 * scale), 6)
    for f in fracs:
        x = bx + bw * f
        y = by + bw * f
        d.rectangle([T(x) - lw // 2, T(by + bw * 0.145), T(x) + lw // 2, T(by + bw * 0.855)], fill=GRID)
        d.rectangle([T(bx + bw * 0.145), T(y) - lw // 2, T(bx + bw * 0.855), T(y) + lw // 2], fill=GRID)

    r = bw * 0.108
    pts = [
        (0.145, 0.145, "black"),
        (0.855, 0.145, "white"),
        (0.145, 0.855, "white"),
        (0.855, 0.855, "black"),
        (0.5, 0.5, "black"),
    ]
    for fx, fy, col in pts:
        stone(d, T(bx + bw * fx), T(by + bw * fy), T(r), col)
        if col == "white":
            d.ellipse(
                [T(bx + bw * fx - r), T(by + bw * fy - r), T(bx + bw * fx + r), T(by + bw * fy + r)],
                outline=(146, 146, 146), width=max(T(2.5 * scale), 4),
            )
    # 가운데 돌 점 (마지막 수 표시처럼)
    d.ellipse(
        [T(bx + bw * 0.5 - r * 0.28), T(by + bw * 0.5 - r * 0.28),
         T(bx + bw * 0.5 + r * 0.28), T(by + bw * 0.5 + r * 0.28)],
        fill=(255, 255, 255),
    )
    return c


def build(maskable=False, size=512):
    W = size * SS
    bg = gradient(W, PURPLE_TOP, PURPLE_MID, PURPLE_BOT).convert("RGBA")
    canvas = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    mask = Image.new("L", (W, W), 0)
    md = ImageDraw.Draw(mask)
    if maskable:
        md.rectangle([0, 0, W, W], fill=255)
        content = content_layer(0.78)
    else:
        md.rounded_rectangle([0, 0, W, W], radius=int(W * 0.219), fill=255)
        content = content_layer(1.0)
    canvas.alpha_composite(Image.composite(bg, Image.new("RGBA", (W, W), (0, 0, 0, 0)), mask))
    canvas.alpha_composite(content)
    return canvas.resize((size, size), Image.LANCZOS)


def main():
    build(False, 192).save(ROOT / "icon-192.png", optimize=True)
    build(False, 512).save(ROOT / "icon-512.png", optimize=True)
    build(True, 512).save(ROOT / "icon-512-maskable.png", optimize=True)
    print("saved icons in", ROOT)


if __name__ == "__main__":
    main()
