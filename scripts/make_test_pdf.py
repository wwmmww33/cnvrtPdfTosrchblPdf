"""ينشئ ملف PDF تجريبي (صورة فقط، بدون طبقة نص) يحتوي على نص عربي،
لاختبار خط أنابيب التعرف الضوئي على الحروف."""

import img2pdf
import arabic_reshaper
from bidi.algorithm import get_display
from PIL import Image, ImageDraw, ImageFont

TEXT_LINES = [
    "هذا ملف اختبار لتحويل ملفات PDF إلى نسخة قابلة للبحث",
    "التعرف الضوئي على الحروف العربية يعمل بنجاح",
    "مرحباً بكم في تطبيق تحويل الملفات",
]

font = ImageFont.truetype(r"C:\Windows\Fonts\tahoma.ttf", 40)
img = Image.new("RGB", (1200, 400), "white")
draw = ImageDraw.Draw(img)

y = 40
for line in TEXT_LINES:
    reshaped = arabic_reshaper.reshape(line)
    bidi_text = get_display(reshaped)
    w = draw.textlength(bidi_text, font=font)
    draw.text((1150 - w, y), bidi_text, font=font, fill="black")
    y += 100

img_path = "test_input.png"
img.save(img_path)

pdf_bytes = img2pdf.convert(img_path)
with open("test_input.pdf", "wb") as f:
    f.write(pdf_bytes)

print("تم إنشاء test_input.pdf")
