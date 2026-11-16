"""محوّل PDF و TIFF إلى ملفات PDF قابلة للبحث - واجهة رسومية."""

from __future__ import annotations

import multiprocessing
import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

# تطبيقات PyInstaller ذات نافذة (--noconsole) لا تملك stdout/stderr حقيقيين؛
# بدون هذا التصحيح فإن أي print() أو تسجيل داخلي (مثل ocrmypdf) سيتسبب بخطأ.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

import vendor_setup
import ui_theme as ut
import ui_widgets as uw
from ocr_engine import find_source_files, process_file, process_single
from PIL import ImageTk
from ui_theme import Theme

APP_TITLE = "محوّل PDF و TIFF إلى ملفات قابلة للبحث"
COPYRIGHT = "///ARAJHI@2025"

LANGUAGES = [
    ("عربي + إنجليزي", "ara+eng"),
    ("عربي", "ara"),
    ("إنجليزي", "eng"),
]


class App(tk.Tk):
    def __init__(self) -> None:
        ut.enable_dpi_awareness()
        super().__init__()
        ut.init_fonts(self)
        uw.init_scale(self)
        S = uw.S

        self.settings = ut.load_settings()
        theme = self.settings.get("theme")
        Theme.set_dark(theme == "dark" if theme in ("dark", "light") else ut.system_prefers_dark())

        self.title(APP_TITLE)
        self.geometry(f"{S(940)}x{S(700)}")
        self.minsize(S(840), S(600))
        try:
            self._icon_photo = ImageTk.PhotoImage(ut.app_icon_image(64))
            self.iconphoto(True, self._icon_photo)
        except Exception:
            pass

        self.vendor_info = vendor_setup.configure_environment()
        saved = self.settings.get("folder") or ""
        self.folder: str = saved if saved and Path(saved).is_dir() else ""
        try:
            self.lang_index = min(max(int(self.settings.get("language", 0)), 0), len(LANGUAGES) - 1)
        except (TypeError, ValueError):
            self.lang_index = 0
        self.force_ocr = False
        self.counts = {"done": 0, "skipped": 0, "error": 0}
        self.total = 0
        self.processed = 0

        self.worker_thread: threading.Thread | None = None
        self.cancel_event = threading.Event()
        self.result_queue: "queue.Queue[tuple]" = queue.Queue()

        self._build_ui()
        self._apply_theme()
        self._report_tools()
        if self.folder:
            self._set_folder(self.folder)
        self.after(100, self._poll_queue)

        self.bind("<Control-o>", lambda _e: self._browse())
        self.bind("<F5>", lambda _e: self._start())
        self.bind("<Escape>", lambda _e: self._cancel())

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        S = uw.S
        self.configure(bg=Theme.current.bg)

        # --- الرأس
        self.header = uw.HeaderBar(
            self, "محوّل PDF القابل للبحث",
            "تحويل ملفات PDF و TIFF الممسوحة ضوئياً إلى ملفات قابلة للبحث والنسخ",
        )
        self.header.pack(fill="x")
        self.theme_btn = uw.ModernButton(self.header, glyph=ut.G_MOON, variant="ghost", width=40,
                                         height=40, command=self._toggle_theme, tooltip="تبديل المظهر")
        self.theme_btn.place(x=S(20), rely=0.5, anchor="w")

        # --- شريط الحالة (يُحزم قبل المحتوى كي يبقى في الأسفل)
        self.status = uw.StatusBar(self)
        self.status.pack(side="bottom", fill="x")
        self.status.set_footer(COPYRIGHT)

        content = uw.TFrame(self)
        content.pack(fill="both", expand=True, padx=S(20), pady=(0, S(16)))

        # --- بطاقة المصدر والإعدادات
        src = uw.Card(content, padding=18)
        src.pack(fill="x")
        inner = src.inner

        head = uw.TFrame(inner, bg_key="surface")
        head.pack(fill="x")
        uw.TLabel(head, text="المجلد المصدر", font=uw.font(11, semibold=True),
                  bg_key="surface").pack(side="right")
        self.files_kinds = uw.TLabel(head, text="", font=uw.font(9), fg_key="muted", bg_key="surface")
        self.files_kinds.pack(side="left")
        self.files_meta = uw.TLabel(head, text="", font=uw.font(9, semibold=True), fg_key="accent",
                                    bg_key="surface")
        self.files_meta.pack(side="left", padx=(S(16), 0))

        row = uw.TFrame(inner, bg_key="surface")
        row.pack(fill="x", pady=(S(10), 0))
        self.browse_btn = uw.ModernButton(row, text="استعراض", glyph=ut.G_FOLDER, width=124, height=44,
                                          bg_key="surface", command=self._browse,
                                          tooltip="اختيار مجلد (Ctrl+O)")
        self.browse_btn.pack(side="left")
        self.path_field = uw.PathField(row, "اختر مجلداً يحتوي ملفات PDF أو TIFF…", on_click=self._browse)
        self.path_field.pack(side="right", fill="x", expand=True, padx=(0, S(10)))

        uw.TLabel(inner, text="يُبحث تلقائياً داخل المجلد وكل مجلداته الفرعية، وتُحفظ نسخة قابلة "
                  "للبحث بجانب كل ملف أصلي دون المساس به.",
                  font=uw.font(9), fg_key="muted", bg_key="surface", wrap=True).pack(fill="x", pady=(S(8), 0))

        uw.Divider(inner).pack(fill="x", pady=S(14))

        opts = uw.TFrame(inner, bg_key="surface")
        opts.pack(fill="x")
        uw.TLabel(opts, text="لغة النص", font=uw.font(9.5), fg_key="muted",
                  bg_key="surface").pack(side="right", padx=(S(10), 0))
        self.lang_seg = uw.SegmentedControl(opts, [name for name, _ in LANGUAGES], self.lang_index,
                                            on_change=self._lang_changed, width=300, height=40,
                                            bg_key="surface")
        self.lang_seg.pack(side="right")
        self.force_toggle = uw.ToggleSwitch(opts, "إعادة معالجة الملفات التي تحتوي نصاً",
                                            on_change=lambda v: setattr(self, "force_ocr", v),
                                            bg_key="surface")
        self.force_toggle.pack(side="right", padx=(0, S(24)))
        self.start_btn = uw.ModernButton(opts, text="بدء التحويل", glyph=ut.G_PLAY, variant="primary",
                                         width=150, height=44, bg_key="surface", command=self._start,
                                         tooltip="بدء التحويل (F5)")
        self.start_btn.pack(side="left")

        # --- بطاقة النتائج
        res = uw.Card(content, padding=18, expand=True)
        res.pack(fill="both", expand=True, pady=(S(14), 0))
        rin = res.inner

        rhead = uw.TFrame(rin, bg_key="surface")
        rhead.pack(fill="x")
        uw.TLabel(rhead, text="النتائج", font=uw.font(11, semibold=True), bg_key="surface").pack(side="right")
        self.progress_meta = uw.TLabel(rhead, text="", font=uw.font(9), fg_key="muted", bg_key="surface")
        self.progress_meta.pack(side="right", padx=(0, S(12)))
        self.chips = {
            "done": uw.StatChip(rhead, "تم", "success", ut.G_CHECK),
            "skipped": uw.StatChip(rhead, "تخطي", "warning", ut.G_SKIP),
            "error": uw.StatChip(rhead, "أخطاء", "danger", ut.G_ERROR),
        }
        for key in ("error", "skipped", "done"):
            self.chips[key].pack(side="left", padx=(0, S(6)))

        self.progress = uw.ProgressLine(rin)
        self.progress.pack(fill="x", pady=(S(12), S(10)))

        self.stack = uw.TFrame(rin, bg_key="surface")
        self.stack.pack(fill="both", expand=True)
        self.empty = uw.EmptyState(
            self.stack, ut.G_FOLDER, "لم تبدأ أي عملية بعد",
            "اختر مجلداً ثم اضغط «بدء التحويل». ستظهر هنا نتيجة كل ملف مع إمكانية فتح الناتج مباشرة.",
            on_click=self._browse,
        )
        self.results = uw.ResultList(self.stack, on_open=self._open_path)
        self._show_results(False)

    def _show_results(self, show: bool) -> None:
        (self.empty if show else self.results).pack_forget()
        (self.results if show else self.empty).pack(fill="both", expand=True)

    # ------------------------------------------------------------- theme
    def _apply_theme(self) -> None:
        p = Theme.current
        self.configure(bg=p.bg)
        uw.style_ttk(self)
        self.theme_btn.configure_button(glyph=ut.G_SUN if p.is_dark else ut.G_MOON)
        uw.retheme_tree(self)
        ut.apply_title_bar(self, p)

    def _toggle_theme(self) -> None:
        Theme.set_dark(not Theme.current.is_dark)
        self.settings["theme"] = "dark" if Theme.current.is_dark else "light"
        ut.save_settings(self.settings)
        self._apply_theme()

    def _lang_changed(self, index: int) -> None:
        self.lang_index = index
        self.settings["language"] = index
        ut.save_settings(self.settings)

    def _report_tools(self) -> None:
        missing = [name for name, key in (("Tesseract", "tesseract"), ("Ghostscript", "ghostscript"))
                   if not self.vendor_info.get(key)]
        if missing:
            self.status.set_status("تحذير: لم يُعثر على " + "، ".join(missing) + " — قد يفشل التحويل",
                                   "warning")
        else:
            self.status.set_status("جاهز — اختر مجلداً للبدء (Ctrl+O)", "info")

    # ------------------------------------------------------------ actions
    def _browse(self) -> None:
        if self._busy():
            return
        chosen = filedialog.askdirectory(title="اختر المجلد", initialdir=self.folder or None)
        if chosen:
            self._set_folder(chosen)

    def _set_folder(self, folder: str) -> None:
        self.folder = str(Path(folder))
        self.path_field.set_path(self.folder)
        self.settings["folder"] = self.folder
        ut.save_settings(self.settings)
        self.files_meta.set_text("جارٍ البحث عن الملفات…")
        self.files_kinds.set_text("")
        root, key = Path(self.folder), self.folder

        def scan() -> None:
            try:
                files = find_source_files(root)
            except Exception:
                files = []
            self.result_queue.put(("scanned", (key, files)))

        threading.Thread(target=scan, daemon=True).start()

    def _on_scanned(self, folder: str, files: list[Path]) -> None:
        if folder != self.folder:
            return
        pdf = sum(1 for f in files if f.suffix.lower() == ".pdf")
        tif = len(files) - pdf
        self.files_kinds.set_text(" · ".join(
            f"{label}: {count}" for label, count in (("PDF", pdf), ("TIFF", tif)) if count))
        if not files:
            self.files_meta.set_text("لا توجد ملفات قابلة للتحويل")
            if not self._busy():
                self.status.set_status("المجلد المختار لا يحتوي ملفات قابلة للتحويل", "warning")
            return
        self.files_meta.set_text(f"{len(files)} ملف")
        if not self._busy():
            self.status.set_status("جاهز للتحويل — اضغط «بدء التحويل» (F5)", "info")

    def _open_path(self, path: str) -> None:
        try:
            os.startfile(path)  # type: ignore[attr-defined]
        except Exception as exc:
            self.status.set_status(f"تعذّر فتح الملف: {exc}", "error")

    def _busy(self) -> bool:
        return self.worker_thread is not None and self.worker_thread.is_alive()

    def _set_running(self, running: bool) -> None:
        self.lang_seg.set_enabled(not running)
        self.force_toggle.set_enabled(not running)
        self.path_field.set_enabled(not running)
        self.browse_btn.set_enabled(not running)
        self.progress.running = running
        if running:
            self.start_btn.configure_button(text="إيقاف", glyph=ut.G_STOP, variant="danger",
                                            command=self._cancel)
        else:
            self.start_btn.configure_button(text="بدء التحويل", glyph=ut.G_PLAY, variant="primary",
                                            command=self._start)
        self.start_btn.set_enabled(True)

    def _start(self) -> None:
        if self._busy():
            return
        if not self.folder:
            self.status.set_status("الرجاء اختيار مجلد أولاً", "warning")
            self._browse()
            return
        root = Path(self.folder)
        if not root.is_dir():
            self.status.set_status("المجلد المحدد غير موجود", "error")
            return

        files = find_source_files(root)
        self._on_scanned(self.folder, files)
        if not files:
            messagebox.showinfo(APP_TITLE, "لم يتم العثور على أي ملف PDF أو TIFF داخل المجلد")
            return

        self.results.clear()
        self._show_results(True)
        self.counts = {"done": 0, "skipped": 0, "error": 0}
        for chip in self.chips.values():
            chip.set_count(0)
        self.total, self.processed = len(files), 0
        self.progress.set(0, self.total)
        self.progress_meta.set_text(f"0 / {self.total}")
        self.cancel_event.clear()
        self._set_running(True)
        self.status.set_status(f"جارٍ التحويل… تم العثور على {len(files)} ملف", "busy")

        self.worker_thread = threading.Thread(
            target=self._worker,
            args=(files, LANGUAGES[self.lang_index][1], self.force_ocr),
            daemon=True,
        )
        self.worker_thread.start()

    def _cancel(self) -> None:
        if not self._busy() or self.cancel_event.is_set():
            return
        self.cancel_event.set()
        self.start_btn.set_enabled(False)
        self.status.set_status("جارٍ الإيقاف بعد انتهاء الملف الحالي…", "warning")

    def _worker(self, files: list[Path], language_code: str, force_ocr: bool) -> None:
        total = len(files)
        for index, source in enumerate(files, start=1):
            if self.cancel_event.is_set():
                self.result_queue.put(("cancelled", None))
                return
            self.result_queue.put(("progress_start", (index, total, source)))
            result = process_file(source, languages=language_code, force_ocr=force_ocr)
            self.result_queue.put(("result", result))
        self.result_queue.put(("finished", None))

    # ------------------------------------------------------------- queue
    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self.result_queue.get_nowait()
                self._handle_event(kind, payload)
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    def _relative(self, path: Path) -> str:
        try:
            return str(path.relative_to(self.folder))
        except ValueError:
            return path.name

    def _handle_event(self, kind: str, payload) -> None:
        if kind == "scanned":
            self._on_scanned(*payload)
        elif kind == "progress_start":
            index, total, source = payload
            self.status.set_status(f"({index}/{total}) جارٍ معالجة {source.name}", "busy")
        elif kind == "result":
            result = payload
            self.processed += 1
            self.counts[result.status] = self.counts.get(result.status, 0) + 1
            if result.status in self.chips:
                self.chips[result.status].set_count(self.counts[result.status])
            self.progress.set(self.processed)
            self.progress_meta.set_text(f"{self.processed} / {self.total}")
            name = self._relative(result.source)
            if result.status == "done":
                self.results.add("done", name, f"تم الحفظ باسم: {result.output.name}",
                                 open_path=str(result.output))
            else:
                self.results.add(result.status, name, result.message)
        elif kind == "cancelled":
            self._finish_run(cancelled=True)
        elif kind == "finished":
            self._finish_run(cancelled=False)

    def _finish_run(self, cancelled: bool) -> None:
        self._set_running(False)
        c = self.counts
        summary = f"{c['done']} تم · {c['skipped']} تخطي · {c['error']} خطأ"
        if cancelled:
            self.status.set_status(f"تم إيقاف العملية — {summary}", "warning")
        elif c["error"]:
            self.status.set_status(f"اكتمل مع أخطاء — {summary}", "error")
        else:
            self.status.set_status(f"اكتمل التحويل — {summary}", "success")


