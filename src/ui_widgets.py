"""عناصر واجهة عصرية مرسومة يدوياً فوق Tkinter (أزرار دائرية، مفتاح تبديل،
تحكم مقسّم، بطاقات، شريط حالة...). كل عنصر يملك retheme() تُستدعى عند
تبديل الوضع الفاتح/الداكن."""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from typing import Callable

import ui_bidi
import ui_theme as ut
from ui_theme import Theme

SCALE = 1.0


def S(v: float) -> int:
    """يحوّل قيمة بكسل (على أساس 96 DPI) إلى بكسلات الشاشة الفعلية."""
    return int(round(v * SCALE))


def init_scale(root: tk.Misc) -> None:
    global SCALE
    SCALE = max(1.0, root.winfo_fpixels("1i") / 96.0)


def font(size: float = 10, semibold: bool = False) -> tkfont.Font:
    return tkfont.Font(family=ut.SEMIBOLD_FAMILY if semibold else ut.UI_FAMILY, size=-S(size * 4 / 3))


def icon_font(size: float = 11) -> tkfont.Font:
    return tkfont.Font(family=ut.ICON_FAMILY, size=-S(size * 4 / 3))


def _color(key: str) -> str:
    return getattr(Theme.current, key)


def retheme_tree(widget: tk.Misc) -> None:
    if hasattr(widget, "retheme"):
        widget.retheme()  # type: ignore[attr-defined]
    for child in widget.winfo_children():
        retheme_tree(child)


# ------------------------------------------------------------- plain parts
class TFrame(tk.Frame):
    def __init__(self, master, bg_key: str = "bg", **kw):
        super().__init__(master, bd=0, highlightthickness=0, **kw)
        self.bg_key = bg_key
        self.retheme()

    def retheme(self) -> None:
        self.configure(bg=_color(self.bg_key))


class TLabel(tk.Label):
    """تسمية تصحّح اتجاه النص المختلط؛ wrap=True تلفّ الأسطر حسب العرض."""

    def __init__(self, master, fg_key: str = "text", bg_key: str = "bg", wrap: bool = False, **kw):
        kw.setdefault("anchor", "e")
        kw.setdefault("justify", "right")
        self._raw = kw.pop("text", "")
        self._wrap = wrap
        self._width = 0
        super().__init__(master, bd=0, padx=0, pady=0, **kw)
        self.fg_key, self.bg_key = fg_key, bg_key
        if wrap:
            self.bind("<Configure>", self._on_resize)
        self._render()
        self.retheme()

    def set_text(self, text: str) -> None:
        self._raw = text
        self._render()

    def _on_resize(self, e) -> None:
        if abs(e.width - self._width) > 2:
            self._width = e.width
            self._render()

    def _render(self) -> None:
        if self._wrap and self._width > 20:
            f = tkfont.Font(font=self.cget("font"))
            text = ui_bidi.wrap(self._raw, f, self._width - 4)
        else:
            text = ui_bidi.visual(self._raw)
        self.configure(text=text)

    def retheme(self) -> None:
        self.configure(fg=_color(self.fg_key), bg=_color(self.bg_key))


class Divider(tk.Frame):
    def __init__(self, master, **kw):
        super().__init__(master, height=1, bd=0, highlightthickness=0, **kw)
        self.retheme()

    def retheme(self) -> None:
        self.configure(bg=Theme.current.border)


class _CanvasWidget(tk.Canvas):
    def __init__(self, master, bg_key: str = "bg", **kw):
        super().__init__(master, bd=0, highlightthickness=0, **kw)
        self.bg_key = bg_key
        self._images: list = []
        self.bind("<Configure>", lambda _e: self.redraw())

    @property
    def parent_bg(self) -> str:
        return _color(self.bg_key)

    def retheme(self) -> None:
        self.redraw()

    def redraw(self) -> None:
        self.configure(bg=self.parent_bg)
        self.delete("all")
        self._images.clear()
        self.draw(max(1, self.winfo_width()), max(1, self.winfo_height()))

    def draw(self, w: int, h: int) -> None:  # pragma: no cover - overridden
        pass

    def create_text(self, *args, **kw):  # type: ignore[override]
        """كل نص مرسوم على اللوحة يمر بتصحيح الاتجاه، ومع width يُلفّ يدوياً."""
        text = kw.get("text")
        if isinstance(text, str) and text:
            width = kw.pop("width", None)
            if width and isinstance(kw.get("font"), tkfont.Font):
                kw["text"] = ui_bidi.wrap(text, kw["font"], int(width))
            else:
                kw["text"] = ui_bidi.visual(text)
        return super().create_text(*args, **kw)

    def image(self, x: int, y: int, photo, anchor: str = "nw") -> None:
        self._images.append(photo)
        self.create_image(x, y, image=photo, anchor=anchor)


