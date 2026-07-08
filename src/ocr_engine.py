"""محرك تحويل ملفات PDF إلى نسخ قابلة للبحث (OCR)."""

from __future__ import annotations

import os
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

import ocrmypdf
from ocrmypdf.exceptions import (
    EncryptedPdfError,
    InputFileError,
    PriorOcrFoundError,
    TaggedPDFError,
)

OUTPUT_SUFFIX = "_ocr"


@dataclass
class FileResult:
    source: Path
    output: Path | None
    status: str  # "done" | "skipped" | "error"
    message: str = ""


def is_own_output(path: Path, suffix: str = OUTPUT_SUFFIX) -> bool:
    return path.stem.endswith(suffix)


def find_pdfs(root: Path, suffix: str = OUTPUT_SUFFIX) -> list[Path]:
    """يبحث بشكل تكراري عن كل ملفات PDF داخل المجلد والمجلدات الفرعية،
    مستثنياً الملفات التي أنتجها التطبيق نفسه في تشغيل سابق."""
    results = []
    for path in root.rglob("*.pdf"):
        if path.is_file() and not is_own_output(path, suffix):
            results.append(path)
    return sorted(results)


def output_path_for(source: Path, suffix: str = OUTPUT_SUFFIX) -> Path:
    return source.with_name(f"{source.stem}{suffix}{source.suffix}")


def process_file(
    source: Path,
    *,
    languages: str = "ara+eng",
    suffix: str = OUTPUT_SUFFIX,
    force_ocr: bool = False,
    jobs: int | None = None,
) -> FileResult:
    dest = output_path_for(source, suffix)
    try:
        ocrmypdf.ocr(
            str(source),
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


def process_folder(
    root: Path,
    *,
    languages: str = "ara+eng",
    suffix: str = OUTPUT_SUFFIX,
    force_ocr: bool = False,
    jobs: int | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> Iterator[FileResult]:
    """يعالج كل ملفات PDF ضمن المجلد وفروعه، ويُرجع النتائج ملفاً تلو الآخر."""
    files = find_pdfs(root, suffix)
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
