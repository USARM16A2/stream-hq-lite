"""Started by launch.py. Serves the control page and the overlay on this computer only."""
import json
import logging
import os
import platform
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import certs  # noqa: E402
certs.install()  # before anything connects

import addoncare  # noqa: E402
import addons  # noqa: E402
import colors
import gifts  # noqa: E402
import links  # noqa: E402
import packages  # noqa: E402
import panels  # noqa: E402
import shortcuts  # noqa: E402
import platforms  # noqa: E402
import reports  # noqa: E402
import store  # noqa: E402
from engine import Engine  # noqa: E402
from phone import Phone  # noqa: E402
from tikfinity import Listener  # noqa: E402
from twitch import Twitch  # noqa: E402
from updates import LIMIT, Updates, number  # noqa: E402
from youtube import YouTube  # noqa: E402

PORT = int(os.environ.get("STREAMHQ_LITE_PORT", "18770"))
ADDRESS = f"http://127.0.0.1:{PORT}/"
WEB = Path(__file__).resolve().parent / "web"
PAGES = {"/": ("index.html", "text/html"),
         "/style.css": ("style.css", "text/css"), "/app.js": ("app.js", "text/javascript"),
         "/prompts.js": ("prompts.js", "text/javascript"), "/addon-guide.txt": ("addon-guide.txt", "text/plain")}

# An overlay page may only read the numbers: no outside sites, and no pressing the app's buttons.
OVERLAY_POLICY = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; "
                  "font-src data:; media-src data:; "
                  f"connect-src http://127.0.0.1:{PORT}/overlay/state http://localhost:{PORT}/overlay/state")
RELOAD = """<script>(() => { const had = %s; setInterval(async () => { try {
const now = (await (await fetch("/overlay/state")).json()).revision; if (now && now !== had) location.reload(); } catch (e) {} }, 3000); })();</script>"""


PICTURE = re.compile(r"(?<![\w-])((?:logo|icon)\.png)(?![\w?])")


def steady(page, folder):
    """Pictures keep one address until they change, so a page that asks for them again and again never shows a gap. Digits all get the same width."""
    page = PICTURE.sub(lambda found: f"{found[1]}?v={store.picture_stamp(folder)}", page)
    extra = "<style>html{font-variant-numeric:tabular-nums}</style><script>" + (WEB / "steady.js").read_text(encoding="utf-8") + "</script>"
    head = re.search(r"<meta charset[^>]*>|<head[^>]*>|<html[^>]*>|<!doctype html>", page, re.I)
    return page[:head.end()] + extra + page[head.end():] if head else extra + page


def strip():
    return "<script>" + (WEB / "gift-strip.js").read_text(encoding="utf-8") + "</script>"


class Server(ThreadingHTTPServer):
    daemon_threads = True
    restart = False
    allow_reuse_address = os.name != "nt"  # on Windows, reuse would let two copies run at once


