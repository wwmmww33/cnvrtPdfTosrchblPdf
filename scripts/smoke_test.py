import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import vendor_setup
from ocr_engine import find_source_files, process_file

info = vendor_setup.configure_environment()
print("vendor info:", info)

root = Path(__file__).resolve().parent.parent / "testdata"
files = find_source_files(root)
print("found files:", files)

for f in files:
    result = process_file(f, languages="ara+eng")
    print(result)
