"""Shortcuts that open the app, with its icon or one the user picked. Windows only."""
import base64
import hashlib
import logging
import os
import subprocess
from pathlib import Path

import store

NAME = "Stream HQ Lite.lnk"
PLACES = ("desktop", "start", "folder")
# Everything changeable comes in through the environment, so no name or path is ever read as a command.
SCRIPT = """$ErrorActionPreference = 'Stop'
$at = @{desktop = [Environment]::GetFolderPath('Desktop'); start = [Environment]::GetFolderPath('Programs'); folder = $env:HQ_FOLDER}
$shell = New-Object -ComObject WScript.Shell
foreach ($place in $env:HQ_PLACES.Split(',')) {
  $file = Join-Path $at[$place] $env:HQ_NAME
  if ($env:HQ_ONLY_EXISTING -and -not (Test-Path -LiteralPath $file)) { continue }
  $link = $shell.CreateShortcut($file)
  $link.TargetPath = $env:HQ_TARGET; $link.Arguments = $env:HQ_ARGUMENTS; $link.WorkingDirectory = $env:HQ_FOLDER
  $link.IconLocation = $env:HQ_ICON; $link.Description = 'Open Stream HQ Lite'; $link.Save()
}"""


def own(folder):
    return next(iter(sorted(folder.glob("shortcut-*.ico"))), None)


def icon(folder):
    """The picture on the shortcuts and the taskbar: the user's choice, or the one that came with the app."""
    return own(folder) or store.BASE / "icon.ico"


def stamp(folder):
    found = own(folder)
    return found.stem if found else ""


def available():
    return os.name == "nt" and (store.BASE.parent / "runtime/pythonw.exe").exists()


def starter():
    """Stream HQ Lite.exe, when the app came from the installer. The zip has no such file."""
    path = store.BASE.parent / "Stream HQ Lite.exe"
    return path if path.exists() else None


def make(folder, places, only_existing=False):
    places = [p for p in PLACES if p in places]
    if not places:
        raise ValueError("Choose where the shortcut goes.")
    if not available():
        raise ValueError("Shortcuts only work in the Windows download.")
    home, own_exe = store.BASE.parent, starter()
    values = dict(HQ_PLACES=",".join(places), HQ_NAME=NAME, HQ_FOLDER=str(home), HQ_TARGET=str(own_exe or home / "runtime/pythonw.exe"),
                  HQ_ARGUMENTS="" if own_exe else f'-I -B "{store.BASE / "launch.py"}"', HQ_ICON=str(icon(folder)), HQ_ONLY_EXISTING="1" if only_existing else "")
    shell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        done = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-EncodedCommand", base64.b64encode(SCRIPT.encode("utf-16-le")).decode()],
                              env={**os.environ, **values}, capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        problem = done.stderr.decode(errors="replace").strip() if done.returncode else ""
    except (OSError, subprocess.TimeoutExpired) as error:
        problem = str(error)
    if problem:
        logging.warning("Shortcut: %s", problem[:500])
        raise ValueError("Windows didn't allow the shortcut. " + ("In the Start menu, right-click Stream HQ Lite and choose Open file location to copy it from there."
                         if own_exe else "Try Add desktop shortcut in the app's folder."))


def set_icon(folder, data):
    """An .ico made by the page from the user's picture, or nothing for the app's own. Shortcuts that are there follow."""
    if data and not (data.startswith(b"\0\0\1\0") and len(data) > 22):
        raise ValueError("That picture could not be used. Try a PNG or JPG.")
    # A new name each time: Windows remembers pictures by their name.
    target = folder / f"shortcut-{hashlib.sha256(data).hexdigest()[:10]}.ico" if data else None
    if target:
        temporary = folder / "shortcut.tmp"
        temporary.write_bytes(data)
        os.replace(temporary, target)
    old = [p for p in folder.glob("shortcut-*.ico") if p != target]
    for path in old:
        path.unlink(missing_ok=True)
    if available():
        make(folder, PLACES, only_existing=True)


def beside_the_app(folder):
    """A shortcut with the icon next to Start Stream HQ Lite, which Windows shows with a plain picture."""
    link, target = store.BASE.parent / NAME, str(store.BASE.parent / "runtime/pythonw.exe")
    try:
        if available() and not starter() and not (link.exists() and target.encode("utf-16-le") in link.read_bytes()):
            make(folder, ["folder"])
    except (OSError, ValueError):
        logging.info("No shortcut beside the app.")
