"""용우웹앱기획 앱 아이콘 생성 (icon.svg 와 같은 도안으로 icon-192/512/512-maskable PNG).

도안: 보라→핑크 그라데이션 바탕 + 흰 기획서 + 핑크 제목띠 + 보라 줄 + 핑크 체크 —
갤럭시 홈 화면에서 한눈에 띄도록 고대비.
실행: python3 apps/yongwoo-planner/test/make-icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
SS = 4                      # 512 좌표를 4배로 그린 뒤 줄입니다(안티에일리어싱)
S = 512 * SS

TOP = (109, 40, 217)        # #6D28D9
MID = (124, 58, 237)        # #7C3AED
BOT = (219, 39, 119)        # #DB2777
PAGE = (255, 255, 255)
BAR = (219, 39, 119)        # 핑크 제목띠
LINE = (214, 196, 241)      # 보라 빛 줄
LINE2 = (233, 222, 247)
SHADOW = (49, 20, 84, 80)


def T(v):
    return int(round(v * SS))


def gradient(size):
    g = Image.new("RGB", (128, 128))
    px = g.load()
    for y in range(128):
        for x in range(128):
            t = (x * 0.55 + y * 0.45) / 127.0
            if t < 0.52:
                u = t / 0.52
                c = tuple(int(TOP[i] + (MID[i] - TOP[i]) * u) for i in range(3))
            else:
                u = (t - 0.52) / 0.48
                c = tuple(int(MID[i] + (BOT[i] - MID[i]) * u) for i in range(3))
            px[x, y] = c
    return g.resize(size, Image.BICUBIC)


def content_layer(scale=1.0):
    """512 좌표 기준의 기획서 그림(투명 바탕). scale<1 이면 가운데로 줄입니다(maskable 안전지대)."""
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(c)

    # 그림자
    sh = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle(
        [T(112), T(108), T(400), T(420)], radius=T(32), fill=SHADOW
    )
    sh = sh.filter(ImageFilter.GaussianBlur(T(10)))
    c.alpha_composite(sh)

    # 흰 기획서
    d.rounded_rectangle([T(110), T(94), T(402), T(410)], radius=T(30), fill=PAGE)

    # 핑크 제목띠
    d.rounded_rectangle([T(142), T(130), T(370), T(170)], radius=T(20), fill=BAR)

    # 본문 줄
    for (x2, y) in [(370, 204), (370, 242), (316, 280)]:
        d.rounded_rectangle([T(142), T(y), T(x2), T(y + 20)], radius=T(10), fill=LINE)
    for (x2, y) in [(340, 318), (286, 318 + 34)]:
        d.rounded_rectangle([T(142), T(y), T(x2), T(y + 16)], radius=T(8), fill=LINE2)

    # 핑크 체크 배지
    d.ellipse([T(318), T(336), T(436), T(454)], fill=PAGE)
    d.ellipse([T(328), T(346), T(426), T(444)], fill=BAR)
    d.line([T(354), T(394), T(371), T(411), T(402), T(375)],
           fill=(255, 255, 255), width=T(13), joint="curve")

    if scale != 1.0:
        inner = int(S * scale)
        c = c.resize((inner, inner), Image.LANCZOS)
        canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        off = (S - inner) // 2
        canvas.alpha_composite(c, (off, off))
        c = canvas
    return c


def render(px, maskable=False):
    base = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    if maskable:
        # maskable: 여백 없이 꽉 채운 바탕 (홈 화면이 알아서 잘라 씀)
        base.paste(gradient((S, S)), (0, 0))
        base.alpha_composite(content_layer(0.80))
    else:
        mask = Image.new("L", (S, S), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=T(116), fill=255)
        base.paste(gradient((S, S)), (0, 0), mask)
        base.alpha_composite(content_layer(1.0))
    return base.resize((px, px), Image.LANCZOS)


def main():
    for name, px, maskable in [
        ("icon-192.png", 192, False),
        ("icon-512.png", 512, False),
        ("icon-512-maskable.png", 512, True),
    ]:
        img = render(px, maskable)
        out = ROOT / name
        img.save(out, "PNG", optimize=True)
        print("saved", out, img.size)


if __name__ == "__main__":
    main()
