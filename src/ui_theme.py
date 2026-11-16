"""نظام التصميم للواجهة: لوحات الألوان (فاتح/داكن)، الخطوط، الأيقونات،
رسم الأشكال الدائرية الناعمة (عبر Pillow)، حفظ الإعدادات، وتلوين شريط
عنوان ويندوز. مستوحى من تصميم تطبيق OCR Snip."""

from __future__ import annotations

import ctypes
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageTk


@dataclass(frozen=True)
class Palette:
    is_dark: bool
    bg: str
    surface: str
    elevated: str
    track: str
    hover: str
    pressed: str
    border: str
    text: str
    muted: str
    accent: str
    accent_hover: str
    accent_pressed: str
    on_accent: str
    success: str
    warning: str
    danger: str


LIGHT = Palette(
    False,
    bg="#F3F5F9", surface="#FFFFFF", elevated="#FFFFFF", track="#E8ECF2",
    hover="#E4E8EF", pressed="#D8DDE6", border="#DCE1E9", text="#161A22",
    muted="#667085", accent="#3B6CF6", accent_hover="#2F5DE0", accent_pressed="#2550C7",
    on_accent="#FFFFFF", success="#16A34A", warning="#D97706", danger="#DC2626",
)

DARK = Palette(
    True,
    bg="#0E1015", surface="#171A21", elevated="#2C3240", track="#1C2029",
    hover="#252A35", pressed="#2E3442", border="#2A2F3A", text="#E9ECF2",
    muted="#8B94A7", accent="#5B83FF", accent_hover="#7096FF", accent_pressed="#4A72EE",
    on_accent="#FFFFFF", success="#34D399", warning="#FBBF24", danger="#F87171",
)

BRAND_END = "#8B5CF6"

# أيقونات Segoe Fluent Icons / Segoe MDL2 Assets
G_DOC = "\ue8a5"
G_FOLDER = "\ue838"
G_PLAY = "\ue768"
G_STOP = "\ue71a"
G_MOON = "\ue708"
G_SUN = "\ue706"
G_CHECK = "\ue73e"
G_SKIP = "\ue72a"
G_ERROR = "\ue783"
G_OPEN = "\ue8a7"
G_SEARCH = "\ue721"


class Theme:
    current: Palette = LIGHT

    @classmethod
    def set_dark(cls, dark: bool) -> None:
        cls.current = DARK if dark else LIGHT


def system_prefers_dark() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return value == 0
    except OSError:
        return False


