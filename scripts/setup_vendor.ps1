# يجهّز مجلد vendor\ بنسخ محمولة (بدون تثبيت دائم) من Tesseract OCR
# (مع بيانات اللغة العربية) و Ghostscript، وهما الأداتان اللتان يعتمد
# عليهما ocrmypdf لإجراء التعرف الضوئي على الحروف وإنتاج PDF قابل للبحث.
#
# يقوم السكربت بتثبيت الأداتين مؤقتاً (Silent install) لاستخراج ملفاتهما
# الثنائية فقط، ثم ينسخ الملفات المطلوبة إلى vendor\ ويزيل التثبيت
# المؤقت من الجهاز تلقائياً. يحتاج صلاحيات مدير (UAC) أثناء التنفيذ.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$downloads = Join-Path $root "downloads"
$vendor = Join-Path $root "vendor"
New-Item -ItemType Directory -Force -Path $downloads | Out-Null
New-Item -ItemType Directory -Force -Path $vendor | Out-Null

$tesseractUrl = "https://github.com/UB-Mannheim/tesseract/releases/download/v5.4.0.20240606/tesseract-ocr-w64-setup-5.4.0.20240606.exe"
$ghostscriptUrl = "https://github.com/ArtifexSoftware/ghostpdl-downloads/releases/download/gs10071/gs10071w64.exe"
$araTraineddataUrl = "https://github.com/tesseract-ocr/tessdata_fast/raw/main/ara.traineddata"

$tesseractSetup = Join-Path $downloads "tesseract-setup.exe"
$gsSetup = Join-Path $downloads "gs-setup.exe"

# ---------------------------------------------------------------- Tesseract
Write-Output "تحميل Tesseract OCR..."
Invoke-WebRequest -Uri $tesseractUrl -OutFile $tesseractSetup

Write-Output "تثبيت Tesseract مؤقتاً..."
$sysTesseractDir = "C:\Program Files\Tesseract-OCR"
Start-Process -FilePath $tesseractSetup -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART" -Wait

$destTesseract = Join-Path $vendor "tesseract"
New-Item -ItemType Directory -Force -Path $destTesseract | Out-Null
New-Item -ItemType Directory -Force -Path "$destTesseract\tessdata" | Out-Null
Copy-Item "$sysTesseractDir\tesseract.exe" -Destination $destTesseract -Force
Get-ChildItem "$sysTesseractDir\*.dll" | Copy-Item -Destination $destTesseract -Force
Copy-Item "$sysTesseractDir\tessdata\eng.traineddata" -Destination "$destTesseract\tessdata" -Force
Copy-Item "$sysTesseractDir\tessdata\osd.traineddata" -Destination "$destTesseract\tessdata" -Force

Write-Output "تحميل بيانات اللغة العربية..."
Invoke-WebRequest -Uri $araTraineddataUrl -OutFile "$destTesseract\tessdata\ara.traineddata"

Write-Output "إزالة تثبيت Tesseract المؤقت..."
Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile","-Command","Remove-Item -Recurse -Force '$sysTesseractDir'" -Wait

# --------------------------------------------------------------- Ghostscript
Write-Output "تحميل Ghostscript..."
Invoke-WebRequest -Uri $ghostscriptUrl -OutFile $gsSetup

Write-Output "تثبيت Ghostscript مؤقتاً..."
Start-Process -FilePath $gsSetup -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART" -Wait

$sysGsRoot = Get-ChildItem "C:\Program Files\gs" -Directory | Select-Object -First 1
$destGs = Join-Path $vendor "gs"
New-Item -ItemType Directory -Force -Path $destGs | Out-Null
foreach ($folder in @("bin", "Resource", "iccprofiles", "lib")) {
    Copy-Item (Join-Path $sysGsRoot.FullName $folder) -Destination (Join-Path $destGs $folder) -Recurse -Force
}

Write-Output "إزالة تثبيت Ghostscript المؤقت..."
Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile","-Command","Remove-Item -Recurse -Force '$($sysGsRoot.Parent.FullName)'" -Wait

Write-Output ""
Write-Output "تم تجهيز vendor\tesseract و vendor\gs بنجاح."
& "$destGs\bin\gswin64c.exe" --version
& "$destTesseract\tesseract.exe" --version

