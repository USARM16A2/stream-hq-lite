"""The part of an add-on that sits in the game's own folder: puts it there, says whether it is the same one, and takes it out.

addon.json says what it is, see web/addon-guide.txt:
"game_mod": {"folder": "MyMod", "steam": "The Game", "has": "TheGame_Data", "into": "Mods", "programs": ["TheGame.exe"]}
Nothing else in the game is touched. What was there before is moved to "game mod backups" in the settings folder.
"""
import csv
import logging
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

NAME = r"[A-Za-z0-9_][A-Za-z0-9_. \-]{0,60}"


def spec(value):
    """What addon.json says, or nothing. Only plain names, so it can't point outside the game's folder."""
    if not isinstance(value, dict):
        return None
    names = {key: str(value.get(key) or "") for key in ("folder", "steam", "has")} | {"into": str(value.get("into") or "Mods")}
    programs = [str(p) for p in value.get("programs") or []]
    if not all(re.fullmatch(NAME, x) and not x.endswith((".", " ")) for x in [*names.values(), *programs]) or not programs:
        raise ValueError("game_mod in addon.json needs folder, steam, has and programs, all plain names.")
    user = str(value.get("user_mods") or "")
    if user and not all(re.fullmatch(NAME, part) and not part.endswith((".", " ")) for part in user.split("/")):
        raise ValueError("user_mods in addon.json has to be plain folder names with / between them.")
    return names | {"programs": programs, "user_mods": user}


def spot(mod, place):
    """Where the mod is or goes. Some games also load mods from the user's own folder; one that is already there stays there, because two copies clash."""
    if mod["user_mods"] and os.environ.get("APPDATA"):
        own = Path(os.environ["APPDATA"], *mod["user_mods"].split("/"), mod["folder"])
        if own.is_dir():
            return own
    return place / mod["into"] / mod["folder"]


def steam_folders():
    try:
        import winreg
    except ImportError:
        return []
    places = []
    for root, key, value in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"), (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
        try:
            with winreg.OpenKey(root, key) as entry:
                places.append(Path(str(winreg.QueryValueEx(entry, value)[0])))
        except OSError:
            pass
    return places


def find(mod, chosen=""):
    """The game's folder: the one the user typed, otherwise Steam's."""
    def game(path):
        try:
            return (path / mod["has"]).is_dir()
        except OSError:  # a drive that is unplugged
            return False
    if chosen:
        return Path(chosen) if game(Path(chosen)) else None
    roots = steam_folders()
    for root in list(roots):
        try:
            text = (root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        roots += [Path(found.replace("\\\\", "\\")) for found in re.findall(r'"path"\s+"([^"]+)"', text)]
    return next((path for path in (root / "steamapps" / "common" / mod["steam"] for root in roots) if game(path)), None)


def files(folder):
    return {p.relative_to(folder).as_posix(): p for p in folder.rglob("*") if p.is_file()}


def look(addon, chosen=""):
    """"lost" (no game found), "missing", "old" or "same"."""
    place = find(addon.game_mod, chosen)
    if not place:
        return "lost"
    ours, theirs = addon.folder / addon.game_mod["folder"], spot(addon.game_mod, place)
    if not theirs.is_dir():
        return "missing"
    there = files(theirs)
    return "same" if all(name in there and there[name].read_bytes() == path.read_bytes() for name, path in files(ours).items()) else "old"


def running(programs):
    if os.name != "nt":
        return False
    try:
        shown = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, errors="replace", timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
        names = {row[0].lower() for row in csv.reader(shown.stdout.splitlines()) if row}
    except (OSError, subprocess.SubprocessError) as error:
        logging.warning("Looking for the game: %s", error)
        return False  # Windows refuses to move files that the game has open, so nothing breaks
    return any(p.lower() in names for p in programs)


def change(addon, folder, chosen="", remove=False):
    """Puts the mod in the game, or takes it out. Complete or not at all."""
    mod, name = addon.game_mod, addon.game_mod["steam"]
    place = find(mod, chosen)
    if not place:
        raise ValueError(f"{name} wasn't found.")
    if running(mod["programs"]):
        raise ValueError(f"{name} is open. Close it, then try again.")
    source, target, mark = addon.folder / mod["folder"], spot(mod, place), uuid.uuid4().hex[:8]
    new, old = target.parents[1] / f"StreamHQ-new-{mark}", target.parents[1] / f"StreamHQ-old-{mark}"  # beside the mods folder, so the game never loads a half or second one
    try:
        if not remove:
            if not files(source):
                raise ValueError("The add-on's files are incomplete. Add the add-on again.")
            shutil.copytree(source, new)
            target.parent.mkdir(exist_ok=True)
        if target.exists():
            os.replace(target, old)
        if not remove:
            try:
                os.replace(new, target)
            except OSError:
                if old.exists():
                    os.replace(old, target)
                raise
    except OSError as error:
        logging.warning("The game's mod folder: %s", error)
        raise ValueError(f"The files in {name} couldn't be changed. Close the game, then try again.") from None
    finally:
        shutil.rmtree(new, ignore_errors=True)
    if old.exists():
        try:
            kept = folder / "game mod backups" / f"{time.strftime('%Y-%m-%d %H%M%S')} {mark[:4]}"
            kept.mkdir(parents=True)
            shutil.move(str(old), str(kept / mod["folder"]))
        except OSError as error:
            logging.warning("The old game mod stays in %s: %s", old, error)