def run_headless(folder: str, languages: str = "ara+eng") -> int:
    """وضع سطر الأوامر (بدون واجهة): لمستخدمي السكربتات، أو لأغراض الاختبار.
    الاستخدام: PDF2SearchablePortable.exe "C:\\path\\to\\folder" """
    vendor_setup.configure_environment()
    root = Path(folder)
    if not root.is_dir():
        print(f"المجلد غير موجود: {root}")
        return 1
    files = find_source_files(root)
    print(f"تم العثور على {len(files)} ملف")
    log_lines = []
    for source in files:
        result = process_file(source, languages=languages)
        line = f"{result.status}: {source} -> {result.message or result.output}"
        print(line)
        log_lines.append(line)
    (root / "conversion_log.txt").write_text("\n".join(log_lines), encoding="utf-8")
    return 0


def run_single(argv: list[str]) -> int:
    """وضع الملف الواحد المُوجَّه للاستدعاء البرمجي (من تطبيق Node.js مثلاً):
    PDF2SearchablePortable.exe --ocr-file IN.pdf --output OUT.pdf [--force]
        [--lang ara+eng] [--sidecar TEXT.txt] [--result-file RESULT.txt]
    يطبع سطراً واحداً على stdout: OK  |  SKIP:<سبب>  |  ERROR:<رسالة>
    ويكتب نفس السطر إلى --result-file إن مُرِّر (أوثق من الاعتماد على stdout
    وحده، لأن هذا البناء بلا console وقد لا يُلتقط stdout في كل سيناريو تشغيل).
    """
    vendor_setup.configure_environment()

    input_path = output_path = sidecar_path = result_file_path = None
    languages = "ara+eng"
    force = False
    # الافتراضي محافظ عمداً (بدل os.cpu_count() الذي قد يطلب أكثر من 10
    # عمليات Ghostscript/Tesseract متوازية) — على أجهزة بذاكرة محدودة كان هذا
    # يتسبب بـ MemoryError/"Thread failed to start" عند معالجة حتى ملف واحد.
    jobs = 2
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--ocr-file" and i + 1 < len(argv):
            input_path = argv[i + 1]; i += 2
        elif arg == "--output" and i + 1 < len(argv):
            output_path = argv[i + 1]; i += 2
        elif arg == "--sidecar" and i + 1 < len(argv):
            sidecar_path = argv[i + 1]; i += 2
        elif arg == "--result-file" and i + 1 < len(argv):
            result_file_path = argv[i + 1]; i += 2
        elif arg == "--lang" and i + 1 < len(argv):
            languages = argv[i + 1]; i += 2
        elif arg == "--jobs" and i + 1 < len(argv):
            try:
                jobs = max(1, int(argv[i + 1]))
            except ValueError:
                pass
            i += 2
        elif arg == "--force":
            force = True; i += 1
        else:
            i += 1

    def report(line: str) -> None:
        # اكتب ملف النتيجة أولاً دائماً — القناة الموثوقة الوحيدة. طباعة stdout بعده وبأمان:
        # قد تُجبر بايثون صفحة شيفرة لا تدعم العربية (مثل cp1252) على stdout المُمرَّر من
        # Node، فتنهار عند أي رسالة عربية (وكلها عربية هنا) قبل كتابة ملف النتيجة أصلاً.
        if result_file_path:
            Path(result_file_path).write_text(line, encoding="utf-8")
        try:
            print(line)
        except Exception:
            pass

    if not input_path or not output_path:
        report("ERROR:--ocr-file و --output مطلوبان")
        return 1

    source = Path(input_path)
    if not source.is_file():
        report(f"ERROR:الملف غير موجود: {source}")
        return 1

    result = process_single(
        source,
        Path(output_path),
        languages=languages,
        force_ocr=force,
        jobs=jobs,
        sidecar=Path(sidecar_path) if sidecar_path else None,
    )
    if result.status == "done":
        report("OK")
        return 0
    elif result.status == "skipped":
        report(f"SKIP:{result.message}")
        return 0
    else:
        report(f"ERROR:{result.message}")
        return 1


def main() -> None:
    multiprocessing.freeze_support()
    if "--ocr-file" in sys.argv[1:]:
        sys.exit(run_single(sys.argv[1:]))
    if len(sys.argv) > 1:
        sys.exit(run_headless(sys.argv[1]))
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
