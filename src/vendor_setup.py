"""يهيئ متغيرات البيئة كي يجد ocrmypdf نسخ Tesseract و Ghostscript المرفقة مع التطبيق
بدلاً من البحث عنها كبرامج مثبتة على جهاز المستخدم."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_CREATE_NO_WINDOW = 0x08000000


def _suppress_console_windows() -> None:
    """يمنع ظهور نوافذ سوداء (console) عند استدعاء tesseract.exe و
    gswin64c.exe عبر subprocess، فتطبيقنا نافذة رسومية بلا console خاص به،
    ودون هذا فإن ويندوز يفتح نافذة console منفصلة لكل استدعاء عملية."""
    if sys.platform != "win32":
        return
    original_init = subprocess.Popen.__init__
    if getattr(original_init, "_no_window_patch", False):
        return

    def patched_init(self, *args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | _CREATE_NO_WINDOW
        original_init(self, *args, **kwargs)

    patched_init._no_window_patch = True  # type: ignore[attr-defined]
    subprocess.Popen.__init__ = patched_init


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


def _find_vendor_root() -> Path | None:
    base = _base_dir()
    for candidate in (base / "vendor", base):
        if (candidate / "tesseract" / "tesseract.exe").exists():
            return candidate
    return None


def configure_environment() -> dict[str, str]:
    """يضيف مسارات tesseract و ghostscript المرفقة إلى PATH.

    يعيد قاموساً يحتوي على المسارات المكتشفة، مفيد لعرضها في الواجهة
    عند التشخيص أو إن لم يتم العثور على الأدوات.
    """
    _suppress_console_windows()
    vendor_root = _find_vendor_root()
    info = {"tesseract": "", "ghostscript": "", "tessdata": ""}
    if vendor_root is None:
        return info

    tesseract_dir = vendor_root / "tesseract"
    gs_bin_dir = vendor_root / "gs" / "bin"
    tessdata_dir = tesseract_dir / "tessdata"

    path_parts = [str(tesseract_dir)]
    if gs_bin_dir.exists():
        path_parts.append(str(gs_bin_dir))
    os.environ["PATH"] = os.pathsep.join(path_parts + [os.environ.get("PATH", "")])

    if tessdata_dir.exists():
        os.environ["TESSDATA_PREFIX"] = str(tessdata_dir)
        info["tessdata"] = str(tessdata_dir)

    if (tesseract_dir / "tesseract.exe").exists():
        info["tesseract"] = str(tesseract_dir / "tesseract.exe")
    if (gs_bin_dir / "gswin64c.exe").exists():
        info["ghostscript"] = str(gs_bin_dir / "gswin64c.exe")

    return info