def enable_dpi_awareness() -> None:
    """يجب استدعاؤها قبل إنشاء نافذة Tk، وإلا تبدو الواجهة ضبابية على
    الشاشات ذات التكبير (125% / 150%)."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _colorref(hex_color: str) -> int:
    r, g, b = hex_to_rgb(hex_color)
    return r | (g << 8) | (b << 16)


def apply_title_bar(window, palette: Palette) -> None:
    """يلوّن شريط العنوان الأصلي لويندوز ليطابق ثيم التطبيق (ويندوز 11)."""
    if sys.platform != "win32":
        return
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        dwm = ctypes.windll.dwmapi
        for attr, value in (
            (20, 1 if palette.is_dark else 0),  # DWMWA_USE_IMMERSIVE_DARK_MODE
            (35, _colorref(palette.bg)),  # DWMWA_CAPTION_COLOR
            (36, _colorref(palette.text)),  # DWMWA_TEXT_COLOR
        ):
            v = ctypes.c_int(value)
            dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:
        pass


# ------------------------------------------------------------------ colors
def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def blend(a: str, b: str, t: float) -> str:
    """يمزج اللون a نحو اللون b بنسبة t (0 = a، 1 = b)."""
    ra, ga, ba = hex_to_rgb(a)
    rb, gb, bb = hex_to_rgb(b)
    return "#{:02X}{:02X}{:02X}".format(
        int(ra + (rb - ra) * t), int(ga + (gb - ga) * t), int(ba + (bb - ba) * t)
    )


# ------------------------------------------------------------------- fonts
UI_FAMILY = "Segoe UI"
SEMIBOLD_FAMILY = "Segoe UI Semibold"
ICON_FAMILY = "Segoe MDL2 Assets"


def init_fonts(root) -> None:
    global SEMIBOLD_FAMILY, ICON_FAMILY
    from tkinter import font as tkfont

    families = set(tkfont.families(root))
    if SEMIBOLD_FAMILY not in families:
        SEMIBOLD_FAMILY = UI_FAMILY
    if "Segoe Fluent Icons" in families:
        ICON_FAMILY = "Segoe Fluent Icons"


def _icon_font_file() -> str | None:
    fonts_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for name in ("SegoeIcons.ttf", "segmdl2.ttf"):
        if (fonts_dir / name).exists():
            return str(fonts_dir / name)
    return None


# ------------------------------------------------------------ smooth shapes
_SS = 4  # عامل التنعيم (supersampling)
_cache: dict[tuple, ImageTk.PhotoImage] = {}


def rounded_image(
    w: int,
    h: int,
    radius: float,
    fill: str,
    bg: str,
    outline: str | None = None,
    gradient_to: str | None = None,
) -> ImageTk.PhotoImage:
    """صورة لمستطيل دائري الحواف ناعم (anti-aliased) فوق لون خلفية bg."""
    # قبل اكتمال التخطيط قد يكون الحجم 1×1؛ حد أدنى يمنع أخطاء الرسم
    w, h = max(4, int(w)), max(4, int(h))
    radius = min(radius, w / 2, h / 2)
    key = ("rr", w, h, round(radius, 1), fill, bg, outline, gradient_to)
    cached = _cache.get(key)
    if cached is not None:
        return cached

    W, H, R = w * _SS, h * _SS, radius * _SS
    img = Image.new("RGB", (W, H), bg)
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, W - 1, H - 1], R, fill=255)

    if gradient_to:
        layer = _diagonal_gradient(W, H, fill, gradient_to)
    else:
        layer = Image.new("RGB", (W, H), fill)
    if outline:
        border = Image.new("RGB", (W, H), outline)
        img.paste(border, (0, 0), mask)
        inner = Image.new("L", (W, H), 0)
        ImageDraw.Draw(inner).rounded_rectangle(
            [_SS, _SS, W - 1 - _SS, H - 1 - _SS], max(0, R - _SS), fill=255
        )
        img.paste(layer, (0, 0), inner)
    else:
        img.paste(layer, (0, 0), mask)

    photo = ImageTk.PhotoImage(img.resize((w, h), Image.LANCZOS))
    if len(_cache) > 400:
        _cache.clear()
    _cache[key] = photo
    return photo


def circle_image(d: int, fill: str, bg: str) -> ImageTk.PhotoImage:
    return rounded_image(d, d, d / 2, fill, bg)


def _diagonal_gradient(w: int, h: int, start: str, end: str) -> Image.Image:
    a, b = hex_to_rgb(start), hex_to_rgb(end)
    small = Image.new("RGB", (64, 64))
    px = small.load()
    for y in range(64):
        for x in range(64):
            t = (x + y) / 126
            px[x, y] = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
    return small.resize((w, h), Image.BILINEAR)


def app_icon_image(size: int = 64) -> Image.Image:
    """أيقونة التطبيق: مربع دائري متدرج (أزرق ← بنفسجي) مع رمز المستند."""
    S = size * _SS
    tile = _diagonal_gradient(S, S, LIGHT.accent, BRAND_END)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], S * 0.26, fill=255)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img.paste(tile, (0, 0), mask)
    font_file = _icon_font_file()
    if font_file:
        font = ImageFont.truetype(font_file, int(S * 0.5))
        draw = ImageDraw.Draw(img)
        draw.text((S / 2, S / 2), G_SEARCH, font=font, fill="white", anchor="mm")
    return img.resize((size, size), Image.LANCZOS)


# ---------------------------------------------------------------- settings
def _settings_path() -> Path:
    base = Path(os.environ.get("APPDATA") or Path.home())
    return base / "PDF2SearchablePortable" / "settings.json"


def load_settings() -> dict:
    try:
        return json.loads(_settings_path().read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_settings(data: dict) -> None:
    try:
        path = _settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
