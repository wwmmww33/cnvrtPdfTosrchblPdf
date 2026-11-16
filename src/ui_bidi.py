"""تصحيح اتجاه النص المختلط (عربي + لاتيني) في Tkinter.

Tk على ويندوز يرسم كل مقطع عربي بشكل صحيح من اليمين لليسار، لكنه يرتّب
المقاطع المتتالية (عربي / لاتيني / أرقام) من اليسار لليمين، فتظهر جملة مثل
"محوّل PDF القابل للبحث" مقلوبة الترتيب. visual() تعيد ترتيب المقاطع لتُعرض
كفقرة RTL صحيحة، و wrap() تلفّ الأسطر منطقياً قبل إعادة الترتيب (لأن لفّ
Tk الداخلي يقسم النص بترتيب خاطئ).
"""

from __future__ import annotations

_MIRROR = str.maketrans("()[]{}<>«»", ")(][}{><»«")


def _is_arabic(c: str) -> bool:
    o = ord(c)
    return (
        0x0600 <= o <= 0x06FF
        or 0x0750 <= o <= 0x077F
        or 0x08A0 <= o <= 0x08FF
        or 0xFB50 <= o <= 0xFDFF
        or 0xFE70 <= o <= 0xFEFF
    )


def _cls(c: str) -> str:
    if _is_arabic(c):
        return "R"
    if c.isdigit():
        return "D"
    if c.isalnum():
        return "L"
    return "N"


def _resolve_numbers(classes: list[str], text: str) -> list[str]:
    """الأرقام تتبع الاتجاه اللاتيني فقط إن سبقها حرف لاتيني (قاعدة W7)،
    وإلا تصبح مقطعاً رقمياً مستقلاً ("E") يُعامل كـ RTL عند حسم المحايدات.
    فاصل واحد (. , / :) بين رقمين يُعدّ جزءاً من الرقم (قاعدة W4)."""
    out = classes[:]
    n = len(text)
    for i in range(1, n - 1):
        if out[i] == "N" and text[i] in ".,/:" and classes[i - 1] == "D" and classes[i + 1] == "D":
            out[i] = "D"
    last_strong = None
    for i, c in enumerate(out):
        if c in ("R", "L"):
            last_strong = c
        elif c == "D":
            out[i] = "L" if last_strong == "L" else "E"
    return out


def visual(text: str) -> str:
    """يعيد ترتيب سطر واحد كي يظهر في Tk كنص RTL صحيح."""
    if not text or "\n" in text:
        return "\n".join(visual(line) for line in text.split("\n")) if text else text
    classes = [_cls(c) for c in text]
    if "R" not in classes or "L" not in classes:
        return text  # نص بلغة واحدة: Tk يعرضه بشكل صحيح أصلاً
    classes = _resolve_numbers(classes, text)

    # المحايدات (مسافات، ترقيم) بين حرفين قويين من نفس الاتجاه تأخذ اتجاههما؛
    # الأرقام المستقلة "E" تُعامل كـ RTL في هذا الحسم (قاعدة N1)
    def strong(c: str | None) -> str | None:
        return "R" if c == "E" else c

    resolved = classes[:]
    i, n = 0, len(text)
    while i < n:
        if resolved[i] != "N":
            i += 1
            continue
        j = i
        while j < n and classes[j] == "N":
            j += 1
        before = strong(classes[i - 1]) if i > 0 else None
        after = strong(classes[j]) if j < n else None
        if before is not None and before == after:
            for k in range(i, j):
                resolved[k] = before if before == "L" else "R"
        i = j

    runs: list[tuple[str, str]] = []
    for c, d in zip(text, resolved):
        if runs and runs[-1][0] == d:
            runs[-1] = (d, runs[-1][1] + c)
        else:
            runs.append((d, c))

    out = []
    for d, chunk in reversed(runs):
        # المحايدات المتبقية تأخذ اتجاه الفقرة (RTL): تُعكس وتُقلب أقواسها
        out.append(chunk[::-1].translate(_MIRROR) if d == "N" else chunk)
    return "".join(out)


def wrap(text: str, font, width: int) -> str:
    """لفّ منطقي للنص حسب العرض المتاح، ثم إعادة ترتيب كل سطر."""
    lines: list[str] = []
    for para in text.split("\n"):
        words = para.split(" ")
        line = ""
        for word in words:
            candidate = f"{line} {word}" if line else word
            if line and font.measure(candidate) > width:
                lines.append(line)
                line = word
            else:
                line = candidate
        lines.append(line)
    return "\n".join(visual(line) for line in lines)
