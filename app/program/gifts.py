"""Gift names and pictures. The app comes without pictures, because they are TikTok's artwork.

gift-list.json has each gift's name, coins and where TikTok keeps its picture. The app gets the pictures from there, for people
who stream on TikTok. A new gift's picture comes from the address in the gift itself, and a user can add a pack of their own.
Pictures stay in the settings folder. Their file names carry the gift names, such as Rose.png or 0123_Rose.webp.
"""
import io
import logging
import queue
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import store

LIST = Path(__file__).with_name("gift-list.json")
PLACE = "https://p16-webcast.tiktokcdn.com/"  # where most of the list's pictures are
LIMIT = 120_000_000
ONE = 2_000_000
KINDS = {".png": "image/png", ".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif"}
SYMBOLS = {"gift": "🎁", "coins": "💰", "follow": "👤", "share": "📣", "likes": "❤️", "viewer_likes": "💙",
           "bits": "💎", "sub": "⭐", "giftsub": "🎁", "raid": "🚀", "redeem": "✨", "superchat": "💬", "jewels": "💎", "member": "⭐", "giftmember": "🎁"}


def key(name):
    """Rose, ROSE and "rose " are the same gift."""
    return "".join(c for c in str(name).casefold() if c.isalnum())


def same(one, other):
    return str(one).casefold() == str(other).casefold() or bool(key(one)) and key(one) == key(other)


