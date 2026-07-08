# محوّل PDF إلى ملفات قابلة للبحث

تطبيق ويندوز محمول (Portable) يحوّل ملفات PDF الممسوحة ضوئياً إلى ملفات PDF
قابلة للبحث والنسخ، مع دعم اللغة العربية. يكفي اختيار مجلد، ويقوم التطبيق
بمعالجة كل ملفات PDF بداخله وداخل المجلدات الفرعية، ويحفظ نسخة جديدة قابلة
للبحث بجانب كل ملف أصلي (بنفس الاسم + `_ocr`).

يعتمد التطبيق على [ocrmypdf](https://ocrmypdf.readthedocs.io/) مع محرك
Tesseract OCR للتعرف على النصوص و Ghostscript لمعالجة الصفحات، وكلاهما مرفق
داخل التطبيق نفسه (لا حاجة لتثبيت أي شيء على الجهاز المستهدف).

## الاستخدام (بعد البناء)

1. انسخ ملف `dist\PDF2SearchablePortable.exe` (ملف واحد فقط) إلى أي مكان أو أي جهاز.
2. شغّل `PDF2SearchablePortable.exe`. أول تشغيل قد يستغرق بضع ثوانٍ إضافية لأن
   التطبيق يستخرج نفسه إلى مجلد مؤقت قبل فتح الواجهة.
3. اضغط "استعراض..." واختر المجلد الذي يحتوي ملفات PDF.
4. اختر اللغة (الافتراضي: العربية + الإنجليزية) واضغط "بدء التحويل".
5. ستظهر الملفات الناتجة بجانب كل ملف أصلي باسم `اسم_الملف_ocr.pdf`.

يمكن أيضاً تشغيله من سطر الأوامر بدون واجهة:
```
PDF2SearchablePortable.exe "C:\path\to\folder"
```
وسيُنشئ ملف `conversion_log.txt` داخل المجلد يلخّص نتيجة كل ملف.

## هيكل المشروع

```
src/            كود التطبيق (Python)
  app.py          الواجهة الرسومية (Tkinter) ونقطة الدخول
  ocr_engine.py   منطق البحث عن الملفات وتشغيل ocrmypdf
  vendor_setup.py يهيئ PATH ليجد Tesseract/Ghostscript المرفقين
vendor/         نسخ محمولة من Tesseract OCR (مع بيانات العربية) و Ghostscript
pyinstaller_hooks/  hook مخصص لازم كي يعمل ocrmypdf بشكل صحيح عند التحزيم
scripts/
  setup_vendor.ps1  يُنزّل ويجهّز مجلد vendor من الصفر (لتحديث الإصدارات)
  build.ps1         يبني نسخة PyInstaller المحمولة في dist\
  make_test_pdf.py  ينشئ ملف PDF تجريبي بنص عربي لاختبار خط الأنابيب
  smoke_test.py     اختبار سريع لمحرك OCR بدون تشغيل الواجهة
```

## إعادة البناء من الصفر

يتطلب Python 3.10+ على ويندوز.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# فقط إن كان مجلد vendor فارغاً أو تريد تحديث الأدوات:
powershell -ExecutionPolicy Bypass -File scripts\setup_vendor.ps1

powershell -ExecutionPolicy Bypass -File scripts\build.ps1
```

الناتج النهائي: ملف واحد `dist\PDF2SearchablePortable.exe` (حجمه تقريباً
190 ميجابايت، معظمه محرك Tesseract و Ghostscript والمكتبات المطلوبة
لتشغيلهما). عند كل تشغيل يستخرج التطبيق نفسه مؤقتاً إلى مجلد فرعي داخل
`%TEMP%` وينظّفه تلقائياً عند الإغلاق الطبيعي.

## ملاحظات مهمة

- **جودة LSTM Fast**: بيانات اللغة العربية المستخدمة هي نسخة `tessdata_fast`
  (أسرع وأصغر حجماً). لدقة أعلى (خصوصاً للنصوص الصعبة) يمكن استبدال
  `vendor\tesseract\tessdata\ara.traineddata` بنسخة
  [`tessdata_best`](https://github.com/tesseract-ocr/tessdata_best) قبل البناء.
- **الملفات المحمية بكلمة مرور** يتم تخطيها مع رسالة خطأ واضحة في السجل.
- **الملفات التي تحتوي طبقة نص أصلاً** يتم تخطيها افتراضياً (خيار "إعادة
  تحويل الملفات التي تحتوي طبقة نص أصلاً" في الواجهة يجبر إعادة المعالجة).
- التطبيق لا يستبدل الملف الأصلي أبداً؛ فقط يضيف نسخة جديدة بجانبه.
- عند تشغيل `scripts\setup_vendor.ps1` سيُطلب إذن المدير (UAC) مؤقتاً فقط
  لاستخراج ملفات Tesseract/Ghostscript، ثم تتم إزالة أي أثر تثبيت من الجهاز.
