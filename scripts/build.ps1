$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$venvPython = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Write-Error "لم يتم العثور على البيئة الافتراضية .venv. شغّل أولاً: python -m venv .venv ثم .venv\Scripts\pip install -r requirements.txt"
    exit 1
}

if (-not (Test-Path "$root\vendor\tesseract\tesseract.exe")) {
    Write-Error "لم يتم العثور على vendor\tesseract\tesseract.exe. شغّل scripts\setup_vendor.ps1 أولاً."
    exit 1
}
if (-not (Test-Path "$root\vendor\gs\bin\gswin64c.exe")) {
    Write-Error "لم يتم العثور على vendor\gs\bin\gswin64c.exe. شغّل scripts\setup_vendor.ps1 أولاً."
    exit 1
}

Remove-Item -Recurse -Force "$root\build" -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force "$root\dist" -ErrorAction SilentlyContinue

& $venvPython -m PyInstaller `
    --name "PDF2SearchablePortable" `
    --noconsole `
    --onefile `
    --clean `
    --noconfirm `
    --additional-hooks-dir "$root\pyinstaller_hooks" `
    --add-data "$root\vendor;vendor" `
    "$root\src\app.py"

if ($LASTEXITCODE -ne 0) {
    Write-Error "فشل بناء التطبيق."
    exit 1
}

Write-Output ""
Write-Output "تم البناء بنجاح."
Write-Output "الملف التنفيذي المحمول: dist\PDF2SearchablePortable.exe"
Write-Output "لنقل التطبيق إلى أي جهاز آخر، انسخ هذا الملف فقط."
Write-Output "ملاحظة: عند كل تشغيل يستخرج التطبيق نفسه إلى مجلد مؤقت، لذا أول تشغيل قد يستغرق بضع ثوانٍ إضافية."

