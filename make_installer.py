"""Makes the installer: python make_installer.py DOWNLOAD_ZIP OUTPUT_FOLDER
DOWNLOAD_ZIP comes from make_copy.py, so the installer holds exactly the same program as the zip.
Needs Pillow, NSIS (makensis) and MinGW-w64 (x86_64-w64-mingw32-gcc). Works on Linux: apt install nsis gcc-mingw-w64-x86-64"""
import json, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path
from PIL import Image

root = Path(__file__).resolve().parent
source, out = Path(sys.argv[1]), Path(sys.argv[2]).resolve()
NAME, CROSS = "Stream HQ Lite", "x86_64-w64-mingw32-"
# What the installer and its uninstaller know about. Something new in the zip has to be added to the uninstaller too.
KNOWN = {"app", "runtime", "tests", "HANDOFF.md", "Prompt for your AI assistant.txt", "Start here.txt"}
ZIP_ONLY = {"Start Stream HQ Lite.cmd", "Add desktop shortcut.cmd"}


def run(*command, **more):
    subprocess.run([str(part) for part in command], check=True, **more)


with tempfile.TemporaryDirectory() as work:
    work = Path(work)
    with zipfile.ZipFile(source) as bundle:
        bundle.extractall(work)
    files = work / NAME
    for name in ZIP_ONLY:
        (files / name).unlink()
    assert {path.name for path in files.iterdir()} == KNOWN, "The zip has something installer.nsi doesn't remove"
    version = json.loads((files / "app/program/version.json").read_text(encoding="utf-8"))["version"]
    four = (version.split(".") + ["0", "0", "0"])[:4]
    shutil.copy(files / "app/icon.ico", work / "icon.ico")
    shutil.copy(root / "installer/starter.manifest", work)
    side = Image.new("RGB", (164, 314), "#0B0B0D")
    picture = Image.open(files / "app/icon.png").convert("RGBA").resize((124, 124), Image.LANCZOS)
    side.paste(picture, (20, 95), picture)
    side.save(work / "side.bmp")
    run(CROSS + "windres", f"-DCOMMAS={','.join(four)}", f'-DDOTS=\\"{version}\\"', "-I", work, root / "installer/starter.rc", work / "starter.o", cwd=work)
    run(CROSS + "gcc", "-Os", "-s", "-Wall", "-Wextra", "-municode", "-mwindows", "-static", root / "installer/starter.c", work / "starter.o",
        "-o", files / f"{NAME}.exe", "-lws2_32", "-lshell32", "-lole32", "-luuid")
    size = sum(path.stat().st_size for path in files.rglob("*") if path.is_file()) // 1024
    out.mkdir(parents=True, exist_ok=True)
    target = out / "Stream-HQ-Lite-Setup.exe"
    run("makensis", "-V2", "-WX", f"-DVERSION={version}", f"-DFOUR={'.'.join(four)}", f"-DWORK={work}", f"-DFILES={files}", f"-DSIZE={size}", f"-DOUT={target}",
        root / "installer/installer.nsi")
print(target, version, target.stat().st_size)
