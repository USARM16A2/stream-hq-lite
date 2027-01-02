"""Add-ons: a folder with addon.json and addon.py that connects another game, or an older gift tool, to the app.

They live in the settings folder under addons, so updates never touch them. web/addon-guide.txt says how to write one.
"""
import contextlib
import importlib.util
import io
import json
import logging
import os
import re
import shutil
import sys
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath

import gamemods

LIMIT = 50_000_000


class Hold(Exception):
    """Nothing happened in the game. Safe to try again later."""


class Uncertain(Exception):
    """The game may or may not have done it. Never repeated automatically."""


class Failed(Exception):
    """The game said no. Repeating will not help."""


class AddOn:
    """What the app knows about one add-on. The add-on's own code only runs while its rewards are on."""

    def __init__(self, folder):
        info = json.loads((folder / "addon.json").read_text(encoding="utf-8-sig"))
        if not isinstance(info, dict) or not isinstance(info.get("rewards"), list):
            raise ValueError("addon.json needs a name and a list of rewards.")
        self.folder, self.id = folder, folder.name
        self.name = " ".join(str(info.get("name") or folder.name).split())[:30]
        self.extends = str(info.get("extends") or "")  # "seven": adds to the built-in 7 Days to Die instead of being a game of its own. "stream": no game, see extras.py
        self.version = str(info.get("version") or "")[:20]
        self.date = str(info.get("date") or "") if re.fullmatch(r"\d{4}-\d\d-\d\d", str(info.get("date"))) else ""  # when this version came out
        self.game_mod = gamemods.spec(info.get("game_mod"))  # a part of it that goes in the game's own folder
        self.friends = info.get("friends") is True  # its game mod can take rewards from friends who join, see friends.py
        self.rewards = {}
        self.panel = info.get("panel") is True  # has its own controls on the Live tab, see panels.py
        for row in info["rewards"][:200]:
            if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,80}", str(row["id"])):
                raise ValueError(f"The reward id {str(row['id'])[:40]!r} can only use letters, numbers and _ . : -")
            self.rewards[str(row["id"])] = dict(label=str(row.get("label") or row["id"])[:80],
                                                most=max(1, min(100_000, int(row.get("max", 100)))),
                                                danger=bool(row.get("danger")))
        if not self.rewards and self.extends != "stream":
            raise ValueError("addon.json has no rewards in it.")
        self.actions = {key: row["label"] for key, row in self.rewards.items()}

    def stamp(self):
        return [(p.name, p.stat().st_mtime_ns) for p in (self.folder / "addon.json", self.folder / "addon.py")]

    def valid(self, action):
        return action in self.rewards

    def label(self, action, amount=1):
        text = self.actions.get(action, action)
        return f"{amount:,} x {text}" if amount > 1 else text

    def limit(self, action):
        return self.rewards[action]["most"] if action in self.rewards else 100

    def danger(self, action):
        return action in self.rewards and self.rewards[action]["danger"]

    def module(self):
        for known, module in list(sys.modules.items()):  # its other files too: after an update they are new ones
            if str(getattr(module, "__file__", None) or "").startswith(str(self.folder.parent) + os.sep):
                del sys.modules[known]
        name = "streamhq_addon_" + uuid.uuid4().hex[:8]  # a new name each time, so an edited file is read again
        spec = importlib.util.spec_from_file_location(name, self.folder / "addon.py")
        module = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(self.folder))
        try:
            spec.loader.exec_module(module)
        finally:
            sys.path.remove(str(self.folder))
        return module

    def open(self, _config):
        return Running(self.module().Link(self.folder))

    def ready(self, game):
        return " ".join(str(game.link.status() or f"Connected to {self.name}.").split())[:200]


class Running:
    def __init__(self, link):
        self.link = link

    def deliver(self, action, amount, sender=""):
        done = self.link.deliver(action, amount, sender)
        return amount if done is None else max(0, min(amount, int(done)))

    def creatures(self):
        return []

    def say(self, message):
        if hasattr(self.link, "say"):
            self.link.say(message)

    def close(self):
        if hasattr(self.link, "close"):
            self.link.close()


def load(folder, identity):
    if not re.fullmatch(r"[a-z0-9_-]{1,40}", str(identity)):
        raise ValueError("Unknown add-on.")
    return AddOn(folder / "addons" / identity)


def extending(folder, game):
    """The add-on that adds to a built-in game, if there is one that can be read."""
    for row in found(folder):
        if not row["problem"]:
            addon = load(folder, row["id"])
            if addon.extends == game:
                return addon
    return None


def found(folder):
    """Every add-on that is there, with what is wrong with the ones that can't be used."""
    rows = []
    place = folder / "addons"
    for path in sorted(place.iterdir()) if place.is_dir() else []:
        if (path / "addon.json").is_file() and re.fullmatch(r"[a-z0-9_-]{1,40}", path.name):
            try:
                addon = load(folder, path.name)
                rows.append(dict(id=path.name, name=addon.name, problem="") | ({"extra": True} if addon.extends == "stream" else {}))
            except (OSError, ValueError, KeyError, TypeError) as error:
                rows.append(dict(id=path.name, name=path.name, problem=str(error)[:200]))
    return rows + [dict(id=path.name, name=path.name if path != place else "Files in the add-ons folder", problem="Not added yet. Press Check the folder again.")
                   for path in strays(folder)]