# ------------------------------------------------------------------ button
class ModernButton(_CanvasWidget):
    """variant: primary | secondary | ghost | danger"""

    def __init__(
        self,
        master,
        text: str = "",
        glyph: str = "",
        command: Callable[[], None] | None = None,
        variant: str = "secondary",
        width: int = 120,
        height: int = 40,
        bg_key: str = "bg",
        tooltip: str = "",
    ):
        super().__init__(master, bg_key=bg_key, width=S(width), height=S(height), cursor="hand2")
        self.text, self.glyph, self.variant, self.command = text, glyph, variant, command
        self._hover = self._pressed = False
        self._enabled = True
        self._font = font(10, semibold=True)
        self._icon = icon_font(11)
        self.bind("<Enter>", lambda _e: self._set(hover=True))
        self.bind("<Leave>", lambda _e: self._set(hover=False, pressed=False))
        self.bind("<ButtonPress-1>", lambda _e: self._set(pressed=True))
        self.bind("<ButtonRelease-1>", self._release)
        if tooltip:
            Tooltip(self, tooltip)

    def configure_button(self, *, text=None, glyph=None, variant=None, command=None) -> None:
        if text is not None:
            self.text = text
        if glyph is not None:
            self.glyph = glyph
        if variant is not None:
            self.variant = variant
        if command is not None:
            self.command = command
        self.redraw()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.configure(cursor="hand2" if enabled else "arrow")
        self.redraw()

    def _set(self, hover=None, pressed=None) -> None:
        if hover is not None:
            self._hover = hover
        if pressed is not None:
            self._pressed = pressed
        self.redraw()

    def _release(self, event) -> None:
        inside = 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height()
        was = self._pressed
        self._set(pressed=False)
        if was and inside and self._enabled and self.command:
            self.command()

    def _colors(self) -> tuple[str | None, str, str | None]:
        p, bg = Theme.current, self.parent_bg
        hover = self._hover and self._enabled
        pressed = self._pressed and self._enabled
        if self.variant in ("primary", "danger"):
            if self.variant == "primary":
                base, hov, prs = p.accent, p.accent_hover, p.accent_pressed
            else:
                base = p.danger
                hov = ut.blend(p.danger, "#000000", 0.08)
                prs = ut.blend(p.danger, "#000000", 0.16)
            fill = prs if pressed else hov if hover else base
            if not self._enabled:
                fill = ut.blend(base, bg, 0.5)
            return fill, p.on_accent, None
        if self.variant == "secondary":
            fill = p.pressed if pressed else p.hover if hover else p.track
            fore = p.text if self._enabled else ut.blend(p.muted, bg, 0.4)
            return fill, fore, None
        fill = p.pressed if pressed else p.hover if hover else None
        fore = p.text if self._enabled else ut.blend(p.muted, bg, 0.4)
        return fill, fore, None

    def draw(self, w: int, h: int) -> None:
        fill, fore, outline = self._colors()
        if fill:
            self.image(0, 0, ut.rounded_image(w, h, S(10), fill, self.parent_bg, outline))
        gap = S(8)
        tw = self._font.measure(self.text) if self.text else 0
        gw = self._icon.measure(self.glyph) if self.glyph else 0
        total = tw + gw + (gap if tw and gw else 0)
        x = (w - total) / 2
        cy = h / 2
        # ترتيب RTL: الأيقونة على اليمين ثم النص
        if self.text:
            self.create_text(x, cy, text=self.text, font=self._font, fill=fore, anchor="w")
        if self.glyph:
            self.create_text(x + total, cy + S(1), text=self.glyph, font=self._icon, fill=fore, anchor="e")


