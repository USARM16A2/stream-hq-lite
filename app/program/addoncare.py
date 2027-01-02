"""Looks after the add-ons that are installed: newer versions, files that went missing, removing one, and the part that sits in a game.

Newer versions are listed in addons.json next to the app's own latest.json. Nothing is installed until the user presses the button.
A copy of each add-on is kept in "add-on copies", so one whose files were deleted can be put back, also without internet.
"""
import hashlib
import io
import json
import logging
import os
import re
import shutil
import threading
import time
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path

import addons
import gamemods
import store
from updates import EVERY, HERE, download, fresh, notes, number

TEST = HERE / "test-addons" / "addons.json"  # only in a test copy: updates to try before they are published


def newer(one, other):
    """Whether version `one` is above `other`. An add-on without a proper version was made by someone else and is left alone."""
    try:
        return number(one) > number(other)
    except ValueError:
        return False


class AddonCare:
    def __init__(self, engine):
        self.engine, self.folder, self.copies = engine, engine.folder, engine.folder / "add-on copies"
        self.lock = threading.Lock()
        self.saved = {"removed": [], "game_folders": {}} | (store.read_json(self.copies / "state.json") or {})
        self.offers, self.message, self.mods, self.names = {}, "", {}, {}
        self.address = TEST.as_uri() if TEST.is_file() else urllib.parse.urljoin(engine.updates.address, "addons.json") if engine.updates.address else ""
        self.refresh()

    def save(self):
        self.copies.mkdir(parents=True, exist_ok=True)
        store.write_json(self.copies / "state.json", self.saved)

    # ---------- what is there ----------
    def whole(self, identity):
        return all((self.folder / "addons" / identity / name).is_file() for name in ("addon.json", "addon.py"))

    def good(self):
        for row in addons.found(self.folder):
            if not row["problem"] and self.whole(row["id"]):
                try:
                    yield addons.load(self.folder, row["id"])
                except (OSError, ValueError, KeyError, TypeError):
                    pass

    def refresh(self):
        """Keeps the copies and what is known about the games up to date."""
        mods = {}
        for addon in self.good():
            if addon.id in self.saved["removed"]:  # it was added again
                self.saved["removed"].remove(addon.id)
                self.save()
            try:
                self.keep(addon)
                if addon.game_mod:
                    mods[addon.id] = gamemods.look(addon, self.saved["game_folders"].get(addon.id, ""))
            except (OSError, zipfile.BadZipFile) as error:
                logging.warning("Add-on %s: %s", addon.id, error)
        names = {}
        for path in self.copies.glob("*.zip"):
            try:
                names[path.stem] = self.name_in(path)
            except (OSError, ValueError, KeyError, StopIteration, zipfile.BadZipFile) as error:
                logging.warning("The copy of add-on %s: %s", path.stem, error)
        self.mods, self.names = mods, names

    @staticmethod
    def name_in(path):
        with zipfile.ZipFile(path) as bundle:
            head = next(n for n in sorted(bundle.namelist(), key=lambda n: n.count("/")) if n.rsplit("/", 1)[-1] == "addon.json")
            return " ".join(str(json.loads(bundle.read(head).decode("utf-8-sig")).get("name") or path.stem).split())[:30]

    def keep(self, addon):
        copy, rows = self.copies / f"{addon.id}.zip", [p for p in addon.folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix not in (".log", ".pyc")]
        if copy.is_file() and max(p.stat().st_mtime for p in rows) <= copy.stat().st_mtime:
            with zipfile.ZipFile(copy) as bundle:
                if {i.filename: i.file_size for i in bundle.infolist()} == {p.relative_to(addon.folder).as_posix(): p.stat().st_size for p in rows}:
                    return
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as bundle:
            for path in rows:
                bundle.write(path, path.relative_to(addon.folder).as_posix())
        self.copies.mkdir(parents=True, exist_ok=True)
        part = copy.with_suffix(".part")
        part.write_bytes(out.getvalue())
        os.replace(part, copy)

    def look_again(self):
        """After something was added by hand."""
        with self.lock:
            self.refresh()

    def missing(self):
        """Add-ons that were here, or that a profile needs, and whose files are gone."""
        profiles = {p["kind"][6:]: p["name"] for p in self.engine.settings["profiles"] if p["kind"].startswith("addon:")}
        rows = []
        for identity in sorted({*self.names, *profiles}):
            if re.fullmatch(r"[a-z0-9_-]{1,40}", identity) and not self.whole(identity):
                rows.append(dict(id=identity, name=self.names.get(identity) or self.offers.get(identity, {}).get("name") or profiles[identity],
                                 removed=identity in self.saved["removed"], can=identity in self.names or self.fits(self.offers.get(identity))))
        return [r for r in rows if not r["removed"] or r["id"] in profiles]

    def fits(self, offer):
        return bool(offer) and not newer(offer["needs"], self.engine.updates.version)

    def state(self):
        missing = self.missing()
        gone, rows = {r["id"] for r in missing}, []
        for row in self.engine.extras.found():
            if row["id"] in gone:
                continue
            row = dict(id=row["id"], name=row["name"], problem=row["problem"], version="", date="", newest=False, offer=None, needs="", mod="", game="", installed=(self.folder / "addons" / row["id"] / "addon.json").is_file())
            if row["installed"] and not row["problem"]:
                try:
                    addon = addons.load(self.folder, row["id"])
                except (OSError, ValueError, KeyError, TypeError):
                    continue
                offer = self.offers.get(row["id"])
                row.update(version=addon.version, date=addon.date, mod=self.mods.get(row["id"], ""), game=addon.game_mod["steam"] if addon.game_mod else "")
                if offer and offer["version"] == addon.version:  # seen in the list, so this is known and not a guess
                    row.update(newest=True, date=addon.date or offer["date"])
                if offer and newer(offer["version"], addon.version):
                    row.update(dict(offer=dict(version=offer["version"], date=offer["date"], notes=offer["notes"])) if self.fits(offer) else dict(needs=offer["version"]))
            rows.append(row)
        return dict(rows=rows, missing=missing, message=self.message)

    # ---------- newer versions ----------
    def get(self, url, limit):
        if url.startswith("file:"):  # a test copy
            return (TEST.parent / url.rsplit("/", 1)[-1]).read_bytes()
        return download(url, limit)

    def check(self, by_hand=False):
        if not self.address:
            return
        try:
            try:
                data = self.get(fresh(self.address) if by_hand else self.address, 200_000)
            except OSError:
                data = self.get(self.address, 200_000)
            offers = {}
            for row in json.loads(data)["addons"][:200]:
                try:
                    number(row["version"]), number(row.get("needs", "1.0"))
                    if re.fullmatch(r"[a-z0-9_-]{1,40}", row["id"]) and re.fullmatch(r"[0-9a-f]{64}", row["sha256"]):
                        date = str(row.get("date") or "")
                        offers[row["id"]] = dict(name=str(row["name"])[:30], date=date if re.fullmatch(r"\d{4}-\d\d-\d\d", date) else "", version=row["version"], needs=row.get("needs", "1.0"), notes=notes(row.get("notes")),
                                                 url=urllib.parse.urljoin(self.address, str(row["file"])), sha256=row["sha256"])
                except (ValueError, KeyError, TypeError) as error:
                    logging.warning("An add-on in the list was skipped: %s", error)
            self.offers, self.message = offers, ""
        except (OSError, ValueError, KeyError, TypeError) as error:
            logging.warning("Add-on check: %s", error)
            if by_hand:
                self.message = "Couldn't check for newer add-ons. Try again later."

    def watch(self, stopping):
        last = None
        while True:
            if last is None or time.monotonic() - last > EVERY:
                self.check()
                last = time.monotonic()
            if stopping.wait(20):
                return
            try:
                with self.lock:
                    self.refresh()
            except Exception:
                logging.exception("Looking after the add-ons")

    def fetch(self, offer):
        try:
            data = self.get(offer["url"], addons.LIMIT)
        except OSError as error:
            logging.warning("Add-on download: %s", error)
            raise ValueError(f"{offer['name']} couldn't be downloaded. Nothing was changed.") from None
        if hashlib.sha256(data).hexdigest() != offer["sha256"]:
            raise ValueError(f"The download of {offer['name']} was damaged. Nothing was changed. Try again.")
        return data

    def put(self, identity, data, version=None):
        """Changes the files between two rewards, so none is lost. Rewards may stay on: the link to the game is opened again by itself."""
        addons.install(self.folder, data, only=identity, version=version, lock=self.engine.lock)
        if identity in self.saved["removed"]:
            self.saved["removed"].remove(identity)
            self.save()
        self.engine.extras.load()

    def update(self, identity=None):
        """One add-on, or all that have a newer version. Returns what to tell the user."""
        with self.lock:
            wanted = [r for r in self.state()["rows"] if r["offer"] and identity in (None, r["id"])]
            if not wanted:
                raise ValueError("There is no newer version waiting.")
            told, done = [], 0
            for row in wanted:
                offer = self.offers[row["id"]]
                try:
                    self.engine.panels.check_free(row["id"], row["name"])
                    had = self.mods.get(row["id"]) in ("old", "same")
                    self.put(row["id"], self.fetch(offer), offer["version"])
                    done += 1
                    told.append(f"{row['name']} {offer['version']} is ready.")
                    self.refresh()
                    if had and self.mods.get(row["id"]) == "old":
                        try:
                            self.change_mod(row["id"])
                            told.append(f"Its part in {row['game']} is updated too.")
                        except ValueError as error:
                            told.append(f"Its part in the game still has to be updated. {error}")
                except ValueError as error:
                    told.append(str(error))
            self.refresh()
            if not done:
                raise ValueError(" ".join(told))
            return " ".join(told)

    # ---------- files that went missing, and removing ----------
    def restore(self, identity=None):
        """One add-on, or all whose files are gone."""
        if identity is None:
            told = [self.restore(r["id"]) for r in self.missing() if r["can"] and not r["removed"]]
            if not told:
                raise ValueError("Nothing is missing.")
            return " ".join(told)
        with self.lock:
            row = next((r for r in self.missing() if r["id"] == identity), None)
            if not row:
                raise ValueError("That add-on is already here.")
            copy = self.copies / f"{identity}.zip"
            if identity in self.names and copy.is_file():
                data = copy.read_bytes()
            elif self.fits(self.offers.get(identity)):
                data = self.fetch(self.offers[identity])
            else:
                raise ValueError("There is no copy of it. Download it again, then press Add a downloaded add-on.")
            self.put(identity, data)
            self.refresh()
            return f"{row['name']} is back."

    def remove(self, identity):
        """Takes an add-on out. Its profile, rewards and whatever it made, such as a world, stay."""
        with self.lock:
            if self.engine.rewards_on:
                raise ValueError("Turn rewards off first.")
            row = next((r for r in [*self.state()["rows"], *self.missing()] if r["id"] == identity), None)
            if not row or not re.fullmatch(r"[a-z0-9_-]{1,40}", str(identity)):
                raise ValueError("That add-on isn't here any more.")
            place = self.folder / "addons" / identity
            if self.whole(identity) and not row["problem"]:
                self.engine.panels.check_free(identity, row["name"])
                addon = addons.load(self.folder, identity)
                if addon.game_mod and gamemods.look(addon, self.saved["game_folders"].get(identity, "")) in ("old", "same"):
                    gamemods.change(addon, self.folder, self.saved["game_folders"].get(identity, ""), remove=True)
                self.engine.panels.let_go(identity)
            if place.exists():
                away = self.folder / "removed add-ons" / f"{time.strftime('%Y-%m-%d %H%M%S')} {uuid.uuid4().hex[:4]} {identity}"
                away.parent.mkdir(exist_ok=True)
                with self.engine.lock:
                    try:
                        os.replace(place, away)
                    except OSError as error:
                        logging.warning("Removing %s: %s", identity, error)
                        raise ValueError("Its files are open in another program. Close that, then try again.") from None
            (self.copies / f"{identity}.zip").unlink(missing_ok=True)
            if identity not in self.saved["removed"]:
                self.saved["removed"].append(identity)
            self.save()
            if self.engine.row()["kind"] == "addon:" + identity:
                self.engine.update_settings({"profile": "general"})
            self.engine.extras.load()
            self.refresh()
            return f"{row['name']} was removed."

    # ---------- the part that sits in the game ----------
    def change_mod(self, identity):
        addon = addons.load(self.folder, identity)
        if not addon.game_mod:
            raise ValueError("That add-on has nothing in the game's folder.")
        gamemods.change(addon, self.folder, self.saved["game_folders"].get(identity, ""))
        self.mods[identity] = "same"
        return addon

    def game_part(self, identity, chosen=None):
        with self.lock:
            if chosen is not None:
                addon, chosen = addons.load(self.folder, identity), str(chosen).strip().strip('"')[:400]
                if not addon.game_mod or not gamemods.find(addon.game_mod, chosen or "?"):
                    raise ValueError("That isn't the game's folder.")
                self.saved["game_folders"][identity] = chosen
                self.save()
            addon = self.change_mod(identity)
            return f"Done. Start {addon.game_mod['steam']} again to use it."
