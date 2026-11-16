"""محرك تحويل ملفات PDF و TIFF الممسوحة ضوئياً إلى PDF قابل للبحث (OCR).

خط أنابيب مباشر (Ghostscript لتفريغ الصفحات إلى صور + Tesseract للتعرف
الضوئي وإنتاج طبقة نص PDF لكل صفحة + pikepdf لدمج الصفحات) بدلاً من
الاعتماد على مكتبة ocrmypdf، التي تسبّبت إدارتها الداخلية للعمليات
المتوازية بتجميد الجهاز المستخدَم للتطوير أكثر من مرة حتى مع إعدادات
محافظة جداً (صفحة واحدة، عملية واحدة). الأدوات الثلاث هنا (Ghostscript
المباشر، Tesseract المباشر، pikepdf) اختُبرت منفردة وأثبتت أنها آمنة
وسريعة على نفس الجهاز.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

import pikepdf
from PIL import Image, ImageSequence
import pypdfium2 as pdfium

import vendor_setup
from text_layer import rewrite_text_layer

OUTPUT_SUFFIX = "_ocr"
SOURCE_EXTENSIONS = (".pdf", ".tif", ".tiff")
DEFAULT_DPI = 300
MIN_TEXT_LEN_FOR_SKIP = 20  # حد أدنى من الأحرف كي نعتبر الصفحة "فيها نص بالفعل"

# ويندوز يرفض عادة مسارات أطول من 260 حرفاً تقريباً (MAX_PATH) لأن أدوات
# مثل Tesseract و Ghostscript لا تدعم المسارات الطويلة، فنترك هامشاً.
WINDOWS_MAX_PATH = 259
WINDOWS_MAX_COMPONENT = 255
MIN_TRIMMED_STEM_LEN = 15
SAFE_INPUT_PATH_THRESHOLD = 220

_CREATE_NO_WINDOW = 0x08000000


@dataclass
class FileResult:
    source: Path
    output: Path | None
    status: str  # "done" | "skipped" | "error"
    message: str = ""


class EncryptedPdfError(Exception):
    pass


class InputFileError(Exception):
    pass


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
    قبل المعالجة، لأن Tesseract/Ghostscript قد تفشل بصمت على مسارات طويلة
    حتى لو كان الملف الناتج قصيراً."""
    if len(str(source)) <= SAFE_INPUT_PATH_THRESHOLD:
        return source
    tmp_dir = Path(tempfile.mkdtemp(prefix="ocrsrc_"))
    tmp_dirs.append(tmp_dir)
    safe_copy = tmp_dir / f"src{source.suffix.lower()}"
    shutil.copyfile(source, safe_copy)
    return safe_copy


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        capture_output=True,
        creationflags=_CREATE_NO_WINDOW,
        timeout=300,
    )


def _has_text_layer(pdf_path: Path) -> bool:
    """فحص سريع وآمن (pypdfium2 فقط، بلا Ghostscript/Tesseract): هل توجد
    كمية نص معقولة في الصفحة الأولى بالفعل؟"""
    try:
        doc = pdfium.PdfDocument(str(pdf_path))
        if len(doc) == 0:
            return False
        text = doc[0].get_textpage().get_text_range()
        return len(text.strip()) >= MIN_TEXT_LEN_FOR_SKIP
    except Exception:
        return False


def _extract_image_pages(image_path: Path, out_dir: Path) -> list[Path]:
    """يفرّغ صفحات صورة (TIFF متعدد الصفحات مثلاً) إلى ملفات PNG عبر Pillow.
    Ghostscript لا يقرأ ملفات الصور مباشرة، لذا لا نمرّ عبره هنا. نحافظ على
    دقة الصورة (DPI) كي يُنتج Tesseract صفحات PDF بالمقاس الصحيح."""
    try:
        img = Image.open(image_path)
    except Exception as exc:  # noqa: BLE001
        raise InputFileError(f"تعذّر فتح الصورة: {exc}") from exc

    pages: list[Path] = []
    with img:
        for i, frame in enumerate(ImageSequence.Iterator(img), start=1):
            dpi = frame.info.get("dpi") or img.info.get("dpi") or (DEFAULT_DPI, DEFAULT_DPI)
            try:
                dpi = tuple(int(round(float(v))) for v in dpi[:2])
            except (TypeError, ValueError):
                dpi = (DEFAULT_DPI, DEFAULT_DPI)
            if min(dpi) < 50:  # قيمة غير واقعية أو مفقودة
                dpi = (DEFAULT_DPI, DEFAULT_DPI)
            page = frame.copy()
            if page.mode not in ("1", "L", "RGB"):
                page = page.convert("RGB")
            out = out_dir / f"page-{i:03d}.png"
            page.save(out, dpi=dpi)
            pages.append(out)
    if not pages:
        raise InputFileError("الصورة لا تحتوي أي صفحة")
    return pages


def _rasterize(pdf_path: Path, out_dir: Path, dpi: int) -> list[Path]:
    vendor = vendor_setup.configure_environment()
    gs_exe = vendor.get("ghostscript") or "gswin64c.exe"
    pattern = out_dir / "page-%03d.png"
    result = _run([
        gs_exe, "-dNOPAUSE", "-dBATCH", "-dQUIET",
        "-sDEVICE=png16m", f"-r{dpi}", f"-sOutputFile={pattern}", str(pdf_path),
    ])
    pages = sorted(out_dir.glob("page-*.png"))
    if result.returncode != 0 or not pages:
        stderr = result.stderr.decode(errors="ignore")[:300]
        if "This file requires a password" in stderr or "password" in stderr.lower():
            raise EncryptedPdfError("الملف محمي بكلمة مرور")
        raise InputFileError(f"فشل تفريغ الصفحات: {stderr}")
    return pages