# ------------------------------------------------------------- segmented
class SegmentedControl(_CanvasWidget):
    def __init__(self, master, items: list[str], selected: int = 0,
                 on_change: Callable[[int], None] | None = None,
                 width: int = 300, height: int = 40, bg_key: str = "bg"):
        super().__init__(master, bg_key=bg_key, width=S(width), height=S(height), cursor="hand2")
        self.items, self.selected, self.on_change = items, selected, on_change
        self._hover = -1
        self._enabled = True
        self._font = font(9.5)
        self._bold = font(9.5, semibold=True)
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda _e: self._hover_to(-1))
        self.bind("<Button-1>", self._click)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.redraw()

    def _index_at(self, x: int) -> int:
        w = self.winfo_width()
        n = len(self.items)
        seg = (w - S(8)) / n
        idx = int((w - S(4) - x) // seg)  # من اليمين لليسار
        return max(0, min(n - 1, idx))

    def _hover_to(self, i: int) -> None:
        if i != self._hover:
            self._hover = i
            self.redraw()

    def _motion(self, e) -> None:
        self._hover_to(self._index_at(e.x))

    def _click(self, e) -> None:
        if not self._enabled:
            return
        i = self._index_at(e.x)
        if i != self.selected:
            self.selected = i
            self.redraw()
            if self.on_change:
                self.on_change(i)

    def draw(self, w: int, h: int) -> None:
        p = Theme.current
        self.image(0, 0, ut.rounded_image(w, h, S(10), p.track, self.parent_bg))
        n = len(self.items)
        pad = S(4)
        seg = (w - 2 * pad) / n
        for i, label in enumerate(self.items):
            right = w - pad - i * seg
            left = right - seg
            if i == self.selected:
                pill_bg = p.elevated if p.is_dark else p.surface
                self.image(int(left), pad, ut.rounded_image(
                    int(seg), h - 2 * pad, S(8), pill_bg, p.track, outline=None if p.is_dark else p.border))
                fore, f = p.text, self._bold
            else:
                fore = p.text if (i == self._hover and self._enabled) else p.muted
                f = self._font
            if not self._enabled:
                fore = ut.blend(fore, p.track, 0.4)
            self.create_text((left + right) / 2, h / 2, text=label, font=f, fill=fore)


# ------------------------------------------------------------------ toggle
class ToggleSwitch(_CanvasWidget):
    def __init__(self, master, text: str, value: bool = False,
                 on_change: Callable[[bool], None] | None = None,
                 bg_key: str = "bg", height: int = 40):
        self._font = font(9.5)
        width = self._font.measure(text) / SCALE + 60
        super().__init__(master, bg_key=bg_key, width=S(width), height=S(height), cursor="hand2")
        self.text, self.value, self.on_change = text, value, on_change
        self._enabled = True
        self._hover = False
        self.bind("<Button-1>", self._toggle)
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))

    def _set_hover(self, v: bool) -> None:
        self._hover = v
        self.redraw()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.redraw()

    def _toggle(self, _e=None) -> None:
        if not self._enabled:
            return
        self.value = not self.value
        self.redraw()
        if self.on_change:
            self.on_change(self.value)

    def draw(self, w: int, h: int) -> None:
        p, bg = Theme.current, self.parent_bg
        tw, th = S(40), S(22)
        x0, y0 = w - tw, (h - th) // 2
        if self.value:
            track = p.accent_hover if self._hover else p.accent
        else:
            track = p.pressed if self._hover else ut.blend(p.border, p.muted, 0.25)
        if not self._enabled:
            track = ut.blend(track, bg, 0.5)
        self.image(x0, y0, ut.rounded_image(tw, th, th / 2, track, bg))
        knob = th - S(6)
        kx = x0 + (tw - knob - S(3) if self.value else S(3))
        self.image(kx, y0 + S(3), ut.circle_image(knob, "#FFFFFF", track))
        fore = p.text if self._enabled else ut.blend(p.muted, bg, 0.4)
        self.create_text(x0 - S(10), h / 2, text=self.text, font=self._font, fill=fore, anchor="e")


