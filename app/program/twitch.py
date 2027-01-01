"""The Twitch link. The user approves the app on twitch.tv, so no extra program is needed. Standard library only.

It asks for permission to read, never to change or write anything. Events come over Twitch's EventSub WebSocket.
"""
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import store
from tikfinity import WebSocket

# Public, like a name. Twitch's sign-in for programs on people's own computers has no secret, so there is none to keep here.
CLIENT_ID = os.environ.get("STREAMHQ_LITE_TWITCH_ID", "jp2dli7pefr7b3j3fdnblksu3tzzg3")
SIGN_IN, API, EVENTS = "https://id.twitch.tv/oauth2", "https://api.twitch.tv/helix", "wss://eventsub.wss.twitch.tv/ws"
# What to listen to: version, what the channel is called in the request, and the permission it needs.
LISTEN = {
    "channel.chat.message": ("1", ("broadcaster_user_id", "user_id"), "user:read:chat"),
    "channel.follow": ("2", ("broadcaster_user_id", "moderator_user_id"), "moderator:read:followers"),
    "channel.subscribe": ("1", ("broadcaster_user_id",), "channel:read:subscriptions"),
    "channel.subscription.message": ("1", ("broadcaster_user_id",), "channel:read:subscriptions"),
    "channel.subscription.gift": ("1", ("broadcaster_user_id",), "channel:read:subscriptions"),
    "channel.cheer": ("1", ("broadcaster_user_id",), "bits:read"),
    "channel.bits.use": ("1", ("broadcaster_user_id",), "bits:read"),
    "channel.channel_points_custom_reward_redemption.add": ("1", ("broadcaster_user_id",), "channel:read:redemptions"),
    "channel.raid": ("1", ("to_broadcaster_user_id",), ""),
    "stream.online": ("1", ("broadcaster_user_id",), ""),
    "stream.offline": ("1", ("broadcaster_user_id",), ""),
}
SCOPES = " ".join(sorted({scope for _, _, scope in LISTEN.values() if scope}))
CHECK = 60  # seconds between looks at the viewer count
JUST_STARTED = 180  # Twitch's stream list runs a little behind its own "stream started" event


class Expired(Exception):
    """Twitch no longer accepts the pass. A new one is fetched."""


class SignedOut(Exception):
    """The user has to approve the app again."""


def ask(url, form=None, body=None, headers=None):
    """(status, answer). Raises OSError when Twitch can't be reached or has trouble of its own."""
    data = urllib.parse.urlencode(form).encode() if form is not None else json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data, {"User-Agent": "StreamHQLite", **({"Content-Type": "application/json"} if body is not None else {}), **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=15) as reply:
            code, raw = reply.status, reply.read(2_000_000)
    except urllib.error.HTTPError as error:
        code, raw = error.code, error.read(100_000)
        if code == 429 or code >= 500:
            raise OSError(f"Twitch answered {code}") from None
    try:
        answer = json.loads(raw or b"{}")
    except ValueError:
        answer = {}
    return code, answer if isinstance(answer, dict) else {}


