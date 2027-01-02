"""The private Minecraft world that Stream HQ Lite makes, starts and stops itself. Everything is in the folder Minecraft
next to the app's settings: options.txt, and world with the server, its Java and the world itself.

It only listens on this PC. The server and Java come from Mojang, checked against the checksums Mojang gives for them.
"""
import hashlib
import json
import logging
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from addons import Failed, Hold, Uncertain

VERSIONS = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
JAVAS = "https://piston-meta.mojang.com/v1/products/java-runtime/2ec0cc96c44e5a76b9c8b7c39df7210883d12871/all.json"
AGREEMENT = "https://www.minecraft.net/en-us/eula"
PORT, CONSOLE = 25570, 25580  # not Minecraft's usual ones, so a server the user already has isn't in the way
ADDRESS = f"localhost:{PORT}"
OLD_START = "Start test world.cmd"  # only in worlds made by the first test versions of this add-on
OLD_PLACE = Path.home() / "Stream HQ Minecraft test"
LEVEL = "test-world"


def read_lines(path):
    """key=value lines, as in options.txt and server.properties."""
    rows = {}
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        key, equals, value = line.partition("=")
        if equals and not line.lstrip().startswith("#"):
            rows[key.strip()] = value.strip()
    return rows


def set_line(path, key, value):
    rows = path.read_text(encoding="utf-8-sig", errors="replace").splitlines() if path.exists() else []
    rows = [r for r in rows if r.partition("=")[0].strip() != key] + [f"{key}={value}"]
    new = path.with_name(path.name + ".new")
    new.write_text("\n".join(rows) + "\n", encoding="utf-8")
    os.replace(new, path)


def fetch(url, sha1=""):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as reply:
                data = reply.read()
            if sha1 and hashlib.sha1(data).hexdigest() != sha1:
                raise OSError("a download was damaged")
            return data
        except OSError:
            if attempt == 2:
                raise
            time.sleep(1)


def newest():
    """Mojang's description of the newest Minecraft."""
    listed = json.loads(fetch(VERSIONS))
    row = next(v for v in listed["versions"] if v["id"] == listed["latest"]["release"])
    return json.loads(fetch(row["url"], row["sha1"]))


def get_java(component, place):
    """The Java that Mojang gives its own launcher for this version of the game, in a folder of its own."""
    system = {"Windows": "windows-arm64" if platform.machine() == "ARM64" else "windows-x64", "Linux": "linux"}.get(platform.system(), "")
    program = place / "bin" / ("java.exe" if os.name == "nt" else "java")
    if program.exists():
        return program
    offers = json.loads(fetch(JAVAS)).get(system, {}).get(component)
    if not offers:
        raise Failed("Mojang has no Java for this computer.")
    offer = offers[0]["manifest"]
    new = place.with_name(place.name + ".new")
    shutil.rmtree(new, ignore_errors=True)
    files = json.loads(fetch(offer["url"], offer["sha1"]))["files"]

    def get(item):
        name, row = item
        target = (new / name).resolve()
        if new.resolve() not in target.parents:
            raise OSError("a file name that can't be right")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(fetch(row["downloads"]["raw"]["url"], row["downloads"]["raw"]["sha1"]))
        if row.get("executable"):
            target.chmod(0o755)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(get, [(n, r) for n, r in files.items() if r["type"] == "file"]))
    for name, row in files.items():  # only on Linux
        if row["type"] == "link":
            (new / name).parent.mkdir(parents=True, exist_ok=True)
            (new / name).symlink_to(row["target"])
    os.replace(new, place)
    return program


