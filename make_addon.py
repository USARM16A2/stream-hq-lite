"""Makes the file people add in Setup: python make_addon.py addons/seven-days-plus download/7-Days-to-Die-Plus.zip"""
import sys, zipfile
from pathlib import Path

folder, out = Path(sys.argv[1]), Path(sys.argv[2])
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as bundle:
    for path in sorted(folder.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            info = zipfile.ZipInfo(path.relative_to(folder).as_posix(), (2026, 1, 1, 0, 0, 0))  # the same files make the same zip
            info.compress_type = zipfile.ZIP_DEFLATED
            bundle.writestr(info, path.read_bytes())
print(out, out.stat().st_size)
