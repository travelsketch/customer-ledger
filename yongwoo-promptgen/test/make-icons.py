"""YW프롬프트생성기 앱 아이콘 생성 — icon.svg 와 같은 도안으로 icon-192/512/512-maskable PNG.

도안: 보라→핑크 대각선 그라데이션 바탕 + 살짝 기울인 흰 인생네컷 스트립(3컷 + 가운데 ▶ 재생 표시)
      + 오른쪽 위 노란 반짝이(✨). 모든 좌표는 512 기준으로 적고, 4배로 그린 뒤 줄여 가장자리를 매끄럽게 합니다.
실행: python3 yongwoo-promptgen/test/make-icons.py
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]

PURPLE = (124, 58, 237)
PINK = (236, 72, 153)
YELLOW = (255, 224, 102)
PAPER = (255, 250, 254)
SHADOW = (46, 14, 86, 78)
PH_A = (196, 181, 253)
PH_B = (249, 168, 212)
WHITE = (255, 255, 255, 255)

S = 4          # 초해상도 배율
BASE = 512     # 기준 좌표
N = BASE * S


def sc(v):
    return int(round(v * S))


def gradient(size, c1=PURPLE, c2=PINK):
    """왼쪽 위 → 오른쪽 아래 대각선 그라데이션."""
    g = Image.new('RGB', (size, size))
    px = g.load()
    for y in range(size):
        for x in range(size):
            t = (x * 0.5 + y * 0.5) / (size - 1)
            px[x, y] = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))
    return g


def gradient_patch(w, h, c1, c2):
    g = Image.new('RGBA', (w, h))
    px = g.load()
    for y in range(h):
        for x in range(w):
            t = (x + y) / max(1, (w + h - 2))
            px[x, y] = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3)) + (255,)
    return g


def star(d, cx, cy, r, fill):
    pts = []
    for i in range(8):
        ang = -math.pi / 2 + i * math.pi / 4
        rr = r if i % 2 == 0 else r * 0.30
        pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
    d.polygon(pts, fill=fill)


def content_layer():
    """기울이기 전 스트립·반짝이를 담은 투명 레이어."""
    layer = Image.new('RGBA', (N, N), (0, 0, 0, 0))

    # 그림자
    sh = Image.new('RGBA', (N, N), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    sd.rounded_rectangle([sc(150), sc(96), sc(370), sc(440)], radius=sc(34), fill=SHADOW)
    sh = sh.filter(ImageFilter.GaussianBlur(sc(11)))
    layer = Image.alpha_composite(layer, sh)

    # 흰 스트립
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle([sc(144), sc(84), sc(364), sc(428)], radius=sc(34), fill=PAPER)

    # 사진 3컷
    for top in (112, 206, 300):
        w, h = sc(172), sc(84)
        patch = gradient_patch(w, h, PH_A, PH_B)
        mask = Image.new('L', (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=sc(14), fill=255)
        layer.paste(patch, (sc(168), sc(top)), mask)

    d = ImageDraw.Draw(layer)
    # 가운데 컷: 재생(▶) 표시
    d.polygon([(sc(240), sc(228)), (sc(240), sc(268)), (sc(274), sc(248))], fill=WHITE)
    # 첫 컷: 작은 인물 실루엣
    d.ellipse([sc(215), sc(121), sc(245), sc(151)], fill=WHITE)
    d.pieslice([sc(205), sc(148), sc(255), sc(198)], 180, 360, fill=WHITE)

    # 오른쪽 위 반짝이(✨)
    star(d, sc(412), sc(127), sc(46), (255, 255, 255, 255))
    star(d, sc(412), sc(127), sc(38), YELLOW + (255,))
    star(d, sc(366), sc(196), sc(23), (255, 255, 255, 245))
    return layer


def make(round_corners=True, scale=1.0, out_size=512):
    bg = gradient(N).convert('RGBA')
    fg = content_layer()
    if round_corners:
        fg = fg.rotate(7, resample=Image.BICUBIC)   # 반시계 7° (SVG rotate(-7)과 같음)
    else:
        fg = fg.rotate(7, resample=Image.BICUBIC)
        scaled = Image.new('RGBA', (N, N), (0, 0, 0, 0))
        s = int(N * scale)
        small = fg.resize((s, s), Image.LANCZOS)
        off = (N - s) // 2
        scaled.paste(small, (off, off), small)
        fg = scaled
    img = Image.alpha_composite(bg, fg)
    if round_corners:
        mask = Image.new('L', (N, N), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, N - 1, N - 1], radius=sc(105), fill=255)
        img.putalpha(mask)
    return img.resize((out_size, out_size), Image.LANCZOS)


def main():
    make(True, 1.0, 512).save(ROOT / 'icon-512.png')
    make(True, 1.0, 192).save(ROOT / 'icon-192.png')
    # 마스커블: 꽉 찬 바탕 + 가운데 80% 안에 내용물(안전 영역)
    make(False, 0.80, 512).save(ROOT / 'icon-512-maskable.png')
    print('icons written to', ROOT)


if __name__ == '__main__':
    main()