class World:
    """What the buttons do. `ask` sends one line to the running world's console."""

    def __init__(self, place, ask):
        self.place, self.ask = place, ask  # place: the folder Minecraft
        self.home, self.options = place / "world", place / "options.txt"
        self.lock = threading.Lock()
        self.busy, self.problem, self.newer = "", "", ""
        self.process, self.ready, self.stopping = None, False, 0
        self.seen, self.looked = False, 0

    # ---------- what is there ----------
    def folder(self):
        """The server that rewards go to, or a world from the first test versions that was left where they put it."""
        try:
            chosen = self.place / read_lines(self.options)["server_folder"]
        except (OSError, KeyError):
            chosen = None
        return next((f for f in (chosen, None if self.made() else OLD_PLACE) if f and (f / "server.properties").is_file()), None)

    def info(self):
        try:
            return json.loads((self.home / "about.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def made(self):
        return bool(self.info())

    def answers(self):
        """Whether a world that this program didn't start itself is open, such as after an update of the app."""
        if time.monotonic() - self.looked > 5:
            try:
                socket.create_connection(("127.0.0.1", CONSOLE), timeout=.3).close()
                self.seen = True
            except OSError:
                self.seen = False
            self.looked = time.monotonic()
        return self.seen

    def log_tail(self):
        try:
            with (self.home / "window.txt").open("rb") as file:
                file.seek(max(0, file.seek(0, 2) - 60_000))
                return file.read().decode("utf-8", errors="replace")
        except OSError:
            return ""

    def running(self):
        """"", "starting" or "ready"."""
        if self.process:
            if self.process.poll() is not None:
                wanted, self.process, self.looked = self.stopping, None, 0
                self.ready, self.stopping = False, 0
                if not wanted:
                    last = [x for x in self.log_tail().splitlines() if "ERROR" in x or "FATAL" in x or "Exception" in x]
                    logging.warning("The Minecraft world closed by itself: %s", last[-3:])
                    self.problem = "The world closed by itself. Press Start my world to open it again. If it keeps happening, send a problem report from Setup."
                return ""
            self.ready = self.ready or "RCON running on" in self.log_tail()
            return "ready" if self.ready else "starting"
        if self.answers():
            return "ready"
        self.stopping = 0
        return ""

    # ---------- what the page shows ----------
    def state(self):
        with self.lock:
            return dict(title="My Minecraft world", **self.shown())

    def shown(self):
        if self.busy:
            return dict(text=self.busy, status="waiting")
        running, folder = self.running(), self.folder()
        trouble = dict(text=self.problem, status="problem") if self.problem else {}
        stop = dict(id="stop", label="Stop my world")
        if running and self.stopping:
            return dict(text="Saving and closing the world.", status="waiting", buttons=[stop | dict(off=True)])
        if running == "starting":
            return dict(text="The world is starting. The first time takes a minute or two.", status="waiting", buttons=[stop | dict(off=True)])
        old = folder and folder != self.home and (folder / OLD_START).is_file()
        if running and folder == self.home:
            version = self.info().get("version")
            return dict(text="Your world is open. Minecraft can join it.", status="ready", copy=ADDRESS,
                        notes=[f"Open Minecraft: Java Edition{f', version {version}' if version else ''}.", "Choose Multiplayer, then Direct Connection.", "Paste the address above and join.", "Turn rewards on below."], buttons=[stop])
        if old:
            return dict(text="You already made a test world. Press the button to bring it into this app and open it. Everything in it is kept, and its old folder goes away.",
                        buttons=[dict(id="move", label="Use my test world", main=True)]) | trouble
        if folder and folder != self.home:
            return dict(text=f"Rewards go to your own server in {folder}. Start and stop it yourself.")
        if self.made():
            buttons = [dict(id="start", label="Start my world", main=True)]
            if self.newer:
                buttons.append(dict(id="update", label=f"Update it to Minecraft {self.newer}"))
            return dict(text=f"Your world is closed. It's for Minecraft {self.info()['version']}.", buttons=buttons + ([dict(id="folder", label="Open its folder")] if hasattr(os, "startfile") else [])) | trouble
        return dict(text="Rewards need a world that this app can reach. It can make one for you, just on this PC. Your own worlds stay as they are.",
                    link=["Read Mojang's agreement", AGREEMENT], check="I've read Mojang's agreement for Minecraft and I agree to it",
                    buttons=[dict(id="make", label="Make my world", main=True, checked=True)]) | trouble

    # ---------- buttons ----------
    def press(self, button, checked):
        with self.lock:
            if self.busy:
                raise Failed("One moment, it's still busy.")
            self.looked = 0
            old = self.folder() and (self.folder() / OLD_START).is_file()
            if button == "move" and old:  # also when it is open in its own window
                return self.work("Bringing your world into the app. This takes a minute or two.", self.move)
            running = self.running()
            if button == "stop":
                return self.stop() if running == "ready" else None
            if running:
                raise Failed("Stop the world first.")
            if button == "make":
                if not checked:
                    raise Failed("Tick the box first. Minecraft needs you to agree to Mojang's agreement.")
                if not self.made():
                    self.work("Getting Minecraft from Mojang. This takes a few minutes the first time.", self.make)
            elif button == "start" and self.made():
                self.start()
            elif button == "update" and self.made() and self.newer:
                self.work("Copying your world, then getting the new version.", self.update)
            elif button == "folder" and hasattr(os, "startfile"):
                os.startfile(self.home)

    def work(self, text, job):
        self.busy, self.problem = text, ""

        def run():
            try:
                job()
            except Failed as error:
                self.problem = str(error)
            except OSError as error:
                logging.exception("The Minecraft world")
                self.problem = f"That didn't work: {error}. Check your internet connection and free space, then try again."
            except Exception:
                logging.exception("The Minecraft world")
                self.problem = "That didn't work. Try again. If it keeps happening, send a problem report from Setup."
            self.busy = ""
        threading.Thread(target=run, daemon=True).start()

    def server(self, about, home):
        """The server and its Java, put in place only when both are complete."""
        wanted = about["downloads"]["server"]
        data = fetch(wanted["url"], wanted["sha1"])
        component = re.sub(r"[^\w.-]", "", about["javaVersion"]["component"])
        get_java(component, self.place / component)
        home.mkdir(parents=True, exist_ok=True)
        (home / "server.new").write_bytes(data)
        os.replace(home / "server.new", home / "server.jar")
        (home / "about.json").write_text(json.dumps(dict(version=about["id"], java=component)), encoding="utf-8")

    def make(self):
        new = self.place / "world.new"
        shutil.rmtree(new, ignore_errors=True)
        self.place.mkdir(parents=True, exist_ok=True)
        self.server(newest(), new)
        (new / "server.properties").write_text("\n".join([
            "server-ip=127.0.0.1", f"server-port={PORT}", "enable-rcon=true", f"rcon.port={CONSOLE}", f"rcon.password={secrets.token_hex(24)}",
            "broadcast-rcon-to-ops=false", "white-list=false", "difficulty=easy", "gamemode=survival", "max-players=5", "motd=Stream HQ Lite", f"level-name={LEVEL}"]) + "\n", encoding="utf-8")
        (new / "eula.txt").write_text("# The user ticked the box for this in Stream HQ Lite.\neula=true\n", encoding="utf-8")
        os.replace(new, self.home)
        self.use()
        self.start()

    def use(self):
        set_line(self.options, "server_folder", "world")
        if "most_mobs" not in read_lines(self.options):
            set_line(self.options, "most_mobs", "25")

    def move(self):
        """A world from the first test versions, which had a folder and windows of its own."""
        old = self.folder()
        if self.home.exists() or not old or not (old / OLD_START).is_file():
            raise Failed("There is no world to move.")
        set_line(self.options, "server_folder", str(old))  # where its console is
        if self.answers():
            self.stop()
            for _ in range(60):
                self.looked = 0
                if not self.answers():
                    break
                time.sleep(0.5)
            else:
                raise Failed("The test world didn't close. Type stop in its window, then press the button again.")
            time.sleep(2)  # it still lets go of its files
            self.stopping = 0
        new = self.place / "world.new"
        shutil.rmtree(new, ignore_errors=True)
        shutil.copytree(old, new)  # the old one goes last, so a hitch never costs the world
        about = newest()
        self.server(about, new)
        set_line(new / "server.properties", "white-list", "false")
        (new / OLD_START).unlink()
        os.replace(new, self.home)
        self.use()
        try:
            shutil.rmtree(old)
        except OSError as error:
            logging.warning("The old Minecraft folder couldn't be removed: %s", error)
        for desktop in (Path.home() / "Desktop", Path.home() / "OneDrive" / "Desktop"):  # its shortcut, which leads nowhere now
            try:
                (desktop / "Minecraft test world.lnk").unlink(missing_ok=True)
            except OSError:
                pass
        self.start()

    def update(self):
        about = newest()
        level, copy = self.home / LEVEL, self.home / f"{LEVEL} before {about['id']}"
        if level.is_dir() and not copy.exists():
            shutil.copytree(level, copy.with_name("copy.new"), dirs_exist_ok=True)
            os.replace(copy.with_name("copy.new"), copy)
        self.server(about, self.home)
        self.newer = ""

    def start(self):
        self.problem = ""
        java = self.place / self.info()["java"] / "bin" / ("java.exe" if os.name == "nt" else "java")
        for port in (PORT, CONSOLE):
            with socket.socket() as probe:
                if os.name != "nt":
                    probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    probe.bind(("127.0.0.1", port))
                except OSError:
                    raise Failed("Another program is in the way of the world. Restart the computer and try again.") from None
        with (self.home / "window.txt").open("wb") as log:
            try:
                self.process = subprocess.Popen([str(java), "-Xmx2G", "-jar", "server.jar", "nogui"], cwd=self.home, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError as error:
                raise Failed(f"The world couldn't be started: {error}") from None
        self.ready, self.stopping = False, 0
        threading.Thread(target=self.look_for_newer, daemon=True).start()

    def look_for_newer(self):
        try:
            latest = newest()["id"]
            self.newer = latest if latest != self.info().get("version") else ""
        except Exception as error:
            logging.info("Minecraft's newest version isn't known: %s", error)

    def stop(self):
        try:
            self.ask("stop")
        except Uncertain:
            pass  # it closed the line while stopping
        except Hold as error:
            raise Failed(str(error)) from None
        self.stopping = time.monotonic()

    def close(self):
        """The app is closing, so the world does too. It saves by itself."""
        with self.lock:
            if self.process and self.process.poll() is None and "RCON running on" not in self.log_tail():
                self.process.terminate()  # still loading: nobody has played yet
            elif self.running() == "ready" and self.folder() == self.home:
                self.stop()