# -------------------------------------------------------------------- card
class Card(_CanvasWidget):
    """بطاقة بحواف دائرية. ضع العناصر داخل card.inner.
    expand=False: ارتفاع البطاقة يتبع محتواها."""

    def __init__(self, master, padding: int = 16, expand: bool = False, bg_key: str = "bg"):
        super().__init__(master, bg_key=bg_key, height=S(60))
        self.pad = S(padding)
        self.expand = expand
        self.inner = TFrame(self, bg_key="surface")
        self._win = None
        self.inner.bind("<Configure>", self._inner_changed)

    def _inner_changed(self, _e=None) -> None:
        if not self.expand:
            want = self.inner.winfo_reqheight() + 2 * self.pad
            if abs(want - self.winfo_height()) > 1:
                self.configure(height=want)

    def draw(self, w: int, h: int) -> None:
        p = Theme.current
        self.image(0, 0, ut.rounded_image(w, h, S(14), p.surface, self.parent_bg, outline=p.border))
        self._win = self.create_window(self.pad, self.pad, window=self.inner, anchor="nw",
                                       width=max(1, w - 2 * self.pad))
        if self.expand:
            self.itemconfigure(self._win, height=max(1, h - 2 * self.pad))


# ------------------------------------------------------------------ header
class HeaderBar(_CanvasWidget):
    def __init__(self, master, title: str, subtitle: str, height: int = 76):
        super().__init__(master, bg_key="bg", height=S(height))
        self.title, self.subtitle = title, subtitle
        self._title_font = font(15, semibold=True)
        self._sub_font = font(9.5)
        self._icon = icon_font(16)

    def draw(self, w: int, h: int) -> None:
        p = Theme.current
        tile = S(44)
        x1 = w - S(20)
        y = (h - tile) // 2
        self.image(x1 - tile, y, ut.rounded_image(tile, tile, S(12), p.accent, p.bg,
                                                  gradient_to=ut.BRAND_END))
        self.create_text(x1 - tile / 2, h / 2 + S(1), text=ut.G_SEARCH, font=self._icon, fill="#FFFFFF")
        tx = x1 - tile - S(14)
        self.create_text(tx, h / 2 - S(10), text=self.title, font=self._title_font, fill=p.text, anchor="e")
        self.create_text(tx, h / 2 + S(13), text=self.subtitle, font=self._sub_font, fill=p.muted, anchor="e")


# ---------------------------------------------------------------- progress
class ProgressLine(_CanvasWidget):
    """شريط تقدم رفيع: جزء ممتلئ (محدد) + موجة متحركة أثناء العمل."""

    def __init__(self, master, bg_key: str = "surface", height: int = 6):
        super().__init__(master, bg_key=bg_key, height=S(height))
        self.value = 0.0
        self.maximum = 1.0
        self._running = False
        self._phase = 0.0
        self._job = None

    def set(self, value: float, maximum: float | None = None) -> None:
        self.value = value
        if maximum is not None:
            self.maximum = max(1.0, maximum)
        self.redraw()

    @property
    def running(self) -> bool:
        return self._running

    @running.setter
    def running(self, value: bool) -> None:
        self._running = value
        if value and self._job is None:
            self._tick()
        elif not value and self._job is not None:
            self.after_cancel(self._job)
            self._job = None
            self.redraw()

    def _tick(self) -> None:
        self._phase = (self._phase + 0.012) % 1.0
        self.redraw()
        self._job = self.after(16, self._tick)

    def draw(self, w: int, h: int) -> None:
        p = Theme.current
        cy = h / 2
        r = h / 2
        self.create_line(r, cy, w - r, cy, width=h, capstyle="round", fill=p.track)
        frac = min(1.0, self.value / self.maximum)
        fill_w = (w - 2 * r) * frac
        remaining_right = w - r - fill_w
        if self._running and remaining_right > r:
            t = self._phase
            t = 2 * t * t if t < 0.5 else 1 - ((-2 * t + 2) ** 2) / 2
            seg = (remaining_right - r) * 0.35
            x = remaining_right - t * (remaining_right - r + seg)
            a, b = max(r, x), min(remaining_right, x + seg)
            if b > a:
                self.create_line(a, cy, b, cy, width=h, capstyle="round",
                                 fill=ut.blend(p.accent, p.track, 0.55))
        if frac > 0:
            # يمتلئ من اليمين لليسار (RTL)
            self.create_line(w - r - fill_w, cy, w - r, cy, width=h, capstyle="round", fill=p.accent)


