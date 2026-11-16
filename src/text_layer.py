"""إعادة بناء طبقة النص المخفية في صفحة PDF الناتجة عن Tesseract.

المشكلة: Tesseract يكتب الكلمات العربية بمصفوفة معكوسة أفقياً (-1 0 0 1 Tm)
بترتيب منطقي. بعض القارئات (Adobe Acrobat، Edge الحديث...) تستخرج النص حسب
مواقع الحروف ثم تطبّق خوارزمية الاتجاه، فتظهر الكلمات المنسوخة مقلوبة الحروف.

الحل (نفس أسلوب ocrmypdf): نكتب كل كلمة بمصفوفة عادية في موضعها الفعلي، مع
عكس حروف الكلمات العربية (ترتيب بصري). عندها يرى المستخرِج حروفاً عربية
مرتبة من اليسار لليمين فيعكسها بخوارزمية الاتجاه، فيعود الترتيب الصحيح —
وهذا هو الشكل القياسي للنص العربي داخل ملفات PDF.

المواقع تُقرأ من ملف hOCR الذي ينتجه Tesseract لنفس الصورة.
"""

from __future__ import annotations

import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import pikepdf

_LINE_CLASSES = {"ocr_line", "ocr_caption", "ocr_header", "ocr_textfloat"}
_GLYPH_WIDTH = 0.5  # عرض كل رمز في خط GlyphLessFont (DW=500 / 1000)


@dataclass
class _Word:
    text: str
    x0: float
    x1: float


@dataclass
class _Line:
    bbox: tuple[float, float, float, float]
    baseline: tuple[float, float]
    size: float
    words: list[_Word]


def _title_props(title: str) -> dict[str, list[str]]:
    props: dict[str, list[str]] = {}
    for part in title.split(";"):
        bits = part.strip().split()
        if bits:
            props[bits[0]] = bits[1:]
    return props


def _bbox(props: dict[str, list[str]]) -> tuple[float, float, float, float] | None:
    vals = props.get("bbox")
    if not vals or len(vals) != 4:
        return None
    return tuple(float(v) for v in vals)  # type: ignore[return-value]


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse_hocr(path: Path) -> list[_Line]:
    root = ET.parse(path).getroot()
    lines: list[_Line] = []
    for el in root.iter():
        if _local(el.tag) != "span" or el.get("class") not in _LINE_CLASSES:
            continue
        props = _title_props(el.get("title", ""))
        bbox = _bbox(props)
        if bbox is None:
            continue
        base = props.get("baseline", ["0", "0"])
        try:
            baseline = (float(base[0]), float(base[1]))
        except (IndexError, ValueError):
            baseline = (0.0, 0.0)
        try:
            size = float(props["x_size"][0])
        except (KeyError, IndexError, ValueError):
            size = bbox[3] - bbox[1]
        words: list[_Word] = []
        for w in el.iter():
            if _local(w.tag) != "span" or w.get("class") != "ocrx_word":
                continue
            wb = _bbox(_title_props(w.get("title", "")))
            text = "".join(w.itertext()).strip()
            if wb and text:
                words.append(_Word(text, wb[0], wb[2]))
        if words:
            words.sort(key=lambda wd: wd.x0)  # ترتيب بصري من اليسار لليمين
            lines.append(_Line(bbox, baseline, size, words))
    return lines


def _is_rtl(text: str) -> bool:
    for ch in text:
        d = unicodedata.bidirectional(ch)
        if d in ("R", "AL"):
            return True
        if d == "L":
            return False
    return False


def _hex(text: str) -> str:
    return "".join(f"{ord(c):04X}" for c in text if ord(c) <= 0xFFFF)


def _glyphless_font(page: pikepdf.Page) -> str | None:
    fonts = page.obj.get("/Resources", {}).get("/Font", {})
    for name, font in fonts.items():
        if str(font.get("/BaseFont", "")) == "/GlyphLessFont":
            return name
    return None


def _build_text_ops(lines: list[_Line], scale: float, page_h: float, font: str) -> bytes:
    out = ["BT", "3 Tr"]
    for line in lines:
        lx0, _ly0, _lx1, ly1 = line.bbox
        slope, offset = line.baseline
        fs = max(1.0, line.size * scale)
        out.append(f"{font} {fs:.2f} Tf")
        for i, word in enumerate(line.words):
            text = word.text[::-1] if _is_rtl(word.text) else word.text
            hexed = _hex(text)
            if not hexed:
                continue
            n = len(hexed) // 4
            base_px = ly1 + slope * (word.x0 - lx0) + offset
            x = word.x0 * scale
            y = page_h - base_px * scale
            width = max(0.1, (word.x1 - word.x0) * scale)
            tz = 100.0 * width / (n * _GLYPH_WIDTH * fs)
            out.append(f"1 0 0 1 {x:.2f} {y:.2f} Tm {tz:.2f} Tz <{hexed}> Tj")
            if i + 1 < len(line.words):
                gap = max(0.1, (line.words[i + 1].x0 - word.x1) * scale)
                tz_space = 100.0 * gap / (_GLYPH_WIDTH * fs)
                out.append(f"1 0 0 1 {x + width:.2f} {y:.2f} Tm {tz_space:.2f} Tz <0020> Tj")
    out.append("ET")
    return ("\n".join(out) + "\n").encode("ascii")


def rewrite_text_layer(page_pdf: Path, hocr: Path) -> bool:
    """يستبدل طبقة نص Tesseract في page_pdf بطبقة مبنية من hOCR.
    يعيد False (ويترك الملف كما هو) إن تعذّر ذلك لأي سبب."""
    try:
        lines = _parse_hocr(hocr)
        with pikepdf.open(page_pdf, allow_overwriting_input=True) as pdf:
            page = pdf.pages[0]
            font = _glyphless_font(page)
            images = list(page.images.values())
            if font is None or not images:
                return False
            page_w = float(page.mediabox[2]) - float(page.mediabox[0])
            page_h = float(page.mediabox[3]) - float(page.mediabox[1])
            scale = page_w / float(images[0].Width)

            # نُبقي كل شيء عدا كتل النص (BT..ET) الأصلية — أي رسم الصورة
            kept = []
            in_text = False
            for operands, operator in pikepdf.parse_content_stream(page):
                op = str(operator)
                if op == "BT":
                    in_text = True
                    continue
                if op == "ET":
                    in_text = False
                    continue
                if not in_text:
                    kept.append((operands, operator))
            content = pikepdf.unparse_content_stream(kept) + b"\n"
            if lines:
                content += _build_text_ops(lines, scale, page_h, font)
            page.obj.Contents = pdf.make_stream(content)
            pdf.save(page_pdf)
        return True
    except Exception:
        return False

