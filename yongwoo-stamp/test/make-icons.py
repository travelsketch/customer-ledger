"""YW도장 앱 아이콘 생성 — icon.svg 와 같은 도안으로 icon-192/512/512-maskable PNG.

도안: 보라→핑크 대각선 그라데이션 바탕 + 살짝 기울인 흰 종이 + 붉은 이중 원형 도장(印).
모든 좌표는 512 기준으로 적고, 4배로 그린 뒤 줄여 가장자리를 매끄럽게 만듭니다.
실행: python3 yongwoo-stamp/test/make-icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
FONT = HERE / 'glyph-seal.ttf'

PURPLE = (124, 58, 237)
PINK = (236, 72, 153)
RED = (200, 30, 30)
PAPER = (255, 250, 254)
SHADOW = (46, 14, 86, 70)

S = 4          # 초해상도 배율
BASE = 512     # 기준 좌표
N = BASE * S


def gradient(size):
    """왼쪽 위 보라 → 오른쪽 아래 핑크 대각선 그라데이션."""
    g = Image.new('RGB', (size, size))
    px = g.load()
    for y in range(size):
        for x in range(size):
            t = (x * 0.55 + y * 0.45) / (size - 1)
            px[x, y] = tuple(int(PURPLE[i] + (PINK[i] - PURPLE[i]) * t) for i in range(3))
    return g


def seal_layer():
    """기울인 흰 종이와 붉은 도장을 그린 투명 레이어."""
    layer = Image.new('RGBA', (N, N), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    def sc(v):
        return int(round(v * S))

    # 종이 그림자
    sh = Image.new('RGBA', (N, N), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    sd.rounded_rectangle([sc(112), sc(86), sc(402), sc(438)], radius=sc(46), fill=SHADOW)
    sh = sh.filter(ImageFilter.GaussianBlur(sc(10)))
    layer = Image.alpha_composite(layer, sh)
    d = ImageDraw.Draw(layer)

    # 흰 종이
    d.rounded_rectangle([sc(112), sc(76), sc(400), sc(426)], radius=sc(46), fill=PAPER)
    d.rounded_rectangle([sc(124), sc(88), sc(388), sc(414)], radius=sc(36), outline=(243, 232, 252, 255), width=sc(3))

    cx, cy = sc(256), sc(248)
    # 이중 원형 도장 테두리
    r1, r2 = sc(98), sc(80)
    d.ellipse([cx - r1, cy - r1, cx + r1, cy + r1], outline=RED + (255,), width=sc(13))
    d.ellipse([cx - r2, cy - r2, cx + r2, cy + r2], outline=RED + (255,), width=sc(5))

    # 가운데 印 글자
    font = ImageFont.truetype(str(FONT), sc(118))
    bb = d.textbbox((0, 0), '印', font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    d.text((cx - tw / 2 - bb[0], cy - th / 2 - bb[1] + sc(2)), '印', font=font, fill=RED + (255,))

    # 작은 인주 점
    for (dx, dy, rr) in [(152, 336, 4), (170, 352, 2.6), (362, 172, 3), (350, 190, 2)]:
        d.ellipse([sc(dx - rr), sc(dy - rr), sc(dx + rr), sc(dy + rr)], fill=RED + (200,))

    # 살짝 기울이기 (-5도)
    layer = layer.rotate(-5, resample=Image.BICUBIC, center=(N // 2, N // 2))
    return layer


def make_base(rounded=True):
    bg = gradient(N).convert('RGBA')
    layer = seal_layer()
    out = Image.alpha_composite(bg, layer)
    if rounded:
        mask = Image.new('L', (N, N), 0)
        md = ImageDraw.Draw(mask)
        md.rounded_rectangle([0, 0, N - 1, N - 1], radius=int(105 * S), fill=255)
        out.putalpha(mask)
    return out


def main():
    any_icon = make_base(True)
    maskable = make_base(False)

    any_icon.resize((512, 512), Image.LANCZOS).save(ROOT / 'icon-512.png', optimize=True)
    any_icon.resize((192, 192), Image.LANCZOS).save(ROOT / 'icon-192.png', optimize=True)
    maskable.resize((512, 512), Image.LANCZOS).save(ROOT / 'icon-512-maskable.png', optimize=True)
    print('아이콘 PNG 생성 완료:', ROOT / 'icon-512.png', ROOT / 'icon-192.png', ROOT / 'icon-512-maskable.png')


if __name__ == '__main__':
    main()