# -------------------------------------------------------------- status bar
class StatusBar(_CanvasWidget):
    KINDS = ("info", "busy", "success", "warning", "error")

    def __init__(self, master, height: int = 34):
        super().__init__(master, bg_key="bg", height=S(height))
        self.text, self.kind, self.footer = "", "info", ""
        self._font = font(9)

    def set_status(self, text: str, kind: str = "info") -> None:
        self.text, self.kind = text, kind
        self.redraw()

    def set_footer(self, footer: str) -> None:
        self.footer = footer
        self.redraw()

    def draw(self, w: int, h: int) -> None:
        p = Theme.current
        self.create_line(0, 0, w, 0, fill=p.border)
        dot = {"busy": p.accent, "success": p.success, "warning": p.warning,
               "error": p.danger}.get(self.kind, p.muted)
        d = S(8)
        dx = w - S(20) - d
        dy = (h - d) // 2
        halo = S(3)
        self.image(dx - halo, dy - halo, ut.circle_image(d + 2 * halo, ut.blend(dot, p.bg, 0.78), p.bg))
        self.image(dx, dy, ut.circle_image(d, dot, ut.blend(dot, p.bg, 0.78)))
        self.create_text(S(20), h / 2, text=self.footer, font=self._font, fill=p.muted, anchor="w")
        footer_w = self._font.measure(self.footer) + S(40)
        avail = dx - S(10) - footer_w
        text = self.text
        if avail > 0:
            while text and self._font.measure(text) > avail:
                text = text[:-2]
            if text != self.text:
                text = text.rstrip() + "…"
            self.create_text(dx - S(10), h / 2, text=text, font=self._font, fill=p.text, anchor="e")


# -------------------------------------------------------------- empty state
class EmptyState(_CanvasWidget):
    def __init__(self, master, glyph: str, title: str, hint: str,
                 on_click: Callable[[], None] | None = None):
        super().__init__(master, bg_key="surface", cursor="hand2" if on_click else "arrow")
        self.glyph, self.title, self.hint, self.on_click = glyph, title, hint, on_click
        self._hover = False
        self._title_font = font(12.5, semibold=True)
        self._font = font(9.5)
        self._icon = icon_font(22)
        if on_click:
            self.bind("<Button-1>", lambda _e: on_click())
            self.bind("<Enter>", lambda _e: self._set_hover(True))
            self.bind("<Leave>", lambda _e: self._set_hover(False))

    def _set_hover(self, v: bool) -> None:
        self._hover = v
        self.redraw()

    def draw(self, w: int, h: int) -> None:
        p = Theme.current
        circle = S(76)
        total = circle + S(18) + S(24) + S(8) + S(40)
        y = max(0, (h - total) // 2)
        self.image((w - circle) // 2, y, ut.circle_image(
            circle, ut.blend(p.accent, p.surface, 0.78 if self._hover else 0.88), p.surface))
        self.create_text(w / 2, y + circle / 2 + S(1), text=self.glyph, font=self._icon, fill=p.accent)
        y += circle + S(18)
        self.create_text(w / 2, y, text=self.title, font=self._title_font, fill=p.text, anchor="n")
        y += S(32)
        self.create_text(w / 2, y, text=self.hint, font=self._font, fill=p.muted, anchor="n",
                         justify="center", width=min(w - S(40), S(460)))