class Handler(BaseHTTPRequestHandler):
    engine = None

    def reply(self, code, body, kind="application/json", policy="", keep=False):
        body = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind if kind.startswith(("image", "application/zip")) else kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=86400" if keep else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if policy:
            self.send_header("Content-Security-Policy", policy)
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        """Only pages served by this app may use it, even if a website tries to reach it."""
        return self.headers.get("Host", "") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if not self.local():
            self.reply(403, {"error": "Not allowed"})
        elif path in PAGES:
            name, kind = PAGES[path]
            self.reply(200, (WEB / name).read_bytes(), kind)
        elif path == "/logo.png":
            self.reply(200, store.logo(self.engine.folder), "image/png", keep="?v=" in self.path)
        elif path == "/icon.png":
            self.reply(200, store.icon(self.engine.folder), "image/png", keep="?v=" in self.path)
        elif path == "/api/report" and self.headers.get("X-Stream-HQ") == "1":
            self.reply(200, problem_report(self.engine).encode(), "text/plain")
        elif path == "/app.ico":
            picture = shortcuts.icon(self.engine.folder)
            self.reply(200, picture.read_bytes(), "image/x-icon") if picture.exists() else self.reply(200, store.icon(self.engine.folder), "image/png")
        elif path == "/gift-icon":
            found = self.engine.gifts.picture(urllib.parse.parse_qs(self.path.partition("?")[2]).get("id", [""])[0])
            self.reply(200, *found) if found else self.reply(404, {"error": "Not found"})
        elif path == "/gifts":
            self.reply(200, ("<!doctype html><html><meta charset='utf-8'><title>Gift effects</title><body style='margin:0;background:transparent'>"
                             + strip()).encode(), "text/html", OVERLAY_POLICY)
        elif path == "/api/gifts" and self.headers.get("X-Stream-HQ") == "1":
            self.reply(200, self.engine.gifts.catalog())
        elif path == "/overlay":
            if "draft=1" not in self.path:
                self.engine.step("overlay")
            page = steady(self.engine.look.page(draft="draft=1" in self.path), self.engine.folder)
            self.reply(200, (page + strip() + RELOAD % json.dumps(self.engine.look.revision)).encode(), "text/html", OVERLAY_POLICY)
        elif path == "/overlay/code":
            self.reply(200, self.engine.look.page().encode(), "text/plain")
        elif path == "/api/package" and self.headers.get("X-Stream-HQ") == "1":
            _, data = packages.make(self.engine)
            self.reply(200, data, "application/zip")
        elif path == "/extra.js":
            page = self.engine.extras.page(urllib.parse.parse_qs(self.path.partition("?")[2]).get("id", [""])[0])
            self.reply(200, page, "text/javascript") if page else self.reply(404, {"error": "Not found"})
        elif path == "/ping":
            self.reply(200, {"app": "Stream HQ Lite", "version": self.engine.updates.version})
        elif path == "/overlay/state":
            self.reply(200, self.engine.overlay_state())
        elif path == "/api/state" and self.headers.get("X-Stream-HQ") == "1":
            self.reply(200, self.engine.state() | {"updates": self.engine.updates.state(), "phone": self.engine.phone.state(), "panel": self.engine.panels.state(), "addon_care": self.engine.care.state(), "sources": {name: source.state() for name, source in self.engine.sources.items()}, "address": ADDRESS,
                             "starters": [dict(name=x["name"], about=x["about"]) for x in self.engine.starters()], "templates": colors.TEMPLATES, "shortcuts": shortcuts.available(), "installed": bool(shortcuts.starter()), "app_icon": shortcuts.stamp(self.engine.folder), "own_icon": (self.engine.folder / "icon.png").exists(), "has_logo": store.has_logo(self.engine.folder)})
        else:
            self.reply(404, {"error": "Not found"})

    def do_POST(self):
        if not self.local() or self.headers.get("X-Stream-HQ") != "1":
            return self.reply(403, {"error": "Not allowed"})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if self.path.split("?")[0] == "/api/update/file":
                if not 0 < size <= LIMIT:
                    raise ValueError("That file is too big to be an update.")
                data = self.rfile.read(size)
                return self.update(lambda: self.engine.updates.install(data))
            if self.path in ("/api/icon", "/api/logo"):
                if not 0 <= size <= 4_000_000:
                    raise ValueError("That picture is too big.")
                store.set_icon(self.engine.folder, self.rfile.read(size), self.path[5:])
                return self.reply(200, {"ok": True})
            if self.path == "/api/shortcut/icon":
                if not 0 <= size <= 2_000_000:
                    raise ValueError("That picture is too big.")
                shortcuts.set_icon(self.engine.folder, self.rfile.read(size))
                return self.reply(200, {"ok": True})
            if self.path.split("?")[0] == "/api/gifts/add":
                if not 0 < size <= gifts.LIMIT:
                    raise ValueError("That pack is too big.")
                name = urllib.parse.parse_qs(self.path.partition("?")[2]).get("name", ["Gift"])[0]
                return self.reply(200, {"added": self.engine.gifts.add(name, self.rfile.read(size))})
            if self.path.split("?")[0] == "/api/addon/file":
                if not 0 < size <= addons.LIMIT:
                    raise ValueError("That file is too big to be an add-on.")
                data = self.rfile.read(size)
                self.add_on(data)
                return self.engine.care.look_again()
            if not 0 <= size <= 500_000:
                raise ValueError("Too large")
            body = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("Unexpected request")
            if self.path == "/api/settings":
                self.engine.update_settings(body)
            elif self.path == "/api/extra":
                return self.reply(200, self.engine.extras.act(str(body.get("id")), body) or {"ok": True})
            elif self.path == "/api/twitch/connect":
                self.engine.sources["twitch"].connect()
            elif self.path == "/api/twitch/disconnect":
                self.engine.sources["twitch"].disconnect()
            elif self.path == "/api/gifts/get":
                threading.Thread(target=self.engine.gifts.get_all, daemon=True).start()
            elif self.path == "/api/link":
                links.show(body.get("url", ""))
            elif self.path == "/api/report/send":
                reports.send(self.engine.updates.reports, self.engine.updates.version, body.get("what", ""), body.get("who", ""), body.get("details", ""))
            elif self.path == "/api/panel":
                if "option" in body:
                    self.engine.panels.set(body["option"], body.get("value"))
                else:
                    self.engine.panels.press(body.get("button"), body.get("checked"))
            elif self.path == "/api/shortcut":
                shortcuts.make(self.engine.folder, body.get("places") or [])
            elif self.path == "/api/phone":
                self.engine.phone.set(bool(body.get("on")), bool(body.get("new_key")))
            elif self.path == "/api/addon/check":
                text = packages.check_folder(self.engine)
                self.engine.care.look_again()
                return self.reply(200, {"text": text})
            elif self.path == "/api/addon/update":
                return self.reply(200, {"text": self.engine.care.update(body.get("id"))})
            elif self.path == "/api/addon/restore":
                return self.reply(200, {"text": self.engine.care.restore(body.get("id"))})
            elif self.path == "/api/addon/remove":
                return self.reply(200, {"text": self.engine.care.remove(body.get("id"))})
            elif self.path == "/api/addon/game":
                return self.reply(200, {"text": self.engine.care.game_part(body.get("id"), body.get("folder"))})
            elif self.path == "/api/addon/folder":
                place = self.engine.folder / "addons"
                place.mkdir(parents=True, exist_ok=True)
                if hasattr(os, "startfile"):
                    os.startfile(place)
            elif self.path == "/api/update/check":
                self.engine.updates.check(by_hand=True)
                self.engine.care.check(by_hand=True)
            elif self.path.split("?")[0] == "/api/update/install":
                return self.update(self.engine.updates.install_offer)
            elif self.path.split("?")[0] == "/api/update/back":
                return self.update(self.engine.updates.go_back)
            elif self.path == "/api/quit":
                self.reply(200, {"ok": True})
                threading.Thread(target=self.server.shutdown).start()
                return
            else:
                self.engine.act(self.path.removeprefix("/api/"), body)
            self.reply(200, {"ok": True})
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            self.reply(400, {"error": str(error) or "That could not be saved."})
        except OSError as error:
            logging.exception("Saving")
            self.reply(500, {"error": f"Could not save: {error}"})

    def add_on(self, data):
        """A package, or an add-on by itself."""
        engine = self.engine
        if engine.rewards_on:
            raise ValueError("Turn rewards off first.")
        info, design, addon = packages.read(data)
        if info is not None and addon and "ok=1" not in self.path:
            return self.reply(200, {"ask": f"{str(info.get('name'))[:40]} includes an add-on, which is a small program that runs on this computer. "
                                           "If you already have that add-on, this version replaces it. Only continue if you trust the person it came from."})
        if info is None:
            identity = addons.install(engine.folder, addon)
            return self.reply(200, {"ok": True, "name": packages.bring_in(engine, identity), "everywhere": identity in engine.extras.all})
        self.reply(200, {"ok": True, "name": packages.add(engine, info, design, addon)})

    def update(self, change):
        """The app can be wrong about a live, so it asks and never refuses."""
        why = []
        if self.engine.live:
            why.append(f"The app sees a {'TikTok ' if platforms.chosen(self.engine.settings) == ['tiktok'] else ''}live. If you're not live, go ahead. If you are, your overlay stops for a few seconds "
                       "while the app restarts, and anything viewers send in that moment is missed.")
        if self.engine.rewards_on:
            why.append("Game rewards are on. They're off after the restart, so turn them on again. Waiting rewards are kept.")
        if why and "now=1" not in self.path:
            return self.reply(200, {"ask": " ".join(why)})
        change()
        self.reply(200, {"ok": True})
        self.server.restart = True
        threading.Thread(target=self.server.shutdown).start()

    def log_message(self, *_args):
        pass


