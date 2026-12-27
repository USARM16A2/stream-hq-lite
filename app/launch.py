"""Starts the newest working version. This file and the program folder beside it are never changed by an update,
so there is always a version to fall back to. Updates live in the settings folder under versions."""
import json
import logging
import logging.handlers
import os
import runpy
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("STREAMHQ_LITE_DATA") or Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Stream HQ Lite")
STATE = DATA / "versions" / "state.json"


def number(text):
    try:
        return tuple(int(part) for part in str(text).split("."))
    except ValueError:
        return (0,)


def read(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def write(state):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    temporary = STATE.with_suffix(".tmp")
    temporary.write_text(json.dumps(state), encoding="utf-8")
    os.replace(temporary, STATE)


def folder(version):
    path = DATA / "versions" / str(version)
    return path if version and (path / "main.py").is_file() else None


def undo(state):
    """The current update doesn't work: remember that, and use the one before it."""
    bad = state.get("current")
    state.update(bad=sorted({*state.get("bad", []), bad}), current=state.get("previous", ""), previous="", tries=0, failed=bad)


def choose():
    state = read(STATE)
    built_in = read(BASE / "program" / "version.json").get("version", "0")
    if state.get("current") and state.get("tries", 0) >= 2:  # started twice and never came up properly
        undo(state)
    current = state.get("current", "")
    if folder(current) and number(current) > number(built_in):
        state["tries"] = state.get("tries", 0) + 1
        write(state)
        return folder(current), True
    if current:
        state.update(current="", previous="", tries=0)
    if state:
        write(state)
    return BASE / "program", False


def tell(text):
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "Stream HQ Lite", 0x30)
    else:
        print(text, file=sys.stderr)


def start():
    DATA.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=[
        logging.handlers.RotatingFileHandler(DATA / "log.txt", maxBytes=500_000, backupCount=1, encoding="utf-8")])
    program, updated = choose()
    os.environ["STREAMHQ_LITE_BASE"] = str(BASE)
    sys.path.insert(0, str(program))
    try:
        runpy.run_path(str(program / "main.py"), run_name="__main__")
    except Exception as problem:
        logging.exception("Stopped")
        state = read(STATE)
        if updated and state.get("tries", 0):
            undo(state)
            write(state)
            subprocess.Popen([sys.executable, "-I", "-B", str(BASE / "launch.py")])
        else:
            tell(f"Stream HQ Lite stopped: {problem}")


if __name__ == "__main__":
    start()
