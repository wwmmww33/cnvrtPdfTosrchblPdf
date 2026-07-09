"""ينشئ ملف TIFF متعدد الصفحات بنص عربي لاختبار خط أنابيب تحويل TIFF."""

import arabic_reshaper
from bidi.algorithm import get_display
from PIL import Image, ImageDraw, ImageFont

font = ImageFont.truetype(r"C:\Windows\Fonts\tahoma.ttf", 40)

PAGES_TEXT = [
    ["الصفحة الأولى من ملف تيف", "اختبار متعدد الصفحات"],
    ["الصفحة الثانية", "نص عربي إضافي للتأكد من الترقيم"],
    ["الصفحة الثالثة والأخيرة", "نهاية الاختبار"],
]

frames = []
for lines in PAGES_TEXT:
    img = Image.new("RGB", (1200, 400), "white")
    draw = ImageDraw.Draw(img)
    y = 60
    for line in lines:
        reshaped = arabic_reshaper.reshape(line)
        bidi_text = get_display(reshaped)
        w = draw.textlength(bidi_text, font=font)
        draw.text((1150 - w, y), bidi_text, font=font, fill="black")
        y += 100
    frames.append(img)

frames[0].save(
    "test_multipage.tiff",
    save_all=True,
    append_images=frames[1:],
    compression="tiff_deflate",
)
print(f"تم إنشاء test_multipage.tiff بعدد {len(frames)} صفحات")