class Twitch(threading.Thread):
    def __init__(self, engine, client=None):
        super().__init__(daemon=True, name="twitch")
        self.engine, self.client = engine, CLIENT_ID if client is None else client
        self.file = engine.folder / "twitch.json"  # apart from the settings, so it never gets into a package, a backup or a page
        self.saved = store.read_json(self.file) or {}
        self.lock = threading.Lock()
        self.code = None  # while the user is approving: what to type, where, and until when
        self.text, self.missing, self.socket = "", [], None
        self.online_at, self.offline_at, self.empty = 0, 0, 0

    # ---------- buttons ----------
    def state(self):
        code = self.code
        return dict(ready=bool(self.client), login=self.saved.get("login", ""), signed_in=bool(self.saved), text=self.text, missing=self.missing,
                    code=dict(code=code["code"], link=code["link"]) if code else None)

    def connect(self):
        if not self.client:
            raise ValueError("This copy of the app can't connect to Twitch yet.")
        try:
            status, answer = ask(SIGN_IN + "/device", dict(client_id=self.client, scopes=SCOPES))
        except OSError:
            raise ValueError("Twitch can't be reached. Check the internet connection and try again.") from None
        link = str(answer.get("verification_uri", ""))
        if status != 200 or not re.match(r"https://(www\.)?twitch\.tv/", link):
            logging.warning("Twitch sign-in: %s %s", status, answer.get("message"))
            raise ValueError("Twitch didn't accept the request. Try again in a few minutes.")
        now = time.monotonic()
        self.text = ""
        self.code = dict(code=str(answer.get("user_code", "")), device=answer["device_code"], link=link, wait=max(1, int(answer.get("interval", 5))),
                         until=now + int(answer.get("expires_in", 1800)))

    def disconnect(self):
        with self.lock:
            token, self.saved, self.code, self.text = self.saved.get("access"), {}, None, ""
            for file in (self.file, self.file.with_suffix(".bak")):
                file.unlink(missing_ok=True)
        self.stop()
        if token:
            try:
                ask(SIGN_IN + "/revoke", dict(client_id=self.client, token=token))
            except OSError:
                pass  # it runs out by itself within hours

    def stop(self):
        if self.socket:
            self.socket.stop()

    # ---------- the pass ----------
    def keep(self, answer, was=None):
        """Save a new pass at once: Twitch takes each refresh code only one time."""
        with self.lock:
            if was is not None and self.saved.get("refresh") != was:
                raise Expired  # the user disconnected, or connected again, in the meantime
            self.saved = {**(self.saved if was else {}), "access": answer["access_token"], "refresh": answer["refresh_token"]}
            store.write_json(self.file, self.saved)

    def wait_for_user(self):
        code = self.code
        if time.monotonic() > code["until"]:
            self.code, self.text = None, "The code ran out. Press Connect Twitch again."
            return
        self.engine.stopping.wait(code["wait"])
        if self.code is not code:
            return
        status, answer = ask(SIGN_IN + "/token", dict(client_id=self.client, scopes=SCOPES, device_code=code["device"],
                                                      grant_type="urn:ietf:params:oauth:grant-type:device_code"))
        if self.code is not code:
            return
        if status == 200 and answer.get("access_token"):
            self.code = None
            self.keep(answer)
        elif "pending" not in str(answer.get("message", "")):
            self.code, self.text = None, "Twitch didn't approve it. Press Connect Twitch to try again."

    def refresh(self):
        was = self.saved.get("refresh")
        if not was:
            raise SignedOut
        status, answer = ask(SIGN_IN + "/token", dict(client_id=self.client, grant_type="refresh_token", refresh_token=was))
        if status != 200 or not answer.get("access_token"):
            raise SignedOut
        self.keep(answer, was)

    def who(self):
        """Whose channel this is. Twitch also wants this asked every hour."""
        status, answer = ask(SIGN_IN + "/validate", headers={"Authorization": f"OAuth {self.saved.get('access')}"})
        if status != 200:
            raise Expired
        with self.lock:
            if self.saved and self.saved.get("login") != answer.get("login"):
                self.saved = {**self.saved, "user": str(answer["user_id"]), "login": str(answer["login"])}
                store.write_json(self.file, self.saved)
        return str(answer["user_id"])

    def api(self, path, body=None):
        status, answer = ask(API + path, body=body, headers={"Authorization": f"Bearer {self.saved.get('access')}", "Client-Id": self.client})
        if status == 401:
            raise Expired
        return status, answer

    # ---------- listening ----------
    def enabled(self):
        return self.engine.settings["platforms"]["twitch"] and not self.engine.stopping.is_set()

    def run(self):
        retry = 2
        while not self.engine.stopping.is_set():
            began = time.monotonic()
            try:
                if self.enabled() and self.code:
                    self.wait_for_user()
                    continue
                if self.enabled() and self.saved and self.client:
                    self.listen()
                self.engine.stopping.wait(0.5)
                continue
            except Expired:
                try:
                    if self.saved:
                        self.refresh()
                    continue
                except SignedOut:
                    self.sign_out()
                    continue
                except (OSError, Expired):
                    pass
            except SignedOut:
                self.sign_out()
                continue
            except OSError as error:
                logging.info("Twitch: %s", error)
            except Exception:
                logging.exception("Twitch")
            finally:
                self.socket = None
                self.engine.on_link("twitch", False)
            if self.saved or self.code:
                self.text = "Twitch can't be reached right now. Trying again."
            retry = 2 if time.monotonic() - began > 60 else min(60, retry * 2)
            self.engine.stopping.wait(retry)

    def sign_out(self):
        with self.lock:
            self.saved = {}
            self.file.unlink(missing_ok=True)
            self.file.with_suffix(".bak").unlink(missing_ok=True)
        self.text = "Twitch needs your approval again. Press Connect Twitch."
        self.engine.log("system", self.text)

    def open(self, address):
        parts = urllib.parse.urlsplit(address)
        home = urllib.parse.urlsplit(EVENTS)
        if parts.scheme != home.scheme or parts.hostname != home.hostname and not str(parts.hostname).endswith(".twitch.tv"):
            raise OSError("Unexpected address from Twitch")
        tls = parts.scheme == "wss"
        link = WebSocket(parts.hostname, parts.port or (443 if tls else 80), 15, parts.path + ("?" + parts.query if parts.query else ""),
                         tls, quiet=45, ping=False, name="Twitch")  # Twitch hangs up on anything but an answer to its own ping
        feed = link.messages()
        try:
            for text in feed:
                message = json.loads(text)
                if message["metadata"]["message_type"] == "session_welcome":
                    return link, feed, message["payload"]["session"]["id"]
            raise OSError("Twitch closed the connection")
        except BaseException:
            link.close()
            raise

    def listen(self):
        access, user = self.saved.get("access"), self.who()
        link, feed, session = self.open(EVENTS + "?keepalive_timeout_seconds=30")
        self.socket = link
        try:
            self.subscribe(user, session)
            self.text = ""
            self.engine.on_link("twitch", True)
            checked = asked = time.monotonic()
            self.renew(lambda: self.look(user))
            access = self.saved.get("access")
            while True:
                text = next(feed, None)
                if text is None:
                    raise OSError("Twitch closed the connection")
                if not self.enabled() or self.saved.get("access") != access:
                    return
                message = json.loads(text)
                kind, payload = message["metadata"]["message_type"], message.get("payload") or {}
                if kind == "notification":
                    self.hear(payload["subscription"]["type"], payload["event"], message["metadata"].get("message_id", ""), user)
                elif kind == "revocation" and payload["subscription"].get("status") in ("authorization_revoked", "user_removed"):
                    raise SignedOut
                elif kind == "session_reconnect":
                    old, rest = link, feed
                    link, feed, _ = self.open(payload["session"]["reconnect_url"])
                    self.socket = link
                    self.last_words(old, rest, user)
                now = time.monotonic()
                if now - checked >= CHECK:
                    checked = now
                    self.renew(lambda: self.look(user))
                    access = self.saved.get("access")
                if now - asked >= 3600:
                    asked = now
                    self.renew(self.who)
                    access = self.saved.get("access")
        finally:
            link.close()

    def renew(self, job):
        """Look something up without letting go of the events: the connection outlives the pass, which is renewed every few hours."""
        try:
            try:
                job()
            except Expired:
                self.refresh()
                job()
        except OSError as error:
            logging.info("Twitch: %s", error)

    def last_words(self, link, feed, user):
        """Events that came in on the old connection while the new one was being made."""
        try:
            link.sock.settimeout(1)
            for text in feed:
                message = json.loads(text)
                if message["metadata"]["message_type"] == "notification":
                    self.hear(message["payload"]["subscription"]["type"], message["payload"]["event"], message["metadata"].get("message_id", ""), user)
        except OSError:
            pass
        finally:
            link.close()

    def subscribe(self, user, session):
        missing = []
        for kind, (version, names, _) in LISTEN.items():
            status, answer = self.api("/eventsub/subscriptions", dict(type=kind, version=version, condition={name: user for name in names},
                                                                      transport=dict(method="websocket", session_id=session)))
            if status not in (202, 409):  # one thing a channel doesn't have must not stop the rest
                logging.warning("Twitch %s: %s %s", kind, status, answer.get("message"))
                missing.append(kind)
        if len(missing) == len(LISTEN):
            raise OSError("Twitch accepted none of the requests")
        self.missing = missing

    def look(self, user):
        status, answer = self.api("/streams?" + urllib.parse.urlencode(dict(user_id=user)))
        if status != 200 or not isinstance(answer.get("data"), list):
            return
        stream = answer["data"][0] if answer["data"] else None
        if stream:
            self.empty = 0
            if self.offline_at and time.monotonic() - self.offline_at < JUST_STARTED:
                return  # still in the list, although Twitch said it ended
            self.engine.on_platform("twitch", "viewers", count=stream.get("viewer_count"))
        elif not self.online_at or time.monotonic() - self.online_at > JUST_STARTED:
            self.empty += 1  # a single miss can be Twitch's, so a live only ends on the second
            if self.empty > 1 or not self.engine.lives.get("twitch"):
                self.engine.on_platform("twitch", "offline")

    def hear(self, kind, event, key, user):
        who = dict(key=key, user=event.get("user_id") or "", name=event.get("user_name") or "Anonymous", handle=event.get("user_login") or "")
        send = lambda what, **data: self.engine.on_platform("twitch", what, **who | data)
        if kind == "channel.chat.message":
            # In a shared chat, other channels' messages arrive here too. They are shown, but can't use this channel's commands.
            home = event.get("source_broadcaster_user_id") in (None, "", user)
            send("chat", user=event.get("chatter_user_id") or "", name=event.get("chatter_user_name") or "", handle=event.get("chatter_user_login") or "",
                 text=(event.get("message") or {}).get("text"), home=home)
        elif kind == "channel.follow":
            send("follow")
        elif kind == "channel.subscribe":
            if not event.get("is_gift"):  # a gifted one is counted for the person who paid
                send("sub", tier=event.get("tier"))
        elif kind == "channel.subscription.message":
            send("sub", tier=event.get("tier"), months=event.get("cumulative_months"), text=(event.get("message") or {}).get("text"))
        elif kind == "channel.subscription.gift":
            send("giftsub", count=event.get("total"), tier=event.get("tier"))
        elif kind == "channel.cheer" or kind == "channel.bits.use" and event.get("type") != "cheer":  # the second adds Power-ups
            send("bits", count=event.get("bits"))
        elif kind == "channel.raid":
            send("raid", user=event.get("from_broadcaster_user_id"), name=event.get("from_broadcaster_user_name"), handle=event.get("from_broadcaster_user_login"),
                 count=event.get("viewers"))
        elif kind == "channel.channel_points_custom_reward_redemption.add":
            send("redeem", reward=(event.get("reward") or {}).get("title"), text=event.get("user_input"))
        elif kind == "stream.online":
            self.online_at, self.offline_at, self.empty = time.monotonic(), 0, 0
            send("live")
        elif kind == "stream.offline":
            self.online_at, self.offline_at = 0, time.monotonic()
            send("offline")
