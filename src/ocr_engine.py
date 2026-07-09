"""محرك تحويل ملفات PDF و TIFF الممسوحة ضوئياً إلى PDF قابل للبحث (OCR)."""

from __future__ import annotations

import io
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

import img2pdf
import ocrmypdf
from ocrmypdf.exceptions import (
    EncryptedPdfError,
    InputFileError,
    PriorOcrFoundError,
    TaggedPDFError,
)

OUTPUT_SUFFIX = "_ocr"
SOURCE_EXTENSIONS = (".pdf", ".tif", ".tiff")

# ويندوز يرفض عادة مسارات أطول من 260 حرفاً تقريباً (MAX_PATH) لأن أدوات
# مثل Tesseract و Ghostscript و qpdf لا تدعم المسارات الطويلة، فنترك هامشاً.
WINDOWS_MAX_PATH = 259
# NTFS يحدّ اسم أي ملف أو مجلد بحد ذاته بـ255 حرفاً، بلا أي إمكانية لتجاوزه
# (خلافاً لحد المسار الكامل)؛ هذا هو السبب الفعلي لفشل تحويل الملفات ذات
# الأسماء الطويلة جداً عند إضافة لاحقة "_ocr".
WINDOWS_MAX_COMPONENT = 255
MIN_TRIMMED_STEM_LEN = 15
SAFE_INPUT_PATH_THRESHOLD = 220


@dataclass
class FileResult:
    source: Path
    output: Path | None
    status: str  # "done" | "skipped" | "error"
    message: str = ""


def is_own_output(path: Path, suffix: str = OUTPUT_SUFFIX) -> bool:
    return path.suffix.lower() == ".pdf" and path.stem.endswith(suffix)


def find_source_files(root: Path, suffix: str = OUTPUT_SUFFIX) -> list[Path]:
    """يبحث بشكل تكراري عن ملفات PDF و TIFF داخل المجلد والمجلدات الفرعية،
    مستثنياً الملفات التي أنتجها التطبيق نفسه في تشغيل سابق."""
    results = [
        p
        for p in root.rglob("*")
        if p.is_file()
        and p.suffix.lower() in SOURCE_EXTENSIONS
        and not is_own_output(p, suffix)
    ]
    return sorted(results)


def safe_output_path(source: Path, suffix: str = OUTPUT_SUFFIX) -> Path:
    """يبني مسار الملف الناتج بجانب الأصل. إن كان المسار الكامل سيتجاوز حد
    ويندوز لطول المسار، يُقتَصّ اسم الملف تلقائياً بدل فشل التحويل بصمت،
    مع تفادي تصادم الأسماء بعد الاقتصاص."""
    parent = source.parent
    stem = source.stem
    candidate = parent / f"{stem}{suffix}.pdf"

    path_overflow = len(str(candidate)) - WINDOWS_MAX_PATH
    name_overflow = len(candidate.name) - WINDOWS_MAX_COMPONENT
    overflow = max(path_overflow, name_overflow)
    if overflow > 0:
        trimmed_len = max(len(stem) - overflow, MIN_TRIMMED_STEM_LEN)
        stem = stem[:trimmed_len].rstrip()
        candidate = parent / f"{stem}{suffix}.pdf"

    final = candidate
    counter = 1
    while final.exists() and final != source:
        final = parent / f"{stem}{suffix}{counter}.pdf"
        counter += 1
    return final


def _safe_input_copy(source: Path, tmp_dirs: list[Path]) -> Path:
    """إن كان مسار الملف الأصلي طويلاً جداً، ينسخه إلى مجلد مؤقت باسم قصير
    قبل المعالجة، لأن Tesseract/Ghostscript/qpdf قد تفشل بصمت على مسارات
    طويلة حتى لو كان الملف الناتج قصيراً."""
    if len(str(source)) <= SAFE_INPUT_PATH_THRESHOLD:
        return source
    tmp_dir = Path(tempfile.mkdtemp(prefix="ocrsrc_"))
    tmp_dirs.append(tmp_dir)
    safe_copy = tmp_dir / f"src{source.suffix.lower()}"
    shutil.copyfile(source, safe_copy)
    return safe_copy


def _run_ocr(input_arg, dest: Path, languages: str, force_ocr: bool, jobs: int | None) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    ocrmypdf.ocr(
        input_arg,
        str(dest),
        language=languages,
        deskew=True,
        rotate_pages=True,
        skip_text=not force_ocr,
        force_ocr=force_ocr,
        optimize=1,
        jobs=jobs or (os.cpu_count() or 2),
        use_threads=True,
        progress_bar=False,
    )


def process_file(
    source: Path,
    *,
    languages: str = "ara+eng",
    suffix: str = OUTPUT_SUFFIX,
    force_ocr: bool = False,
    jobs: int | None = None,
) -> FileResult:
    dest = safe_output_path(source, suffix)
    tmp_dirs: list[Path] = []
    try:
        work_source = _safe_input_copy(source, tmp_dirs)
        if work_source.suffix.lower() == ".pdf":
            input_arg: str | io.BytesIO = str(work_source)
        else:
            try:
                input_arg = io.BytesIO(img2pdf.convert(str(work_source)))
            except Exception as exc:  # noqa: BLE001
                return FileResult(
                    source, None, "error", f"فشل تحويل الصورة إلى PDF: {exc}"
                )
        _run_ocr(input_arg, dest, languages, force_ocr, jobs)
        return FileResult(source, dest, "done")
    except PriorOcrFoundError:
        return FileResult(
            source, None, "skipped", "الملف يحتوي على طبقة نص/OCR بالفعل"
        )
    except EncryptedPdfError:
        return FileResult(source, None, "error", "الملف محمي بكلمة مرور")
    except TaggedPDFError:
        return FileResult(source, None, "error", "ملف PDF من نوع Tagged غير مدعوم")
    except InputFileError as exc:
        return FileResult(source, None, "error", f"ملف غير صالح: {exc}")
    except Exception as exc:  # noqa: BLE001 - نريد الاستمرار مهما كان الخطأ
        return FileResult(source, None, "error", f"{type(exc).__name__}: {exc}")
    finally:
        for tmp_dir in tmp_dirs:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def process_folder(
    root: Path,
    *,
    languages: str = "ara+eng",
    suffix: str = OUTPUT_SUFFIX,
    force_ocr: bool = False,
    jobs: int | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> Iterator[FileResult]:
    """يعالج كل ملفات PDF و TIFF ضمن المجلد وفروعه، ويُرجع النتائج ملفاً تلو الآخر."""
    files = find_source_files(root, suffix)
    for source in files:
        if should_cancel and should_cancel():
            break
        yield process_file(
            source,
            languages=languages,
            suffix=suffix,
            force_ocr=force_ocr,
            jobs=jobs,
        )