def open_window():
    if os.environ.get("STREAMHQ_LITE_NO_WINDOW"):
        return
    places = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    for program in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
        for place in filter(None, places):
            path = Path(place) / program
            if path.exists():
                subprocess.Popen([str(path), f"--app={ADDRESS}", "--window-size=1240,860"])
                return
    webbrowser.open(ADDRESS)


def running(path="ping", data=None):
    """The version that is running now, or nothing."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(urllib.request.Request(ADDRESS + path, data, {"X-Stream-HQ": "1"}), timeout=2) as reply:
            answer = json.load(reply)
            return str(answer.get("version", "0")) if answer.get("app") == "Stream HQ Lite" else ""
    except (OSError, ValueError):
        return ""


def take_over(old, new):
    """Closing the window leaves the app running. When a newer copy is started, the older one makes room for it."""
    try:
        if number(old) >= number(new):
            return False
    except ValueError:
        return False
    logging.info("Version %s is running. Closing it to start %s.", old, new)
    running("api/quit", b"{}")
    for _ in range(40):
        if not running():
            time.sleep(2)  # it still saves the last counts
            return True
        time.sleep(0.25)
    return False


def problem_report(engine):
    """Everything useful for fixing a problem, without keys, passwords, server details or viewer names."""
    state, care = engine.state(), engine.care.state()
    game = {k: v for k, v in state["settings"]["game"].items() if k not in ("token", "server_password", "server_host", "player")}
    lines = [f"Stream HQ Lite {engine.updates.version} problem report", f"Windows: {platform.platform()}, Python {platform.python_version()}",
             f"Profile: {state['settings']['profile']}, TikFinity connected: {state['connected']}, live: {state['live']}",
             "Platforms: " + ", ".join(f"{x['platform']} ({x['text']})" for x in state["links"]) + (f", Twitch refused: {', '.join(engine.sources['twitch'].missing)}" if engine.sources["twitch"].missing else ""),
             f"Rewards on: {state['rewards_on']}, game: {state['game']['text']}, waiting: {len(state['queue'])}",
             f"Game settings: {json.dumps(game)}", f"Own overlay design: {state['look']['own']}, failed update: {engine.updates.saved().get('failed') or 'none'}",
             f"Profiles: {', '.join(p['kind'] for p in state['settings']['profiles'])}, phone control on: {engine.phone.server is not None}",
             "Add-ons: " + (", ".join(" ".join(filter(None, (a["id"], a["version"], f"({a['problem']})" if a["problem"] else "", f"(in the game: {a['mod']})" if a["mod"] else ""))) for a in care["rows"]) or "none")
             + "".join(f", {a['id']} ({'removed' if a['removed'] else 'files missing'})" for a in care["missing"]),
             f"Creature names found: {len(state['creatures'])}", "Rewards: " + "; ".join(
                 f"{r['trigger']} {r['value']} -> {r['action']} x{r['amount']}" for r in state["rules"] if r["enabled"]),
             "Commands: " + "; ".join(f"{c['command']} -> {c['action']} x{c['amount']}" for c in state["commands"] if c["enabled"]),
             "", "Recent problems:"]
    lines += [time.strftime("%H:%M:%S ", time.localtime(e["at"])) + e.get("safe", e["text"])
              for e in state["events"] if e["kind"] in ("system", "problem")][-40:]
    try:
        log = (engine.folder / "log.txt").read_text(encoding="utf-8", errors="replace").splitlines()[-80:]
    except OSError:
        log = []
    text = "\n".join([*lines, "", "Log:", *log])
    for private in (state["settings"]["game"]["token"], state["settings"]["game"]["server_password"], state["settings"]["youtube"]["password"], engine.phone.key,
                    *map(str, filter(None, (engine.sources["twitch"].saved.get(k) for k in ("access", "refresh", "login"))))):
        if private:
            text = text.replace(private, "(hidden)")
    text = text.replace(str(Path.home()), "~")
    return text if len(text) < 60_000 else text[:20_000] + "\n(left out, too long)\n" + text[-35_000:]  # the relay takes 200 KB


def main():
    folder = store.data_folder()
    folder.mkdir(parents=True, exist_ok=True)
    old = running()
    if old:
        updates = Updates(folder)
        if not take_over(old, updates.version):
            updates.healthy()
            return open_window()
    for attempt in range(20):  # after an update, the old copy may need a moment to let go of the port
        try:
            server = Server(("127.0.0.1", PORT), Handler)
            break
        except OSError as error:
            if attempt == 19:
                raise RuntimeError(f"Another program is using port {PORT}. Restart the computer and try again.") from error
            time.sleep(0.25)
    engine = Handler.engine = Engine(folder)
    engine.updates = Updates(folder)
    engine.phone = Phone(engine)
    engine.panels = panels.Panels(engine)
    engine.on_chat = engine.panels.heard
    threading.Thread(target=engine.panels.pass_on, daemon=True).start()
    engine.care = addoncare.AddonCare(engine)
    engine.save_settings()  # keeps the game link key the same from the first start on
    engine.sources = {"twitch": Twitch(engine), "youtube": YouTube(engine)}
    for source in engine.sources.values():
        source.start()
    listener = Listener(engine.on_event, engine.on_status, enabled=lambda: engine.uses("tiktok"))
    listener.start()
    link = threading.Thread(target=engine.run_game, daemon=True)
    link.start()
    threading.Thread(target=engine.housekeeping, daemon=True).start()
    threading.Thread(target=engine.updates.watch, args=(engine.stopping,), daemon=True).start()
    threading.Thread(target=engine.care.watch, args=(engine.stopping,), daemon=True).start()
    settled = threading.Timer(3, engine.updates.healthy)
    settled.daemon = True
    settled.start()
    threading.Thread(target=engine.gifts.work, daemon=True).start()
    threading.Thread(target=engine.gifts.keep_full, args=(engine.wants_gift_pictures,), daemon=True).start()
    if engine.settings["phone"]["on"]:
        engine.phone.start()
    open_window()
    if not os.environ.get("STREAMHQ_LITE_NO_WINDOW"):
        threading.Thread(target=shortcuts.beside_the_app, args=(folder,), daemon=True).start()
    try:
        server.serve_forever(0.2)
    except KeyboardInterrupt:
        pass
    settled.cancel()
    engine.phone.stop()
    if not server.restart:  # an update only takes seconds, so a game world stays open through it
        engine.panels.close()
    server.server_close()
    listener.stopping.set()
    engine.stopping.set()
    link.join(10)
    engine.save_session()
    if server.restart:
        subprocess.Popen([sys.executable, "-I", "-B", str(store.BASE / "launch.py")],
                         env={**os.environ, "STREAMHQ_LITE_NO_WINDOW": "1"})
    else:
        engine.updates.healthy()


if __name__ == "__main__":
    main()
