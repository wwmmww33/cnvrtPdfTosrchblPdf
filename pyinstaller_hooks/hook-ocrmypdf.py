"""Hook مخصص لأن ocrmypdf يكتشف الإضافات المدمجة (builtin_plugins) ديناميكياً
عبر pkgutil.iter_modules، ويحتاج أيضاً بيانات التوزيعة (metadata) لبعض حزمه
المعتمِدة كي تعمل بشكل صحيح داخل حزمة PyInstaller."""

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

hiddenimports = collect_submodules("ocrmypdf.builtin_plugins")

datas = collect_data_files("ocrmypdf")
for pkg in (
    "ocrmypdf",
    "pikepdf",
    "pluggy",
    "pydantic",
    "pypdfium2",
    "img2pdf",
    "pdfminer-six",
    "pi-heif",
    "fpdf2",
    "deprecation",
    "packaging",
    "rich",
    "uharfbuzz",
    "pillow",
):
    try:
        datas += copy_metadata(pkg)
    except Exception:
        pass
