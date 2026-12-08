"""YW모노카메라 검증용 풍경 사진 생성 (테스트 전용, 개인 사진 아님)."""
from PIL import Image, ImageDraw, ImageFilter
import random
import math

random.seed(71)
W, H = 3000, 2000
img = Image.new("RGB", (W, H))
d = ImageDraw.Draw(img)

# 하늘
for y in range(0, 1250):
    t = y / 1250
    r = int(28 + 150 * t ** 1.5)
    g = int(52 + 140 * t ** 1.4)
    b = int(96 + 110 * t ** 1.2)
    d.line([(0, y), (W, y)], fill=(min(r, 255), min(g, 255), min(b, 255)))

# 태양 빛
sun = Image.new("L", (W, H), 0)
sd = ImageDraw.Draw(sun)
sd.ellipse([2050, 260, 2350, 560], fill=190)
sun = sun.filter(ImageFilter.GaussianBlur(120))
img = Image.composite(Image.new("RGB", (W, H), (255, 246, 220)), img, sun)
d = ImageDraw.Draw(img)

# 구름
clouds = Image.new("L", (W, H), 0)
cd = ImageDraw.Draw(clouds)
for _ in range(26):
    cx = random.randint(-200, W + 200)
    cy = random.randint(120, 900)
    rw = random.randint(180, 520)
    rh = random.randint(40, 110)
    cd.ellipse([cx, cy, cx + rw, cy + rh], fill=random.randint(60, 140))
clouds = clouds.filter(ImageFilter.GaussianBlur(28))
img = Image.composite(Image.new("RGB", (W, H), (245, 240, 232)), img, clouds)
d = ImageDraw.Draw(img)

# 원경 산 (안개)
layers = [
    ((14, 34, 52), 0.60, 0.30),
    ((22, 48, 64), 0.66, 0.42),
    ((30, 58, 70), 0.72, 0.55),
]
for color, base, amp in layers:
    pts = [(0, H)]
    x = 0
    phase = random.random() * 6
    while x <= W:
        y = H * base - (math.sin(x / 520 + phase) * 0.5 + math.sin(x / 210 + phase * 2) * 0.28 + 0.9) * H * amp * 0.5
        pts.append((x, y))
        x += 40
    pts.append((W, H))
    d.polygon(pts, fill=color)

# 호수
horizon = int(H * 0.60)
d.rectangle([0, horizon, W, H], fill=(36, 52, 62))
refl = img.crop((0, horizon - 620, W, horizon)).transpose(Image.FLIP_TOP_BOTTOM)
refl = refl.filter(ImageFilter.GaussianBlur(6))
refl = refl.resize((W, H - horizon))
mask = Image.new("L", (W, H - horizon), 0)
md = ImageDraw.Draw(mask)
for y in range(0, H - horizon):
    md.line([(0, y), (W, y)], fill=max(0, int(150 - 120 * (y / (H - horizon)))))
img.paste(refl, (0, horizon), mask)
d = ImageDraw.Draw(img)

# 물결
for _ in range(220):
    y = random.randint(horizon + 20, H - 260)
    x = random.randint(0, W)
    ln = random.randint(30, 220)
    a = random.randint(20, 60)
    d.line([(x, y), (x + ln, y)], fill=(120 + a, 140 + a, 150 + a), width=2)

# 나룻배
bx, by = 1180, horizon + 210
d.polygon([(bx, by), (bx + 190, by - 6), (bx + 160, by + 34), (bx + 22, by + 34)], fill=(24, 30, 36))
d.ellipse([bx + 92, by - 132, bx + 132, by - 92], fill=(30, 34, 40))
d.rectangle([bx + 108, by - 60, bx + 118, by - 10], fill=(30, 34, 40))

# 앞쪽 갈대·풀
for _ in range(700):
    x = random.randint(0, W)
    y = random.randint(H - 330, H)
    h = random.randint(40, 190)
    sway = random.randint(-24, 24)
    c = random.choice([(16, 26, 18), (22, 34, 22), (30, 42, 26), (38, 50, 30)])
    d.line([(x, y), (x + sway, y - h)], fill=c, width=random.choice([2, 3, 4]))
for _ in range(60):
    x = random.randint(0, W)
    y = random.randint(H - 300, H - 40)
    h = random.randint(150, 300)
    d.line([(x, y), (x + random.randint(-30, 30), y - h)], fill=(52, 44, 30), width=3)
    d.ellipse([x - 7, y - h - 20, x + 7, y - h + 4], fill=(70, 58, 38))

img = img.filter(ImageFilter.GaussianBlur(0.6))
img.save("/workspace/work/bwcam-repo/yongwoo-bwcam/test/sample-scene.jpg", quality=93)
img.save("/workspace/artifacts/yw-bwcam/sample-scene.jpg", quality=93)
print("saved scene", img.size)
