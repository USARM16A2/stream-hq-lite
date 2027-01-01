"""The YouTube link, through Streamer.bot on the same computer. Standard library only.

YouTube only lets an app connect by itself after a Google review, and every user of the app would share one daily limit.
Streamer.bot is free, has both settled, and passes the events on through its WebSocket server.
"""
import base64
import hashlib
import json
import logging
import threading
import time

from tikfinity import WebSocket

EVENTS = ["Message", "SuperChat", "SuperSticker", "JewelsGifted", "NewSponsor", "MemberMileStone", "MembershipGift", "NewSubscriber",
          "StatisticsUpdated", "BroadcastStarted", "BroadcastEnded"]
LATER = ("JewelsGifted",)  # an older Streamer.bot may not know these


def answer_for(password, salt, challenge):
    code = lambda text: base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()
    return code(code(password + salt) + challenge)


class YouTube(threading.Thread):
    def __init__(self, engine, host="127.0.0.1", retry=3):
        super().__init__(daemon=True, name="youtube")
        self.engine, self.host, self.retry = engine, host, retry
        self.text, self.socket = "", None

    def wanted(self):
        s = self.engine.settings
        return s["platforms"]["youtube"] and not self.engine.stopping.is_set() and (s["youtube"]["port"], s["youtube"]["password"])

    def state(self):
        return dict(text=self.text)

    def stop(self):
        if self.socket:
            self.socket.stop()

    def run(self):
        while not self.engine.stopping.is_set():
            wanted = self.wanted()
            if wanted:
                try:
                    self.text = ""
                    self.listen(wanted)
                except OSError:
                    pass
                except Exception:
                    logging.exception("YouTube")
                finally:
                    if self.socket:
                        self.socket.close()
                    self.socket = None
                    self.engine.on_link("youtube", False)
            self.engine.stopping.wait(self.retry if wanted else 1)

    def listen(self, wanted):
        port, password = wanted
        self.socket = link = WebSocket(self.host, port, name="Streamer.bot")
        say = lambda request, **more: link.send(0x1, json.dumps(dict(request=request, id=request, **more)).encode())
        subscribe = lambda names: say("Subscribe", events={"YouTube": names})
        greeted, names = False, EVENTS
        for text in link.messages():
            if self.wanted() != wanted:
                return
            try:
                message = json.loads(text)
            except ValueError:
                continue
            if not isinstance(message, dict):
                continue
            event, kind = message.get("event"), message.get("id")
            if isinstance(event, dict):
                if event.get("source") == "YouTube" and isinstance(message.get("data"), dict):
                    try:
                        self.hear(event.get("type"), message["data"])
                    except (TypeError, ValueError, AttributeError):
                        logging.exception("Skipped a YouTube event")
            elif message.get("request") == "Hello" and not greeted:
                greeted, lock = True, message.get("authentication")
                if lock and not password:
                    self.text = "Streamer.bot asks for a password. Type it in Setup, under Where you stream."
                elif lock:
                    say("Authenticate", authentication=answer_for(password, lock["salt"], lock["challenge"]))
                else:
                    subscribe(names)
            elif kind == "Authenticate":
                if message.get("status") == "ok":
                    subscribe(names)
                else:
                    self.text = "Streamer.bot didn't accept the password. Check it in Setup, under Where you stream."
            elif kind == "Subscribe":
                if message.get("status") == "ok":
                    self.engine.on_link("youtube", True)
                    say("GetBroadcaster")
                elif names is EVENTS:
                    names = [n for n in EVENTS if n not in LATER]
                    subscribe(names)
                else:
                    self.text = "Streamer.bot didn't accept the request. Update Streamer.bot and try again."
            elif kind == "GetBroadcaster" and isinstance(message.get("connected"), list):
                if "youtube" not in [str(x).lower() for x in message["connected"]]:
                    self.text = "Streamer.bot is open, but not signed in to YouTube. Do that in Streamer.bot."
                    self.engine.on_link("youtube", False)

    def hear(self, kind, data):
        user = data.get("user") if isinstance(data.get("user"), dict) else {}
        name = str(user.get("name") or "")
        # A display name can be copied. A handle (with @) can't, so only that counts as who somebody is.
        handle = str(user.get("login") or (name if name.startswith("@") else ""))
        broadcast = data.get("broadcast") if isinstance(data.get("broadcast"), dict) else {}
        event = str(data.get("eventId") or "")
        send = lambda what, **more: self.engine.on_platform("youtube", what, **dict(key=f"{kind}:{event}" if event else "", user=user.get("id") or "", name=name, handle=handle) | more)
        if kind != "StatisticsUpdated" and not self.engine.links.get("youtube") and self.socket:
            self.text = ""
            self.engine.on_link("youtube", True)  # events prove that YouTube is signed in after all
        if kind == "Message":
            send("chat", text=data.get("message"), home=True)
        elif kind in ("SuperChat", "SuperSticker"):
            send("superchat", level=data.get("tier"), amount=data.get("amount"), text=data.get("message"))
        elif kind == "JewelsGifted":
            send("jewels", count=data.get("jewelsAmount"))
        elif kind in ("NewSponsor", "MemberMileStone"):
            send("member")
        elif kind == "MembershipGift":
            send("giftmember", count=data.get("count"))
        elif kind == "NewSubscriber":
            send("follow")
        elif kind == "BroadcastStarted":
            send("live")
        elif kind == "BroadcastEnded":
            send("offline")
        elif kind == "StatisticsUpdated":
            status, viewers = str(broadcast.get("status") or "").lower(), data.get("concurrentViewers") or 0
            if status == "live" or not status and (viewers > 0 or self.engine.lives.get("youtube")):
                send("viewers", count=viewers)
                send("likes", count=data.get("likeCount"), broadcast=str(broadcast.get("id") or ""))
