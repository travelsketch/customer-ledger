"""페이크 카메라용 Y4M 영상(test/scene.y4m)을 샘플 사진에서 만듭니다.
   Chrome 실행 인자: --use-file-for-fake-video-capture=<경로>/scene.y4m"""
from PIL import Image

src = "sample-scene.jpg"
im = Image.open(src).convert("RGB")
w, h = im.size
th = int(w * 9 / 16)
top = int((h - th) * 0.35)
im = im.crop((0, top, w, top + th)).resize((1280, 720), Image.LANCZOS)
ycbcr = im.convert("YCbCr")
Y, Cb, Cr = ycbcr.split()
Cb = Cb.resize((640, 360), Image.BILINEAR)
Cr = Cr.resize((640, 360), Image.BILINEAR)

with open("scene.y4m", "wb") as f:
    f.write(b"YUV4MPEG2 W1280 H720 F5:1 Ip A1:1 C420jpeg\n")
    yb, cbb, crb = Y.tobytes(), Cb.tobytes(), Cr.tobytes()
    for _ in range(10):
        f.write(b"FRAME\n")
        f.write(yb)
        f.write(cbb)
        f.write(crb)
print("scene.y4m ready")
