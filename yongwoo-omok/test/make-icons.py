"""YW오목 앱 아이콘 생성 — icon.svg 와 같은 도안으로 icon-192/512/512-maskable PNG.

도안: 청록 바탕 + 나무 오목판(13줄 격자) + 대각선으로 이어진 흑 5돌(금색 승리 표시) + 백 1돌.
모든 좌표는 512 기준으로 적고, 출력 크기에 맞춰 배율만 바꿉니다.
실행: python3 yongwoo-omok/test/make-icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]

TEAL_TOP = (45, 180, 168)
TEAL_MID = (15, 118, 110)
TEAL_BOT = (8, 78, 74)
WOOD_TOP = (250, 232, 200)
WOOD_MID = (239, 206, 155)
WOOD_BOT = (219, 177, 116)
WOOD_EDGE = (138, 90, 30)
GRID = (110, 74, 28)
GOLD = (245, 158, 11)

N = 13          # 격자 13줄
BX = 70.0       # 판 왼쪽 위 (512 기준)
BW = 372.0      # 판 크기
MARGIN = 0.115  # 판 안쪽 여백 비율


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


def stone(d, T, cx, cy, r, color):
    d.ellipse([cx - r + T(2.5), cy - r + T(3.5), cx + r + T(2.5), cy + r + T(3.5)], fill=(60, 34, 6, 80))
    steps = 40
    for i in range(steps, 0, -1):
        k = i / steps
        rr = r * k
        if color == "black":
            c = int(12 + 36 * (1 - k))
            fill = (c + 6, c + 6, c + 6)
        else:
            c = int(202 + 53 * k)
            fill = (c, c, c)
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=fill)
    hi = r * 0.30
    d.ellipse(
        [cx - r * 0.34 - hi, cy - r * 0.38 - hi, cx - r * 0.34 + hi, cy - r * 0.38 + hi],
        fill=(255, 255, 255, 70 if color == "black" else 160),
    )


def content_layer(W, scale):
    """W×W 캔버스에 판+돌을 그립니다. scale 은 마스커블용 축소 배율."""
    k = W / 512.0

    def T(v):
        return int(round(v * k))

    c = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(c)

    bx = BX * scale + (512 - 512 * scale) / 2
    bw = BW * scale

    d.rounded_rectangle([T(bx), T(bx), T(bx + bw), T(bx + bw)], radius=T(36 * scale), fill=WOOD_EDGE)
    mask = Image.new("L", (W, W), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [T(bx + 3), T(bx + 3), T(bx + bw - 3), T(bx + bw - 3)], radius=T(33 * scale), fill=255
    )
    wood = gradient(W, WOOD_TOP, WOOD_MID, WOOD_BOT).convert("RGBA")
    c.alpha_composite(Image.composite(wood, Image.new("RGBA", (W, W), (0, 0, 0, 0)), mask))

    a = bx + bw * MARGIN
    z = bx + bw * (1 - MARGIN)
    step = (z - a) / (N - 1)
    lw = max(T(2.0 * scale), 2)
    for i in range(N):
        p = a + step * i
        d.rectangle([T(p) - lw // 2, T(a), T(p) + lw // 2, T(z)], fill=GRID)
        d.rectangle([T(a), T(p) - lw // 2, T(z), T(p) + lw // 2], fill=GRID)
    d.rectangle([T(a) - lw, T(a) - lw, T(z) + lw, T(z) + lw], outline=GRID, width=lw)

    r = T(step * 0.62)

    def at(i, j):
        return T(a + step * i), T(a + step * j)

    for n in range(5):
        cx, cy = at(3 + n, 3 + n)
        stone(d, T, cx, cy, r, "black")
    # 마지막 수 표시처럼 가운데 돌에 작은 금색 점
    cx, cy = at(5, 5)
    d.ellipse([cx - r * 0.26, cy - r * 0.26, cx + r * 0.26, cy + r * 0.26], fill=GOLD)

    cx, cy = at(9, 4)
    stone(d, T, cx, cy, r, "white")
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(150, 146, 138), width=max(T(2 * scale), 3))
    return c


def build(maskable, size):
    W = size * 4
    bg = gradient(W, TEAL_TOP, TEAL_MID, TEAL_BOT).convert("RGBA")
    canvas = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    mask = Image.new("L", (W, W), 0)
    md = ImageDraw.Draw(mask)
    if maskable:
        md.rectangle([0, 0, W, W], fill=255)
        content = content_layer(W, 0.78)
    else:
        md.rounded_rectangle([0, 0, W, W], radius=int(W * 0.219), fill=255)
        content = content_layer(W, 1.0)
    canvas.alpha_composite(Image.composite(bg, Image.new("RGBA", (W, W), (0, 0, 0, 0)), mask))
    canvas.alpha_composite(content)
    return canvas.resize((size, size), Image.LANCZOS)


def write_svg():
    a = BX + BW * MARGIN
    z = BX + BW * (1 - MARGIN)
    step = (z - a) / (N - 1)
    r = step * 0.62
    lines = []
    for i in range(N):
        p = a + step * i
        lines.append(f'    <line x1="{p:.1f}" y1="{a:.1f}" x2="{p:.1f}" y2="{z:.1f}"/>')
        lines.append(f'    <line x1="{a:.1f}" y1="{p:.1f}" x2="{z:.1f}" y2="{p:.1f}"/>')
    stones = []
    for n in range(5):
        cx = cy = a + step * (3 + n)
        stones.append(f'  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="url(#black)"/>')
    gx = gy = a + step * 5
    stones.append(f'  <circle cx="{gx:.1f}" cy="{gy:.1f}" r="{r*0.26:.1f}" fill="#F59E0B"/>')
    wx, wy = a + step * 9, a + step * 4
    stones.append(
        f'  <circle cx="{wx:.1f}" cy="{wy:.1f}" r="{r:.1f}" fill="url(#white)" stroke="#96928a" stroke-width="3"/>'
    )

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512" role="img" aria-label="YW오목">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#2DB4A8"/>
      <stop offset="0.55" stop-color="#0F766E"/>
      <stop offset="1" stop-color="#084E4A"/>
    </linearGradient>
    <linearGradient id="wood" x1="0" y1="0" x2="0.6" y2="1">
      <stop offset="0" stop-color="#FAE8C8"/>
      <stop offset="0.5" stop-color="#EFCE9B"/>
      <stop offset="1" stop-color="#DBB174"/>
    </linearGradient>
    <radialGradient id="black" cx="0.34" cy="0.3" r="0.75">
      <stop offset="0" stop-color="#7c7c7c"/>
      <stop offset="0.5" stop-color="#232323"/>
      <stop offset="1" stop-color="#000000"/>
    </radialGradient>
    <radialGradient id="white" cx="0.34" cy="0.3" r="0.8">
      <stop offset="0" stop-color="#ffffff"/>
      <stop offset="0.62" stop-color="#f7f7f7"/>
      <stop offset="1" stop-color="#cfcfcf"/>
    </radialGradient>
  </defs>

  <rect x="0" y="0" width="512" height="512" rx="112" fill="url(#bg)"/>

  <!-- 나무 오목판 -->
  <rect x="{BX:.1f}" y="{BX:.1f}" width="{BW:.1f}" height="{BW:.1f}" rx="36" fill="url(#wood)" stroke="#8a5a1e" stroke-width="7"/>
  <rect x="{BX:.1f}" y="{BX:.1f}" width="{BW:.1f}" height="{BW:.1f}" rx="36" fill="none" stroke="#ffffff" stroke-opacity="0.22" stroke-width="3"/>

  <!-- 13줄 격자 -->
  <g stroke="#6E4A1C" stroke-width="2.6" stroke-linecap="round">
{chr(10).join(lines)}
  </g>
  <rect x="{a:.1f}" y="{a:.1f}" width="{z-a:.1f}" height="{z-a:.1f}" fill="none" stroke="#6E4A1C" stroke-width="3.4"/>

  <!-- 흑 5돌(승리) + 백 1돌 -->
{chr(10).join(stones)}
</svg>
'''
    (ROOT / "icon.svg").write_text(svg, encoding="utf-8")


def main():
    build(False, 192).save(ROOT / "icon-192.png", optimize=True)
    build(False, 512).save(ROOT / "icon-512.png", optimize=True)
    build(True, 512).save(ROOT / "icon-512-maskable.png", optimize=True)
    write_svg()
    print("saved icons in", ROOT)


if __name__ == "__main__":
    main()
