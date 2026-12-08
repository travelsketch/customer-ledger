from PIL import Image, ImageDraw, ImageFilter
import math
import os

OUT = "/workspace/artifacts/yw-bwcam"
os.makedirs(OUT, exist_ok=True)
W, H = 3000, 2000
img = Image.new("RGB", (W, H))
d = ImageDraw.Draw(img)

# 하늘 → 들판 그라데이션
for y in range(H):
    t = y / H
    r = int(120 + 90 * t + 30 * math.sin(t * 3))
    g = int(150 + 60 * t)
    b = int(200 - 90 * t)
    d.line([(0, y), (W, y)], fill=(min(r, 255), min(g, 255), min(b, 255)))

d.rectangle([0, int(H * 0.62), W, H], fill=(96, 118, 62))
d.rectangle([0, int(H * 0.78), W, H], fill=(74, 92, 48))
# 원경 산
d.polygon([(0, int(H * 0.55)), (520, int(H * 0.34)), (1050, int(H * 0.56))], fill=(88, 104, 96))
d.polygon([(820, int(H * 0.58)), (1500, int(H * 0.28)), (2250, int(H * 0.6))], fill=(72, 88, 84))
d.polygon([(1950, int(H * 0.6)), (2550, int(H * 0.36)), (3000, int(H * 0.58))], fill=(84, 100, 94))

# 인물(얼굴·어깨) — 피부 톤
cx, cy = int(W * 0.5), int(H * 0.52)
d.ellipse([cx - 620, cy + 240, cx + 620, cy + 1200], fill=(58, 66, 84))          # 어깨(옷)
d.ellipse([cx - 210, cy - 250, cx + 210, cy + 320], fill=(224, 178, 146))        # 얼굴
d.ellipse([cx - 215, cy - 300, cx + 215, cy - 130], fill=(52, 40, 34))           # 머리카락
d.ellipse([cx - 150, cy - 120, cx - 40, cy - 30], fill=(236, 196, 164))          # 이마 하이라이트
d.ellipse([cx - 92, cy + 20, cx - 52, cy + 60], fill=(60, 48, 44))               # 눈
d.ellipse([cx + 52, cy + 20, cx + 92, cy + 60], fill=(60, 48, 44))
d.arc([cx - 90, cy + 90, cx + 90, cy + 210], 15, 165, fill=(150, 92, 86), width=14)  # 입
d.ellipse([cx - 40, cy + 80, cx + 40, cy + 150], fill=(206, 158, 128))           # 코 그림자

# 색상 패치 (필터 채널 감도 확인용)
for i, col in enumerate([(220, 40, 40), (40, 200, 70), (50, 90, 230), (240, 220, 60)]):
    d.rectangle([80 + i * 120, H - 260, 180 + i * 120, H - 160], fill=col)

img = img.filter(ImageFilter.GaussianBlur(1.2))
img.save(os.path.join(OUT, "sample-portrait.jpg"), quality=92)
print("saved", os.path.join(OUT, "sample-portrait.jpg"), img.size)
