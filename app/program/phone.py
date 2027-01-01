"""Phone control: a second, smaller page for phones on the same Wi-Fi. Off until it is switched on in Setup.

It has its own port and a private key in its link, and can only press the buttons listed in ALLOWED.
Settings, files, updates and the game key are never reachable from here.
"""
import hmac
import ipaddress
import json
import logging
import os
import secrets
import socket
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import colors
import qr
import store

PORT = int(os.environ.get("STREAMHQ_LITE_PHONE_PORT", "18771"))
HOST = os.environ.get("STREAMHQ_LITE_PHONE_HOST", "0.0.0.0")  # every network this computer is on; tests use this computer only
WEB = Path(__file__).resolve().parent / "web"
ALLOWED = ("rewards", "hazards", "clear_queue", "limit", "send", "timer", "new_stream", "test_alert", "profile", "notice", "show")
POLICY = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self'; connect-src 'self'; form-action 'none'; frame-ancestors 'none'"


def addresses():
    """This computer's network addresses, home networks first and then things like Tailscale. Nothing is sent."""
    found = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))
            found.append(probe.getsockname()[0])
    except OSError:
        pass
    try:
        found += [row[4][0] for row in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    found = [a for a in dict.fromkeys(found) if not a.startswith(("127.", "169.254.", "0."))]
    return sorted(found, key=lambda a: 0 if a.startswith("192.168.") else 1 if ipaddress.ip_address(a).is_private else 2)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def handle_error(self, *_args):
        pass  # phones drop connections all the time


class Phone:
    def __init__(self, engine):
        self.engine, self.server, self.problem = engine, None, ""
        self.lock = threading.Lock()
        saved = engine.settings.setdefault("phone", {})
        saved.setdefault("on", False)
        if len(str(saved.get("key", ""))) < 20:
            saved["key"] = secrets.token_urlsafe(16)

    @property
    def key(self):
        return self.engine.settings["phone"]["key"]

    def state(self):
        links = [f"http://{a}:{PORT}/?key={self.key}" for a in addresses()] if self.server else []
        return dict(on=self.server is not None, problem=self.problem, links=[dict(link=l, code=qr.rows(l)) for l in links[:4]])

    def set(self, on, new_key=False):
        with self.lock:
            with self.engine.lock:
                self.engine.settings["phone"].update(on=on, key=secrets.token_urlsafe(16) if new_key else self.key)
                self.engine.save_settings()
            if on:
                self.start()
            else:
                self.stop()

    def start(self):
        if self.server:
            return
        try:
            self.server = Server((HOST, PORT), type("PhoneHandler", (Handler,), dict(phone=self)))
        except OSError as error:
            logging.warning("Phone control: %s", error)
            self.problem = f"Phone control couldn't start, because another program is using port {PORT}."
            return
        self.problem = ""
        threading.Thread(target=self.server.serve_forever, args=(0.2,), daemon=True).start()

    def stop(self):
        server, self.server, self.problem = self.server, None, ""
        if server:
            server.shutdown()
            server.server_close()

    def page_state(self):
        e = self.engine
        with e.lock:
            s = e.state()
            settings = s["settings"]
            return dict(name=settings["stream_name"], colors=colors.page(settings), max_alive=settings["game"]["max_alive"], alive=s["alive"], profile=settings["profile"], kind=s["kind"], game_rewards=s["game_rewards"],
                        profiles=[dict(id=p["id"], name=p["name"]) for p in settings["profiles"]], notice=settings["notice"],
                        show=settings["overlay"][settings["profile"]], actions={k: v for k, v in s["actions"].items() if not k.startswith("@")}, events=s["events"][-60:], queue=s["queue"][:10],
                        waiting=len(s["queue"]), **{k: s[k] for k in ("stats", "connected", "links", "available", "live", "elapsed", "timer", "rewards_on",
                                                                       "hazards_paused", "game", "top")})

    def press(self, name, body):
        e = self.engine
        if name == "profile":
            e.update_settings({"profile": str(body.get("id"))})
        elif name == "notice":
            e.update_settings({"notice": {"on": bool(body.get("on")), "text": str(body.get("text", ""))}})
        elif name == "limit":
            e.update_settings({"game": {"max_alive": body.get("most")}})
        elif name == "show":
            shown = e.settings["overlay"][e.settings["profile"]]
            if body.get("what") not in shown:
                raise ValueError("Unknown button.")
            e.update_settings({"overlay": {e.settings["profile"]: {body["what"]: bool(body.get("on"))}}})
        else:
            e.act(name, body)


class Handler(BaseHTTPRequestHandler):
    phone = None
    timeout = 15

    def reply(self, code, body, kind="application/json"):
        body = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind if kind.startswith("image") else kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for name, value in (("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                            ("Content-Security-Policy", POLICY)):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def known(self, key):
        return hmac.compare_digest(str(key).encode(), self.phone.key.encode())

    def do_GET(self):
        parts = urllib.parse.urlsplit(self.path)
        given = self.headers.get("X-Stream-HQ-Key") or urllib.parse.parse_qs(parts.query).get("key", [""])[0]
        if not self.known(given):
            text = "This link doesn't work any more. Scan the code in Stream HQ Lite again: Setup, then Phone control."
            self.reply(403, text.encode(), "text/plain")
        elif parts.path == "/":
            self.reply(200, (WEB / "phone.html").read_bytes(), "text/html")
        elif parts.path == "/icon.png":
            self.reply(200, store.icon(self.phone.engine.folder), "image/png")
        elif parts.path == "/state":
            self.reply(200, self.phone.page_state())
        else:
            self.reply(404, {"error": "Not found"})

    def do_POST(self):
        # The key has to be in a header here, which other websites can't send.
        name = self.path.removeprefix("/press/")
        if not self.known(self.headers.get("X-Stream-HQ-Key", "")) or name not in ALLOWED:
            return self.reply(403, {"error": "Not allowed"})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 <= size <= 4096:
                raise ValueError("Too large")
            body = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("Unexpected request")
            self.phone.press(name, body)
            self.reply(200, {"ok": True})
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            self.reply(400, {"error": str(error) or "That didn't work."})
        except OSError as error:
            self.reply(500, {"error": f"Could not save: {error}"})

    def log_message(self, *_args):
        pass