def _ocr_page(image_path: Path, out_stem: Path, languages: str) -> tuple[Path, str]:
    """يشغّل Tesseract على صورة صفحة واحدة، وينتج PDF (طبقة نص) + نص خام."""
    vendor = vendor_setup.configure_environment()
    tesseract_exe = vendor.get("tesseract") or "tesseract.exe"
    result = _run([
        tesseract_exe, str(image_path), str(out_stem), "-l", languages, "pdf", "txt", "hocr",
    ])
    page_pdf = out_stem.with_suffix(".pdf")
    page_txt = out_stem.with_suffix(".txt")
    page_hocr = out_stem.with_suffix(".hocr")
    if result.returncode != 0 or not page_pdf.exists():
        raise InputFileError(f"فشل التعرف الضوئي: {result.stderr.decode(errors='ignore')[:300]}")
    # طبقة Tesseract تجعل الكلمات العربية تُنسخ مقلوبة الحروف في Acrobat وغيره؛
    # نعيد بناءها بالترتيب القياسي (انظر text_layer.py). إن فشل ذلك نُبقي الأصلية.
    if page_hocr.exists():
        rewrite_text_layer(page_pdf, page_hocr)
    text = page_txt.read_text(encoding="utf-8", errors="ignore") if page_txt.exists() else ""
    return page_pdf, text


def _run_pipeline(
    source: Path,
    dest: Path,
    *,
    languages: str,
    force_ocr: bool,
    dpi: int,
    sidecar: Path | None,
) -> None:
    is_pdf = source.suffix.lower() == ".pdf"
    if is_pdf and not force_ocr and _has_text_layer(source):
        raise _PriorOcrFoundError("الملف يحتوي على طبقة نص/OCR بالفعل")

    with tempfile.TemporaryDirectory(prefix="ocrpages_") as tmp:
        tmp_dir = Path(tmp)
        if is_pdf:
            page_images = _rasterize(source, tmp_dir, dpi)
        else:
            page_images = _extract_image_pages(source, tmp_dir)

        page_pdfs: list[Path] = []
        texts: list[str] = []
        for i, img in enumerate(page_images, start=1):
            stem = tmp_dir / f"ocr-{i:03d}"
            page_pdf, text = _ocr_page(img, stem, languages)
            page_pdfs.append(page_pdf)
            texts.append(text)

        dest.parent.mkdir(parents=True, exist_ok=True)
        merged = pikepdf.new()
        try:
            for page_pdf in page_pdfs:
                with pikepdf.open(page_pdf) as part:
                    merged.pages.extend(part.pages)
            merged.save(str(dest))
        finally:
            merged.close()

        if sidecar:
            sidecar.parent.mkdir(parents=True, exist_ok=True)
            sidecar.write_text("\n\n".join(texts), encoding="utf-8")


class _PriorOcrFoundError(Exception):
    pass


def process_file(
    source: Path,
    *,
    languages: str = "ara+eng",
    suffix: str = OUTPUT_SUFFIX,
    force_ocr: bool = False,
    jobs: int | None = None,  # محفوظ للتوافق مع الاستدعاءات القديمة، غير مُستخدَم
    dpi: int = DEFAULT_DPI,
) -> FileResult:
    dest = safe_output_path(source, suffix)
    tmp_dirs: list[Path] = []
    try:
        work_source = _safe_input_copy(source, tmp_dirs)
        _run_pipeline(work_source, dest, languages=languages, force_ocr=force_ocr, dpi=dpi, sidecar=None)
        return FileResult(source, dest, "done")
    except _PriorOcrFoundError as exc:
        return FileResult(source, None, "skipped", str(exc))
    except EncryptedPdfError as exc:
        return FileResult(source, None, "error", str(exc))
    except InputFileError as exc:
        return FileResult(source, None, "error", str(exc))
    except Exception as exc:  # noqa: BLE001 - نريد الاستمرار مهما كان الخطأ
        return FileResult(source, None, "error", f"{type(exc).__name__}: {exc}")
    finally:
        for tmp_dir in tmp_dirs:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def process_single(
    source: Path,
    dest: Path,
    *,
    languages: str = "ara+eng",
    force_ocr: bool = False,
    jobs: int | None = None,  # محفوظ للتوافق، غير مُستخدَم
    sidecar: Path | None = None,
    dpi: int = DEFAULT_DPI,
) -> FileResult:
    """يعالج ملفاً واحداً بمسار إدخال/إخراج صريحين — مخصص للاستدعاء البرمجي
    من تطبيق آخر (Node.js) بدلاً من وضع مسح المجلد."""
    tmp_dirs: list[Path] = []
    try:
        work_source = _safe_input_copy(source, tmp_dirs)
        _run_pipeline(work_source, dest, languages=languages, force_ocr=force_ocr, dpi=dpi, sidecar=sidecar)
        return FileResult(source, dest, "done")
    except _PriorOcrFoundError as exc:
        return FileResult(source, None, "skipped", str(exc))
    except EncryptedPdfError as exc:
        return FileResult(source, None, "error", str(exc))
    except InputFileError as exc:
        return FileResult(source, None, "error", str(exc))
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