# --------------------------------------------------------------- stat chip
class StatChip(_CanvasWidget):
    def __init__(self, master, label: str, color_key: str, glyph: str, bg_key: str = "surface"):
        self._font = font(9)
        self._bold = font(9, semibold=True)
        self._icon = icon_font(9)
        super().__init__(master, bg_key=bg_key, width=S(90), height=S(28))
        self.label, self.color_key, self.glyph = label, color_key, glyph
        self.count = 0

    def set_count(self, n: int) -> None:
        self.count = n
        self.redraw()

    def draw(self, w: int, h: int) -> None:
        p = Theme.current
        color = getattr(p, self.color_key)
        num = str(self.count)
        content = (self._icon.measure(self.glyph) + S(6) + self._font.measure(self.label)
                   + S(6) + self._bold.measure(num))
        want = content + S(24)
        if abs(int(self.cget("width")) - want) > 1:
            self.configure(width=want)
            return
        chip_bg = ut.blend(color, self.parent_bg, 0.86 if not p.is_dark else 0.82)
        self.image(0, 0, ut.rounded_image(w, h, h / 2, chip_bg, self.parent_bg))
        x = w - S(12)
        self.create_text(x, h / 2 + S(1), text=self.glyph, font=self._icon, fill=color, anchor="e")
        x -= self._icon.measure(self.glyph) + S(6)
        self.create_text(x, h / 2, text=self.label, font=self._font, fill=p.text, anchor="e")
        x -= self._font.measure(self.label) + S(6)
        self.create_text(x, h / 2, text=num, font=self._bold, fill=color, anchor="e")


# ------------------------------------------------------------- result list
class ResultList(TFrame):
    """قائمة نتائج قابلة للتمرير: صف لكل ملف مع أيقونة حالة واسم ورسالة."""

    STATUS = {
        "done": (ut.G_CHECK, "success"),
        "skipped": (ut.G_SKIP, "warning"),
        "error": (ut.G_ERROR, "danger"),
        "info": (ut.G_DOC, "muted"),
    }

    def __init__(self, master, on_open: Callable[[str], None] | None = None):
        super().__init__(master, bg_key="surface")
        self.on_open = on_open
        self.canvas = tk.Canvas(self, bd=0, highlightthickness=0)
        self.scroll = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview,
                                    style="Modern.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=self._on_scroll)
        self.body = TFrame(self.canvas, bg_key="surface")
        self._win = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.canvas.pack(side="right", fill="both", expand=True)
        self.body.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.bind("<Enter>", lambda _e: self.bind_all("<MouseWheel>", self._wheel))
        self.bind("<Leave>", lambda _e: self.unbind_all("<MouseWheel>"))
        self._name_font = font(9.5, semibold=True)
        self._msg_font = font(9)
        self._icon = icon_font(11)
        self._link_font = font(9)
        self.rows = 0
        self.retheme()

    def retheme(self) -> None:
        super().retheme()
        if hasattr(self, "canvas"):
            self.canvas.configure(bg=Theme.current.surface)

    def _on_scroll(self, first, last) -> None:
        self.scroll.set(first, last)
        if float(first) <= 0.0 and float(last) >= 1.0:
            self.scroll.pack_forget()
        elif not self.scroll.winfo_ismapped():
            self.scroll.pack(side="left", fill="y", padx=(0, S(4)))

    def _wheel(self, e) -> None:
        if self.canvas.yview() != (0.0, 1.0):
            self.canvas.yview_scroll(int(-e.delta / 120) * 3, "units")

    def clear(self) -> None:
        for child in self.body.winfo_children():
            child.destroy()
        self.rows = 0
        self.canvas.yview_moveto(0)

    def add(self, status: str, name: str, message: str = "", open_path: str | None = None) -> None:
        glyph, color_key = self.STATUS.get(status, self.STATUS["info"])
        if self.rows:
            Divider(self.body).pack(fill="x", padx=S(8))
        row = TFrame(self.body, bg_key="surface")
        row.pack(fill="x", padx=S(4), pady=S(8))
        TLabel(row, text=glyph, font=self._icon, fg_key=color_key, bg_key="surface",
               width=2).pack(side="right", padx=(S(4), S(8)), anchor="n", pady=(S(2), 0))
        texts = TFrame(row, bg_key="surface")
        texts.pack(side="right", fill="x", expand=True)
        TLabel(texts, text=name, font=self._name_font, bg_key="surface").pack(fill="x")
        if message:
            TLabel(texts, text=message, font=self._msg_font, fg_key="muted", bg_key="surface",
                   wrap=True).pack(fill="x", pady=(S(2), 0))
        if open_path and self.on_open:
            link = TLabel(row, text="فتح", font=self._link_font, fg_key="accent", bg_key="surface",
                          cursor="hand2")
            link.pack(side="left", padx=S(8))
            link.bind("<Button-1>", lambda _e, pth=open_path: self.on_open(pth))
        self.rows += 1
        self.after_idle(lambda: self.canvas.yview_moveto(1.0))