def picture_kind(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    return None


def from_tiktok(address):
    """Pictures are only fetched from TikTok's own picture servers."""
    parts = urllib.parse.urlsplit(str(address))
    return parts.scheme == "https" and bool(re.fullmatch(r"([a-z0-9-]+\.)+tiktokcdn(-[a-z]+)?\.com", parts.hostname or ""))


def address_in(data):
    """The picture address in a gift event. Its place differs between TikFinity versions."""
    def look(value, depth=0):
        if isinstance(value, str):
            return value if from_tiktok(value) else None
        if depth < 5 and isinstance(value, (dict, list)):
            items = value if isinstance(value, list) else [
                v for k, v in value.items() if re.search(r"gift|image|icon|picture|url", str(k), re.I) and "profile" not in str(k).lower()]
            return next((found for v in items if (found := look(v, depth + 1))), None)
        return None
    return look(data)


def download(address):
    request = urllib.request.Request(address, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=15) as reply:
        return reply.read(ONE + 1) if from_tiktok(reply.url) else b""


class Gifts:
    def __init__(self, folder):
        self.folder, self.lock = folder / "gift-icons", threading.Lock()
        self.known = store.read_json(folder / "gifts.json") or {}  # gifts seen live: {key: [name, coins]}
        self.file, self.tried, self.jobs = folder / "gifts.json", set(), queue.Queue(200)
        self.list = [row for row in (store.read_json(LIST) or {}).get("gifts", []) if len(row) == 3]
        self.gone, self.getting, self.trouble = set(), False, ""  # gone: TikTok no longer has these
        self.read()

    # ---------- every picture in the list ----------
    def missing(self):
        return [row for row in self.list if key(row[0]) not in self.by_key and key(row[0]) not in self.gone]

    def state(self):
        return dict(stamp=self.stamp, count=len(self.icons), missing=len(self.missing()), getting=self.getting, trouble=self.trouble)

    def get(self, row):
        """True: saved. False: TikTok doesn't have it any more. Nothing: no answer, worth another try later."""
        try:
            data = download((row[2] if row[2].startswith("https:") else PLACE + row[2]) + "~tplv-obj.webp")
        except urllib.error.HTTPError as error:
            return False if error.code in (403, 404, 410) else None
        except (OSError, ValueError):
            return None
        # A number in front, so "2026 Blind box" doesn't lose its own.
        return self.save(("00_" if re.match(r"\d", row[0]) else "") + row[0], data)

    def get_all(self, wanted=lambda: True):
        """Gets what is missing, a few at a time. Stops when it isn't wanted any more, or when TikTok doesn't answer."""
        with self.lock:
            if self.getting:
                return
            self.getting, self.trouble = True, ""
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            todo = self.missing()
            with ThreadPoolExecutor(4) as pool:
                for start in range(0, len(todo), 40):
                    if not wanted():
                        break
                    part = todo[start:start + 40]
                    answers = list(pool.map(self.get, part))
                    self.gone |= {key(row[0]) for row, got in zip(part, answers) if got is False}
                    with self.lock:
                        self.read()
                    if answers.count(None) > len(part) / 2:
                        self.trouble = "TikTok's picture server didn't answer. The app tries again later."
                        break
        except OSError as error:
            logging.exception("Getting gift pictures")
            self.trouble = f"The pictures couldn't be saved: {error.strerror or error}"
        finally:
            self.getting = False

    def keep_full(self, wanted):
        """Runs all the time. Looks now and then whether pictures are missing."""
        while True:
            if wanted() and self.missing():
                self.get_all(wanted)
            time.sleep(1800 if self.trouble else 10)

    def read(self):
        """icons: {id: file}. An id is the file's name, which stays the same when a pack is added again."""
        icons = {}
        if self.folder.is_dir():
            for path in sorted(self.folder.iterdir()):
                if path.suffix.lower() in KINDS:
                    icons[path.name] = path
        names, by_key = {}, {}
        for identity in icons:
            names[identity] = re.sub(r"^\d{2,}[_ -]+", "", identity.rsplit(".", 1)[0]).replace("_", " ").strip()
            by_key.setdefault(key(names[identity]), identity)
        self.icons, self.names, self.by_key = icons, names, by_key
        self.stamp = f"{len(icons)}-{len(self.known)}"

    def find(self, name, chosen=""):
        """The icon for a gift: the one the user chose, or the one with the gift's name."""
        return chosen if chosen in self.icons else self.by_key.get(key(name), "") if key(name) else ""

    def picture(self, identity):
        path = self.icons.get(identity)
        try:
            return (path.read_bytes(), KINDS[path.suffix.lower()]) if path else None
        except OSError:  # the user removed the file
            return None

    def catalog(self):
        coins = {key(row[0]): row[:2] for row in self.list} | {k: row for k, row in self.known.items() if isinstance(row, list) and len(row) == 2}
        # A file name can't hold every mark, so the list's own spelling is shown: "Bravo!", not "Bravo".
        rows = [dict(id=i, name=row[0], coins=row[1]) for i, n in self.names.items() for row in [coins.get(key(n), [n, 0])]]
        have = {key(n) for n in self.names.values()}
        return sorted(rows + [dict(id="", name=row[0], coins=row[1]) for k, row in coins.items() if k not in have], key=lambda r: r["name"].casefold())

    def save(self, name, data):
        kind = picture_kind(data)
        name = re.sub(r"[^\w .()&'-]", "", name).strip(" .")[:80].replace(" ", "_")
        if not kind or not name or len(data) > ONE:
            return False
        (self.folder / (name + kind)).write_bytes(data)
        return True

    def add(self, name, data):
        """A pack (zip) or one picture. Returns how many pictures were added."""
        self.folder.mkdir(parents=True, exist_ok=True)
        added = 0
        with self.lock:
            if picture_kind(data):
                added += self.save(name.rsplit(".", 1)[0], data)
            else:
                try:
                    with zipfile.ZipFile(io.BytesIO(data)) as pack:
                        files = [f for f in pack.infolist() if not f.is_dir() and re.search(r"\.(png|webp|jpe?g|gif)$", f.filename, re.I)
                                 and "__MACOSX" not in f.filename]
                        if len(files) > 6000 or sum(f.file_size for f in files) > LIMIT * 2:
                            raise ValueError("That pack is too big.")
                        for file in files:
                            if file.file_size <= ONE:
                                added += self.save(re.split(r"[\\/]", file.filename)[-1].rsplit(".", 1)[0], pack.read(file))
                except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
                    raise ValueError("Choose a zip with gift pictures, or a PNG, WebP, JPG or GIF picture.") from None
            self.read()
        if not added:
            raise ValueError("No gift pictures were found in that file.")
        return added

    # ---------- learning from the live ----------
    def seen(self, name, coins, data, fetch):
        """Called for every gift. Never slows it down: a missing picture is fetched by another thread."""
        k = key(name)
        if not k:
            return
        if k not in self.known and len(self.known) < 3000 or self.known.get(k, ["", coins])[1] != coins:
            self.known[k] = [name, coins]
            self.stamp = f"{len(self.icons)}-{len(self.known)}"
            store.write_json(self.file, self.known)
        if fetch and k not in self.by_key and k not in self.tried and (address := address_in(data)):
            self.tried.add(k)
            try:
                self.jobs.put_nowait((name, address))
            except queue.Full:
                self.tried.discard(k)

    def work(self):
        while True:
            name, address = self.jobs.get()
            try:
                data = download(address)
                if picture_kind(data):
                    self.add(name + ".x", data)
            except (OSError, ValueError) as error:
                logging.info("Gift picture for %s: %s", name, error)
