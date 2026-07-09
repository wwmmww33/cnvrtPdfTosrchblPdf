"""محرك تحويل ملفات TIFF (بما فيها متعددة الصفحات) إلى PDF قابل للبحث.

يحوّل كل ملف TIFF إلى PDF (صفحة واحدة لكل إطار في حال TIFF متعدد الصفحات)
عبر img2pdf، ثم يمرّره على ocrmypdf لإضافة طبقة نص قابلة للبحث، ويحفظ الناتج
في مسار مرآة لهيكل المجلدات الأصلي تحت مجلد وجهة (سطح المكتب افتراضياً).
"""

from __future__ import annotations

import io
import os
from dataclasses import dataclass
from pathlib import Path

import img2pdf
import ocrmypdf
from ocrmypdf.exceptions import EncryptedPdfError, InputFileError

TIFF_EXTENSIONS = (".tif", ".tiff")


@dataclass
class TiffResult:
    source: Path
    output: Path | None
    status: str  # "done" | "error"
    message: str = ""


def desktop_dir() -> Path:
    return Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"


def find_tiffs(root: Path) -> list[Path]:
    """يبحث بشكل تكراري عن كل ملفات TIFF داخل المجلد والمجلدات الفرعية."""
    results = [
        p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in TIFF_EXTENSIONS
    ]
    return sorted(results)


def output_path_for(source: Path, search_root: Path, dest_root: Path) -> Path:
    """يحافظ على اسم المجلد المختار وكل المجلدات الفرعية تحت مجلد الوجهة."""
    rel = source.relative_to(search_root.parent)
    return (dest_root / rel).with_suffix(".pdf")


def process_tiff(
    source: Path,
    search_root: Path,
    *,
    dest_root: Path | None = None,
    languages: str = "ara+eng",
    jobs: int | None = None,
) -> TiffResult:
    dest_root = dest_root or desktop_dir()
    dest = output_path_for(source, search_root, dest_root)

    try:
        pdf_bytes = img2pdf.convert(str(source))
    except Exception as exc:  # noqa: BLE001
        return TiffResult(source, None, "error", f"فشل تحويل الصورة إلى PDF: {exc}")

    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        ocrmypdf.ocr(
            io.BytesIO(pdf_bytes),
            str(dest),
            language=languages,
            deskew=True,
            rotate_pages=True,
            optimize=1,
            jobs=jobs or (os.cpu_count() or 2),
            use_threads=True,
            progress_bar=False,
        )
        return TiffResult(source, dest, "done")
    except EncryptedPdfError:
        return TiffResult(source, None, "error", "الملف محمي بكلمة مرور")
    except InputFileError as exc:
        return TiffResult(source, None, "error", f"ملف غير صالح: {exc}")
    except Exception as exc:  # noqa: BLE001
        return TiffResult(source, None, "error", f"{type(exc).__name__}: {exc}")