# ----------------------------------------------------------------- tooltip
class Tooltip:
    def __init__(self, widget: tk.Widget, text: str):
        self.widget, self.text = widget, text
        self.tip: tk.Toplevel | None = None
        self._job = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _e=None) -> None:
        self._job = self.widget.after(450, self._show)

    def _show(self) -> None:
        p = Theme.current
        x = self.widget.winfo_rootx() + self.widget.winfo_width() // 2
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + S(6)
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        label = tk.Label(self.tip, text=self.text, font=font(9), bg=p.elevated if p.is_dark else p.text,
                         fg=p.text if p.is_dark else p.surface, padx=S(10), pady=S(5))
        label.pack()
        self.tip.update_idletasks()
        self.tip.wm_geometry(f"+{x - self.tip.winfo_width() // 2}+{y}")

    def _hide(self, _e=None) -> None:
        if self._job:
            self.widget.after_cancel(self._job)
            self._job = None
        if self.tip:
            self.tip.destroy()
            self.tip = None


def style_ttk(root: tk.Misc) -> None:
    p = Theme.current
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure(
        "Modern.Vertical.TScrollbar",
        gripcount=0, borderwidth=0, relief="flat", arrowsize=S(10),
        background=p.track, troughcolor=p.surface, bordercolor=p.surface,
        lightcolor=p.track, darkcolor=p.track, arrowcolor=p.muted,
    )
    style.map("Modern.Vertical.TScrollbar", background=[("active", p.hover), ("pressed", p.pressed)])


# -------------------------------------------------------------- path field
class PathField(_CanvasWidget):
    """حقل يعرض المسار المختار مع أيقونة مجلد؛ النقر عليه يفتح نافذة الاختيار."""

    def __init__(self, master, placeholder: str, on_click: Callable[[], None] | None = None,
                 height: int = 44, bg_key: str = "surface"):
        super().__init__(master, bg_key=bg_key, height=S(height), cursor="hand2")
        self.placeholder, self.on_click = placeholder, on_click
        self.path = ""
        self._hover = False
        self._enabled = True
        self._font = font(10)
        self._icon = icon_font(13)
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<Button-1>", lambda _e: self._enabled and self.on_click and self.on_click())

    def _set_hover(self, v: bool) -> None:
        self._hover = v
        self.redraw()

    def set_path(self, path: str) -> None:
        self.path = path
        self.redraw()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.configure(cursor="hand2" if enabled else "arrow")
        self.redraw()

    def draw(self, w: int, h: int) -> None:
        p, bg = Theme.current, self.parent_bg
        fill = p.bg if not p.is_dark else p.track
        outline = p.accent if (self._hover and self._enabled) else p.border
        self.image(0, 0, ut.rounded_image(w, h, S(10), fill, bg, outline=outline))
        x = w - S(14)
        self.create_text(x, h / 2 + S(1), text=ut.G_FOLDER, font=self._icon,
                         fill=p.accent if self.path else p.muted, anchor="e")
        x -= self._icon.measure(ut.G_FOLDER) + S(10)
        avail = x - S(14)
        if self.path:
            # اختصار من بداية المسار مع إبقاء نهايته (اسم المجلد) ظاهرة
            text = self.path
            if self._font.measure(text) > avail:
                while text and self._font.measure("…" + text) > avail:
                    text = text[1:]
                text = "…" + text
            # المسارات لاتينية الاتجاه: نرسمها محاذاةً لليسار داخل المساحة المتاحة
            tw = self._font.measure(text)
            self.create_text(x - tw, h / 2, text=text, font=self._font, fill=p.text, anchor="w")
        else:
            self.create_text(x, h / 2, text=self.placeholder, font=self._font, fill=p.muted, anchor="e")
