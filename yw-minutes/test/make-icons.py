"""YW회의록 앱 아이콘 생성 (icon.svg 와 같은 도안으로 icon-192/512/512-maskable PNG).

도안: 보라→핑크 그라데이션 바탕 + 흰 회의록 종이 + 보라 머리띠 + 핑크 확인 배지.
갤럭시 홈 화면에서 한눈에 띄도록 고대비로 그립니다.
실행: python3 apps/yw-minutes/test/make-icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SS = 4                       # 512 좌표를 4배로 그린 뒤 줄입니다(안티에일리어싱)
S = 512 * SS

PURPLE_TOP = (109, 40, 217)
PURPLE_MID = (124, 58, 237)
PINK_BOT = (219, 39, 119)
PAGE = (255, 255, 255)
BAND = (124, 58, 237)
BAND_LIGHT = (233, 213, 255)
INK = (109, 40, 217)
LINE = (221, 214, 254)
PINK = (236, 72, 153)


def T(v):
    return int(round(v * SS))


def gradient(size):
    g = Image.new("RGB", (128, 128))
    px = g.load()
    for y in range(128):
        for x in range(128):
            t = (x * 0.55 + y * 0.45) / 127.0
            if t < 0.55:
                k = t / 0.55
                c = (
                    int(PURPLE_TOP[0] + (PURPLE_MID[0] - PURPLE_TOP[0]) * k),
                    int(PURPLE_TOP[1] + (PURPLE_MID[1] - PURPLE_TOP[1]) * k),
                    int(PURPLE_TOP[2] + (PURPLE_MID[2] - PURPLE_TOP[2]) * k),
                )
            else:
                k = (t - 0.55) / 0.45
                c = (
                    int(PURPLE_MID[0] + (PINK_BOT[0] - PURPLE_MID[0]) * k),
                    int(PURPLE_MID[1] + (PINK_BOT[1] - PURPLE_MID[1]) * k),
                    int(PURPLE_MID[2] + (PINK_BOT[2] - PURPLE_MID[2]) * k),
                )
            px[x, y] = c
    return g.resize(size, Image.BICUBIC)


def rounded_mask(size, radius):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=radius, fill=255)
    return m


def content():
    c = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(c)

    # 흰 종이 그림자
    sh = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([T(112), T(84), T(370), T(424)], radius=T(34), fill=(40, 10, 70, 90))
    sh = sh.filter(__import__("PIL.ImageFilter", fromlist=["ImageFilter"]).GaussianBlur(T(10)))
    c.alpha_composite(sh)

    # 흰 회의록 종이
    d.rounded_rectangle([T(112), T(74), T(370), T(418)], radius=T(34), fill=PAGE)

    # 보라 머리띠 (위 모서리만 둥글게)
    d.rounded_rectangle([T(112), T(74), T(370), T(138)], radius=T(34), fill=BAND)
    d.rectangle([T(112), T(110), T(370), T(138)], fill=BAND)
    d.rounded_rectangle([T(146), T(96), T(250), T(114)], radius=T(9), fill=BAND_LIGHT)

    # 본문 줄
    d.rounded_rectangle([T(146), T(188), T(334), T(208)], radius=T(10), fill=INK)
    d.rounded_rectangle([T(146), T(230), T(334), T(248)], radius=T(9), fill=LINE)
    d.rounded_rectangle([T(146), T(268), T(334), T(286)], radius=T(9), fill=LINE)
    d.rounded_rectangle([T(146), T(306), T(270), T(324)], radius=T(9), fill=LINE)

    # 핑크 확인 배지
    d.ellipse([T(288), T(288), T(444), T(444)], fill=(255, 255, 255))
    d.ellipse([T(297), T(297), T(435), T(435)], fill=PINK)
    d.line([(T(326), T(368)), (T(353), T(396)), (T(403), T(338))], fill=(255, 255, 255), width=T(13), joint="curve")
    for p in ((T(326), T(368)), (T(403), T(338)), (T(353), T(396))):
        d.ellipse([p[0] - T(7), p[1] - T(7), p[0] + T(7), p[1] + T(7)], fill=(255, 255, 255))

    return c


def make(size, maskable=False, name=""):
    bg = gradient((size, size))
    # maskable 은 안전 영역(80%) 안에 도안이 들어가도록 살짝 줄입니다.
    if maskable:
        layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        inner = content().resize((int(S * 0.86), int(S * 0.86)), Image.LANCZOS)
        off = (S - inner.size[0]) // 2
        layer.alpha_composite(inner, (off, off))
        art = layer.resize((size, size), Image.LANCZOS)
    else:
        art = content().resize((size, size), Image.LANCZOS)

    if maskable:
        out = bg.convert("RGBA")
    else:
        out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        out.paste(bg, (0, 0), rounded_mask((size, size), int(size * 108 / 512)))
    out.alpha_composite(art)
    out.convert("RGB").save(ROOT / name, "PNG", optimize=True)
    print("saved", name)


if __name__ == "__main__":
    make(192, False, "icon-192.png")
    make(512, False, "icon-512.png")
    make(512, True, "icon-512-maskable.png")
