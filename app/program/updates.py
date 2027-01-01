"""Finds, checks and installs updates, either from the update address or from a file the user picks.

An update is a zip with update.json ({"version", "notes"}) and program/. It is unpacked beside the old versions and
only used from the next start on. launch.py goes back by itself if it doesn't come up.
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
from pathlib import Path, PurePosixPath

import store

BASE = Path(os.environ.get("STREAMHQ_LITE_BASE") or Path(__file__).resolve().parent.parent)
HERE = Path(__file__).resolve().parent
LIMIT = 20_000_000
EVERY = 6 * 3600


def number(text):
    if not re.fullmatch(r"\d{1,4}(\.\d{1,4}){1,2}", str(text)):
        raise ValueError("That is not a Stream HQ Lite version number.")
    return tuple(int(part) for part in str(text).split("."))


def notes(value):
    return [str(line)[:200] for line in value[:12]] if isinstance(value, list) else []


def secure(url):
    parts = urllib.parse.urlsplit(url)
    return parts.scheme == "https" or (parts.scheme == "http" and parts.hostname == "127.0.0.1")


def fresh(address):
    """The same file straight from GitHub. The usual address can hand out a saved copy for about 5 minutes."""
    found = re.fullmatch(r"https://raw\.githubusercontent\.com/([^/]+/[^/]+)/([^/]+)/(.+)", address)
    return f"https://api.github.com/repos/{found[1]}/contents/{found[3]}?ref={found[2]}" if found else address


def download(url, limit):
    if not secure(url):
        raise ValueError("The update address has to start with https.")
    request = urllib.request.Request(url, headers={"User-Agent": "StreamHQLite", "Cache-Control": "no-cache",
                                                   "Accept": "application/vnd.github.raw, */*"})
    with urllib.request.urlopen(request, timeout=20) as reply:
        if not secure(reply.url):
            raise ValueError("The update address sent the app somewhere unsafe.")
        data = reply.read(limit + 1)
    if len(data) > limit:
        raise ValueError("The update is too big.")
    return data


class Updates:
    def __init__(self, folder):
        self.versions = folder / "versions"
        self.version = json.loads((HERE / "version.json").read_text(encoding="utf-8"))["version"]
        self.address = str((store.read_json(BASE / "updates.json") or {}).get("address", ""))
        built_in = str((store.read_json(HERE / "version.json") or {}).get("address", ""))
        self.support = str((store.read_json(HERE / "version.json") or {}).get("support", ""))  # where reports go, such as a Discord invite
        self.support = self.support if self.support.startswith("https://") else ""
        self.reports = str((store.read_json(HERE / "version.json") or {}).get("reports", ""))  # the relay that reports are sent to
        self.reports = self.reports if secure(self.reports) else ""
        self.address = built_in or self.address  # an update may move the address
        self.lock = threading.Lock()
        self.offer, self.message, self.busy = None, "", False

    def saved(self):
        return store.read_json(self.versions / "state.json") or {}

    def healthy(self):
        state = self.saved()
        if state.get("tries"):
            state["tries"] = 0
            store.write_json(self.versions / "state.json", state)
        try:
            self.share()
        except OSError:
            logging.exception("Sharing this version")

    def share(self):
        """A newer download was started. Older copies of the app, and shortcuts to them, start this version from now on."""
        if HERE != BASE.resolve() / "program":
            return
        with self.lock:
            state = self.saved()
            if self.version in state.get("bad", []) or number(state.get("current") or "0.0") >= number(self.version):
                return
            staging = self.versions / ("new-" + uuid.uuid4().hex[:8])
            try:
                shutil.copytree(HERE, staging, ignore=shutil.ignore_patterns("__pycache__"))
                shutil.rmtree(self.versions / self.version, ignore_errors=True)
                os.replace(staging, self.versions / self.version)
            finally:
                shutil.rmtree(staging, ignore_errors=True)
            state.update(current=self.version, previous="", tries=0)
            store.write_json(self.versions / "state.json", state)

    def state(self):
        saved = self.saved()
        return dict(version=self.version, automatic=bool(self.address), offer=self.offer, message=self.message, support=self.support, reports=bool(self.reports),
                    busy=self.busy, failed=saved.get("failed", ""), back=HERE.parent == self.versions.resolve() and saved.get("current") == self.version)

    def check(self, by_hand=False):
        if not self.address:
            return
        try:
            try:
                latest = json.loads(download(fresh(self.address) if by_hand else self.address, 100_000))
            except OSError:
                latest = json.loads(download(self.address, 100_000))
            new, offer = number(latest["version"]), None
            if new > number(self.version) and (by_hand or latest["version"] not in self.saved().get("bad", [])):
                offer = dict(version=latest["version"], notes=notes(latest.get("notes")),
                             url=urllib.parse.urljoin(self.address, str(latest["file"])), sha256=str(latest["sha256"]).lower())
            self.offer = offer
            self.message = "" if offer else "You have the newest version."
        except (OSError, ValueError, KeyError, TypeError) as error:
            logging.warning("Update check: %s", error)
            if by_hand:
                self.message = "Couldn't check for updates. Try again later."

    def watch(self, stopping):
        while True:
            self.check()
            if stopping.wait(EVERY):
                return

    def install_offer(self):
        offer = self.offer
        if not offer:
            raise ValueError("There is no update waiting.")
        try:
            data = download(offer["url"], LIMIT)
        except OSError as error:
            logging.warning("Update download: %s", error)
            raise ValueError("The update couldn't be downloaded. Nothing was changed.") from None
        if hashlib.sha256(data).hexdigest() != offer["sha256"]:
            raise ValueError("The download was damaged. Nothing was changed. Try again.")
        self.install(data, offer["version"])

    def install(self, data, expected=None):
        with self.lock:
            staging = self.versions / ("new-" + uuid.uuid4().hex[:8])
            try:
                version = self.unpack(data, staging, expected)
                store.back_up(self.versions.parent, f"{time.strftime('%Y-%m-%d %H%M%S')} before {version}")
                target = self.versions / version
                shutil.rmtree(target, ignore_errors=True)
                os.replace(staging, target)
            finally:
                shutil.rmtree(staging, ignore_errors=True)
            state = self.saved()
            old = state.get("current", "")
            state.update(current=version, previous=old if old != version else "", tries=0, failed="", at=time.time(),
                         bad=[bad for bad in state.get("bad", []) if bad != version])
            store.write_json(self.versions / "state.json", state)
            for path in self.versions.iterdir():
                if path.is_dir() and path.name not in (version, old):
                    shutil.rmtree(path, ignore_errors=True)

    def unpack(self, data, staging, expected):
        wrong = "That isn't a Stream HQ Lite update file. Nothing was changed."
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as bundle:
                info = json.loads(bundle.read("update.json"))
                version = str(info["version"])
                if number(version) <= number(self.version):
                    raise ValueError(f"That file is version {version}. You already have {self.version}.")
                if expected and version != expected:
                    raise ValueError(wrong)
                files = [f for f in bundle.infolist() if f.filename.startswith("program/") and not f.is_dir()]
                if sum(f.file_size for f in files) > LIMIT * 2 or len(files) > 500:
                    raise ValueError(wrong)
                for file in files:
                    parts = PurePosixPath(file.filename).parts[1:]
                    if not parts or not all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.\-]*", part) for part in parts):
                        raise ValueError(wrong)
                    path = staging.joinpath(*parts)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(bundle.read(file))
            if json.loads((staging / "version.json").read_text(encoding="utf-8"))["version"] != version:
                raise ValueError(wrong)
            for path in [staging / "main.py", *staging.rglob("*.py")]:
                compile(path.read_text(encoding="utf-8"), path.name, "exec")
            return version
        except (zipfile.BadZipFile, KeyError, TypeError, OSError, SyntaxError, UnicodeDecodeError, json.JSONDecodeError) as error:
            logging.warning("Update refused: %s", error)
            raise ValueError(wrong) from None

    def go_back(self):
        state = self.saved()
        if HERE.parent != self.versions.resolve() or state.get("current") != self.version:
            raise ValueError("There is no earlier version to go back to.")
        state.update(bad=sorted({*state.get("bad", []), self.version}), current=state.get("previous", ""), previous="", tries=0)
        store.write_json(self.versions / "state.json", state)
