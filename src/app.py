"""محوّل PDF إلى ملفات PDF قابلة للبحث - واجهة رسومية."""

from __future__ import annotations

import multiprocessing
import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

# تطبيقات PyInstaller ذات نافذة (--noconsole) لا تملك stdout/stderr حقيقيين؛
# بدون هذا التصحيح فإن أي print() أو تسجيل داخلي (مثل ocrmypdf) سيتسبب بخطأ.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

import vendor_setup
from ocr_engine import find_pdfs, process_file
from tiff_engine import desktop_dir, find_tiffs, process_tiff

APP_TITLE = "محوّل PDF إلى ملفات قابلة للبحث"

LANGUAGE_OPTIONS = {
    "العربية فقط": "ara",
    "العربية + الإنجليزية": "ara+eng",
    "الإنجليزية فقط": "eng",
}


class ConversionTab(ttk.Frame):
    """قاعدة مشتركة لتبويب تحويل: اختيار مجلد، شريط تقدم، سجل، تشغيل بخيط منفصل.

    تُستخدم لكل من تبويب PDF وتبويب TIFF لتفادي تكرار منطق الخيط/الطابور.
    """

    show_force_option = False

    def __init__(self, parent: ttk.Notebook) -> None:
        super().__init__(parent)
        self.folder_var = tk.StringVar()
        self.lang_var = tk.StringVar(value="العربية + الإنجليزية")
        self.force_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="جاهز")

        self.worker_thread: threading.Thread | None = None
        self.cancel_event = threading.Event()
        self.result_queue: "queue.Queue[tuple]" = queue.Queue()

        self._build_ui()
        self.after(100, self._poll_queue)

    # ------------------------------------------------------- overridables
    def find_files(self, root: Path) -> list[Path]:
        raise NotImplementedError

    def process_one(self, source: Path, root: Path, language_code: str, force_ocr: bool):
        raise NotImplementedError

    def no_files_message(self) -> str:
        return "لم يتم العثور على أي ملف داخل المجلد"

    def format_done(self, result) -> str:
        return f"تم: {result.source.name} -> {result.output.name}"

    def build_extra_options(self, parent: ttk.Frame) -> None:
        """نقطة توسيع اختيارية لعناصر واجهة إضافية خاصة بتبويب معيّن."""

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        pad = {"padx": 10, "pady": 6}

        top = ttk.Frame(self)
        top.pack(fill="x", **pad)

        ttk.Label(top, text="مجلد الملفات:").pack(side="right")
        entry = ttk.Entry(top, textvariable=self.folder_var, justify="right")
        entry.pack(side="right", fill="x", expand=True, padx=8)
        ttk.Button(top, text="استعراض...", command=self._browse).pack(side="right")

        options = ttk.Frame(self)
        options.pack(fill="x", **pad)

        ttk.Label(options, text="اللغة:").pack(side="right")
        lang_combo = ttk.Combobox(
            options,
            textvariable=self.lang_var,
            values=list(LANGUAGE_OPTIONS.keys()),
            state="readonly",
            width=22,
            justify="right",
        )
        lang_combo.pack(side="right", padx=8)

        if self.show_force_option:
            ttk.Checkbutton(
                options,
                text="إعادة تحويل الملفات التي تحتوي طبقة نص أصلاً",
                variable=self.force_var,
            ).pack(side="right", padx=8)

        extra = ttk.Frame(self)
        extra.pack(fill="x", padx=10)
        self.build_extra_options(extra)

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", **pad)
        self.start_btn = ttk.Button(buttons, text="بدء التحويل", command=self._start)
        self.start_btn.pack(side="right")
        self.cancel_btn = ttk.Button(
            buttons, text="إيقاف", command=self._cancel, state="disabled"
        )
        self.cancel_btn.pack(side="right", padx=8)

        progress_frame = ttk.Frame(self)
        progress_frame.pack(fill="x", **pad)
        self.progress = ttk.Progressbar(progress_frame, mode="determinate")
        self.progress.pack(fill="x", side="right", expand=True)

        status_frame = ttk.Frame(self)
        status_frame.pack(fill="x", padx=10)
        ttk.Label(status_frame, textvariable=self.status_var, justify="right").pack(
            side="right"
        )

        log_frame = ttk.Frame(self)
        log_frame.pack(fill="both", expand=True, **pad)
        self.log = tk.Text(log_frame, height=16, wrap="word")
        self.log.pack(side="right", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(log_frame, command=self.log.yview)
        scrollbar.pack(side="left", fill="y")
        self.log.configure(yscrollcommand=scrollbar.set, state="disabled")
        self.log.tag_configure("right", justify="right")

    def _append_log(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", ("right",))
        self.log.see("end")
        self.log.configure(state="disabled")

    # ------------------------------------------------------------ actions
    def _browse(self) -> None:
        chosen = filedialog.askdirectory(title="اختر المجلد")
        if chosen:
            self.folder_var.set(chosen)

    def _start(self) -> None:
        folder = self.folder_var.get().strip()
        if not folder:
            messagebox.showwarning(APP_TITLE, "الرجاء اختيار مجلد أولاً")
            return
        root = Path(folder)
        if not root.is_dir():
            messagebox.showerror(APP_TITLE, "المجلد المحدد غير موجود")
            return

        files = self.find_files(root)
        if not files:
            messagebox.showinfo(APP_TITLE, self.no_files_message())
            return

        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._append_log(f"تم العثور على {len(files)} ملف. جارٍ البدء...")

        self.progress.configure(maximum=len(files), value=0)
        self.start_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.status_var.set("جارٍ التحويل...")
        self.cancel_event.clear()

        language_code = LANGUAGE_OPTIONS[self.lang_var.get()]
        force_ocr = self.force_var.get()

        self.worker_thread = threading.Thread(
            target=self._worker,
            args=(files, root, language_code, force_ocr),
            daemon=True,
        )
        self.worker_thread.start()

    def _cancel(self) -> None:
        self.cancel_event.set()
        self.cancel_btn.configure(state="disabled")
        self.status_var.set("جارٍ الإيقاف بعد انتهاء الملف الحالي...")

    def _worker(
        self, files: list[Path], root: Path, language_code: str, force_ocr: bool
    ) -> None:
        total = len(files)
        for index, source in enumerate(files, start=1):
            if self.cancel_event.is_set():
                self.result_queue.put(("cancelled", None))
                return
            self.result_queue.put(("progress_start", (index, total, source)))
            result = self.process_one(source, root, language_code, force_ocr)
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

    def _handle_event(self, kind: str, payload) -> None:
        if kind == "progress_start":
            index, total, source = payload
            self.status_var.set(f"({index}/{total}) {source.name}")
        elif kind == "result":
            result = payload
            self.progress.step(1)
            if result.status == "done":
                self._append_log(self.format_done(result))
            elif result.status == "skipped":
                self._append_log(f"تخطي: {result.source.name} ({result.message})")
            else:
                self._append_log(f"خطأ في {result.source.name}: {result.message}")
        elif kind == "cancelled":
            self._append_log("تم إيقاف العملية بواسطة المستخدم.")
            self._finish_run()
        elif kind == "finished":
            self._append_log("انتهى تحويل جميع الملفات.")
            self._finish_run()

    def _finish_run(self) -> None:
        self.start_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        self.status_var.set("جاهز")


class PdfTab(ConversionTab):
    """تحويل ملفات PDF ممسوحة ضوئياً إلى PDF قابل للبحث، بجانب كل ملف أصلي."""

    show_force_option = True

    def find_files(self, root: Path) -> list[Path]:
        return find_pdfs(root)

    def process_one(self, source: Path, root: Path, language_code: str, force_ocr: bool):
        return process_file(source, languages=language_code, force_ocr=force_ocr)

    def no_files_message(self) -> str:
        return "لم يتم العثور على أي ملف PDF داخل المجلد"


class TiffTab(ConversionTab):
    """تحويل ملفات TIFF (بما فيها متعددة الصفحات) إلى PDF قابل للبحث.

    يحفظ الناتج في سطح المكتب، مع الحفاظ على اسم المجلد المختار وكل
    المجلدات الفرعية الأصلية بدل تخزينه بجانب الملف الأصلي.
    """

    show_force_option = False

    def build_extra_options(self, parent: ttk.Frame) -> None:
        hint = f"سيُحفظ الناتج داخل: {desktop_dir()}\\<اسم المجلد المختار>\\..."
        ttk.Label(parent, text=hint, justify="right", foreground="#555").pack(
            side="right", pady=(0, 4)
        )

    def find_files(self, root: Path) -> list[Path]:
        return find_tiffs(root)

    def process_one(self, source: Path, root: Path, language_code: str, force_ocr: bool):
        return process_tiff(source, root, languages=language_code)

    def no_files_message(self) -> str:
        return "لم يتم العثور على أي ملف TIFF داخل المجلد"

    def format_done(self, result) -> str:
        return f"تم: {result.source.name} -> {result.output}"


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("780x600")
        self.minsize(700, 520)

        self.vendor_info = vendor_setup.configure_environment()

        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True)

        self.pdf_tab = PdfTab(notebook)
        self.tiff_tab = TiffTab(notebook)
        notebook.add(self.pdf_tab, text="PDF إلى PDF قابل للبحث")
        notebook.add(self.tiff_tab, text="TIFF إلى PDF قابل للبحث")

        self._warn_if_missing_tools()

    def _warn_if_missing_tools(self) -> None:
        missing = [
            name
            for name, key in (("Tesseract OCR", "tesseract"), ("Ghostscript", "ghostscript"))
            if not self.vendor_info.get(key)
        ]
        if missing:
            message = (
                "تحذير: لم يتم العثور على الأدوات المرفقة التالية: "
                + "، ".join(missing)
                + " - قد يفشل التحويل."
            )
            self.pdf_tab._append_log(message)
            self.tiff_tab._append_log(message)


def run_headless(folder: str, languages: str = "ara+eng") -> int:
    """وضع سطر الأوامر (بدون واجهة) لتحويل ملفات PDF: لمستخدمي السكربتات،
    أو لأغراض الاختبار.
    الاستخدام: PDF2SearchablePortable.exe "C:\\path\\to\\folder" """
    vendor_setup.configure_environment()
    root = Path(folder)
    if not root.is_dir():
        print(f"المجلد غير موجود: {root}")
        return 1
    files = find_pdfs(root)
    print(f"تم العثور على {len(files)} ملف PDF")
    log_lines = []
    for source in files:
        result = process_file(source, languages=languages)
        line = f"{result.status}: {source} -> {result.message or result.output}"
        print(line)
        log_lines.append(line)
    (root / "conversion_log.txt").write_text("\n".join(log_lines), encoding="utf-8")
    return 0


def run_headless_tiff(folder: str, languages: str = "ara+eng") -> int:
    """وضع سطر الأوامر (بدون واجهة) لتحويل ملفات TIFF إلى سطح المكتب.
    الاستخدام: PDF2SearchablePortable.exe "C:\\path\\to\\folder" tiff"""
    vendor_setup.configure_environment()
    root = Path(folder)
    if not root.is_dir():
        print(f"المجلد غير موجود: {root}")
        return 1
    files = find_tiffs(root)
    print(f"تم العثور على {len(files)} ملف TIFF")
    log_lines = []
    for source in files:
        result = process_tiff(source, root, languages=languages)
        line = f"{result.status}: {source} -> {result.message or result.output}"
        print(line)
        log_lines.append(line)
    (root / "conversion_log.txt").write_text("\n".join(log_lines), encoding="utf-8")
    return 0


def main() -> None:
    multiprocessing.freeze_support()
    if len(sys.argv) > 2 and sys.argv[2].lower() == "tiff":
        sys.exit(run_headless_tiff(sys.argv[1]))
    if len(sys.argv) > 1:
        sys.exit(run_headless(sys.argv[1]))
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