def strays(folder):
    """What someone put in the add-ons folder by hand that isn't an add-on's own folder yet: a zip, one unpacked under
    another name, or loose files."""
    place, rows = folder / "addons", []
    for path in sorted(place.iterdir()) if place.is_dir() else []:
        if path.is_file() and path.suffix.lower() == ".zip":
            rows.append(path)
        elif path.is_dir() and not path.name.startswith(("Before ", "New-")):
            own = (path / "addon.json").is_file()
            if not (own and re.fullmatch(r"[a-z0-9_-]{1,40}", path.name)) and (own or any(path.glob("*/addon.json"))):
                rows.append(path)
    return rows + ([place] if (place / "addon.json").is_file() else [])


def loose(folder):
    """The parts of an add-on that was unpacked straight into the add-ons folder."""
    place, taken = folder / "addons", {p.name for p in strays(folder)}
    return [p for p in sorted(place.iterdir()) if p.name not in taken and not p.name.startswith(("Before ", "New-"))
            and not (p / "addon.json").is_file()]


def zipped(folder, path):
    """A stray as zip data, and the files to put away once it has been added."""
    if path.is_file():
        if path.stat().st_size > LIMIT:
            raise ValueError("That file is too big to be an add-on.")
        return path.read_bytes(), [path]
    parts = loose(folder) if path == folder / "addons" else [path]
    files = [f for part in parts for f in ([part] if part.is_file() else sorted(part.rglob("*"))) if f.is_file()]
    if len(files) > 2000 or sum(f.stat().st_size for f in files) > LIMIT * 2:
        raise ValueError("That folder is too big to be an add-on.")
    out, top = io.BytesIO(), path if path.is_dir() else path.parent
    with zipfile.ZipFile(out, "w", strict_timestamps=False) as bundle:
        for file in files:
            bundle.write(file, file.relative_to(top).as_posix())
    return out.getvalue(), parts


def put_away(folder, parts):
    """Out of the add-ons folder, but kept."""
    place = folder / "added add-ons" / f"{time.strftime('%Y-%m-%d %H%M%S')} {uuid.uuid4().hex[:4]}"
    place.mkdir(parents=True)
    for path in parts:
        shutil.move(str(path), str(place / path.name))


def install(folder, data, only=None, version=None, lock=None):
    """Unpack an add-on zip. One that was already there is kept next to it as a backup.

    `only`: the id it has to have. `version`: this is an update the app offered, so its code is tried first and the user's
    settings.json stays. `lock` is held while the files change places.
    """
    wrong = "That isn't a Stream HQ Lite add-on. It has to be a zip with addon.json and addon.py in it. Nothing was changed."
    place = folder / "addons"
    staging = place / ("New-" + uuid.uuid4().hex[:8])
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as bundle:
            files = [f for f in bundle.infolist() if not f.is_dir()]
            heads = sorted((PurePosixPath(f.filename).parent for f in files if PurePosixPath(f.filename).name == "addon.json"),
                           key=lambda p: len(p.parts))
            if not heads or sum(f.file_size for f in files) > LIMIT * 2 or len(files) > 2000:
                raise ValueError(wrong)
            info = json.loads(bundle.read(str(heads[0] / "addon.json")).decode("utf-8-sig"))
            identity = str(info.get("id", "")).lower()
            if not re.fullmatch(r"[a-z0-9_-]{1,40}", identity):
                raise ValueError("The add-on's id can only use small letters, numbers, - and _. Nothing was changed.")
            if only and identity != only or version and info.get("version") != version:
                raise ValueError("That is a different add-on or version. Nothing was changed.")
            for file in files:
                path = PurePosixPath(file.filename)
                if heads[0].parts and path.parts[:len(heads[0].parts)] != heads[0].parts:
                    continue
                parts = path.parts[len(heads[0].parts):]
                if not parts or not all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_. ()\-]*", part) and not part.endswith((".", " ")) for part in parts):
                    raise ValueError(f"The add-on has a file name that can't be used: {file.filename[:80]}. Nothing was changed.")
                target = staging.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(bundle.read(file))
        compile((staging / "addon.py").read_text(encoding="utf-8-sig"), "addon.py", "exec")
        addon, target = AddOn(staging), place / identity
        if version:
            try:
                addon.module()
            except Exception:
                logging.exception("The new version of add-on %s", identity)
                raise ValueError("The new version has a mistake in it, so the old one stays. Nothing was changed.") from None
        with lock or contextlib.nullcontext():
            if version and (target / "settings.json").is_file():
                shutil.copy2(target / "settings.json", staging / "settings.json")
            before = place / f"Before {time.strftime('%Y-%m-%d %H%M%S')} {uuid.uuid4().hex[:4]} {identity}"
            if target.exists():
                os.replace(target, before)
            try:
                os.replace(staging, target)
            except OSError:
                if before.exists():
                    os.replace(before, target)
                raise
        return identity
    except SyntaxError as error:
        raise ValueError(f"addon.py has a mistake on line {error.lineno}. Nothing was changed. Tell your AI assistant.") from None
    except (zipfile.BadZipFile, KeyError, TypeError, AttributeError, OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        logging.warning("Add-on refused: %s", error)
        raise ValueError(wrong) from None
    finally:
        shutil.rmtree(staging, ignore_errors=True)
