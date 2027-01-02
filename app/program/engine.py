"""Stream state: what the streaming platforms send in, what the overlay shows, and what is waiting for the game."""
import json
import logging
import os
import re
import threading
import time
import uuid
from collections import deque
from pathlib import Path

import addons
import colors
import extras
import friends
import game7d
import gifts
import packages
import platforms
import store
from extras import extra_action
from looks import Look

HAZARDS = ("spawn:", "horde")
MESSAGE = "@message"  # a reward every profile has: words on the overlay
MESSAGE_LABEL = "Show a message on stream"
SILENT = 300  # seconds without anything from TikTok before a live counts as over
NEW_STREAM = 1800  # after this many quiet seconds, the next live is a new stream and its counts start at zero
LIKES_LIMIT = 20  # most rewards one jump in likes can earn


class SevenDays:
    """The built-in 7 Days to Die link. Add-ons offer the same things, see addons.AddOn.

    `extra` is an add-on that extends it: more rewards, and its own Link, which is a game7d.Game that knows more.
    """
    def __init__(self, factory, extra=None):
        self.factory, self.extra = factory, extra
        self.actions = {**game7d.ACTIONS, **{k: v for k, v in extra.actions.items() if k not in game7d.ACTIONS}} if extra else game7d.ACTIONS

    def added(self, action):
        return self.extra is not None and not game7d.valid_action(action) and self.extra.valid(action)

    def valid(self, action):
        return game7d.valid_action(action) or self.added(action)

    def label(self, action, amount=1):
        return self.extra.label(action, amount) if self.added(action) else game7d.label(action, amount)

    def stamp(self):
        return self.extra.stamp() if self.extra else []

    def limit(self, action):
        return self.extra.limit(action) if self.added(action) else game7d.MAX_AMOUNT.get(action, 100)

    def danger(self, action):
        return self.extra.danger(action) if self.added(action) else action.startswith(HAZARDS)

    def open(self, config):
        if self.extra:
            try:
                return self.extra.module().Link(self.extra.folder, config)
            except Exception:  # a broken add-on must not take the built-in rewards with it
                logging.exception("Add-on %s", self.extra.id)
        return self.factory(config)

    def alive(self, game):
        return len(game.hostiles())

    def ready(self, game):
        if self.extra and hasattr(game, "status"):
            return " ".join(str(game.status()).split())[:300]
        return f"Connected. Playing as {game.player()['name']}." + (f" The add-on {self.extra.name} has a problem and is not used." if self.extra else "")


def number(value, default=0):
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError, OverflowError):
        return default


def clean(value, limit=60):
    text = "".join(c if c.isprintable() else " " for c in str(value or ""))
    return " ".join(text.split())[:limit]


def person(data):
    user = data.get("user") if isinstance(data.get("user"), dict) else {}
    name = clean(data.get("nickname") or user.get("nickname") or data.get("uniqueId") or user.get("uniqueId"), 40)
    return clean(data.get("userId") or user.get("userId") or data.get("uniqueId"), 60), name or "Someone"


def gift_details(data):
    """TikFinity's gift fields. None while a gift streak is still counting up."""
    detail = data.get("giftDetails") or data.get("gift")
    detail = detail if isinstance(detail, dict) else {}
    pick = lambda *keys: next((s[k] for s in (data, detail) for k in keys if s.get(k) is not None), None)
    if number(pick("giftType", "gift_type")) == 1 and pick("repeatEnd", "repeat_end") not in (True, 1, "1", "true"):
        return None
    return dict(name=clean(pick("giftName", "name")) or "Gift", coins=number(pick("diamondCount", "diamond_count", "coins")),
                count=min(1000, max(1, number(pick("repeatCount", "repeat_count"), 1))),
                key=clean(data.get("msgId") or data.get("messageId"), 80))


def new_session():
    return dict(id=uuid.uuid4().hex, viewers=0, likes=0, likes_seen=False, start_likes=0, followers=0, shares=0,
                gifts=0, coins=0, viewer_likes={}, supporters={}, followed=[], gift_counts={}, heard=0, ended=False,
                subs=0, bits=0, superchats=0, yt_likes=0, yt_broadcast=None)


class Engine:
    def __init__(self, folder=None, game_factory=game7d.Game):
        self.folder = folder or store.data_folder()
        self.lock = threading.RLock()
        settings, before = store.default_settings(), store.read_json(self.folder / "settings.json")
        if before and "colors" not in before:  # from before templates: keep that look, whatever this copy starts new users with
            settings["colors"] = dict(second="", face=colors.FACE, text=colors.TEXT)
        if before and "profiles" not in before:  # from before profiles, when 7 Days to Die was always there
            settings["profiles"].append(dict(store.SEVEN))
        if before and "first_steps" not in before:  # they found their way before the list existed
            settings["first_steps"]["hidden"] = True
        self.settings = store.merge(settings, before)
        saved = store.read_json(self.folder / "session.json") or {}
        self.session = store.merge(new_session(), saved.get("session"))
        self.viewers = {}  # platform: viewers now
        self.session["viewers"] = 0
        if saved and "heard" not in (saved.get("session") or {}):  # from before 1.7.2: the file's own time is close enough
            try:
                self.session["heard"] = (self.folder / "session.json").stat().st_mtime
            except OSError:
                pass
        self.queue = [{"profile": "seven"} | q for q in saved.get("queue", []) if isinstance(q, dict) and q.get("action")]
        # Rewards to send later. In a file of its own, so an older version can't send them or lose them.
        self.saved = [{"why": "", "maybe": False} | q for q in (store.read_json(self.folder / "saved.json") or {}).get("rewards", []) if isinstance(q, dict) and {"id", "action", "amount", "sender", "profile"} <= set(q)]
        kept = {q["id"] for q in self.saved}
        self.queue = [q for q in self.queue if q.get("id") not in kept]  # the PC stopped in the middle of a move
        self.saved_written, self.sending = list(self.saved), None  # sending: the reward that is on its way to the game
        for row in self.settings["profiles"]:
            self.settings["overlay"][row["id"]] = store.overlay_choices() | self.settings["overlay"].get(row["id"], {})
        if self.settings["profile"] not in [row["id"] for row in self.settings["profiles"]]:
            self.settings["profile"] = "general"
        self.known_followers = set(saved.get("known_followers", []))
        self.timer = store.merge(dict(running=False, since=0, total=0), saved.get("timer"))
        self.game_factory = game_factory
        self.seen, self.seen_order = set(), deque()
        self.events, self.alerts, self.chat_out = deque(maxlen=150), deque(maxlen=30), deque(maxlen=20)
        self.counter = 0
        self.links = {}   # platform: whether its events can come in
        self.lives = {}   # platform: live or not. Missing while it isn't known
        self.heard = self.not_live_until = 0  # when TikTok last sent something, and until when viewer counts don't mean live
        self.heard_from = {}  # the same for the other platforms
        self.rewards_on = False   # always starts off: nothing reaches the game until he presses the button
        self.hazards_paused = False
        self.game_status = dict(state="off", text="Rewards are off.")
        self.creatures = []
        self.alive = None  # zombies near the player, when the game can tell
        self.dirty = False
        self.asked = set()  # friends the user has been told about
        try:  # the limits may have changed while the app was closed, and a pause never outlives it
            self.tell_friends(self.settings)
        except (ValueError, TypeError, KeyError) as error:
            logging.warning("Friends' rewards: %s", error)
        self.look = Look(self)
        self.gifts = gifts.Gifts(self.folder)
        self.wallets = store.read_json(self.folder / "points.json") or {}  # viewer: [name, points]
        self.earned, self.used = {}, {}  # when viewers last earned points, and when commands were last used
        self.stopping = threading.Event()
        self.sources = {}  # the Twitch and YouTube links, set by main
        self.on_chat = None  # a game add-on that shows chat itself, set by main, see panels.py
        self.reset_if_old()  # a restart in the middle of a live keeps its counts
        self.extras = None
        self.extras = extras.Extras(self)

    # ---------- saving ----------
    def save_settings(self):
        with self.lock:
            store.write_json(self.folder / "settings.json", self.settings)

    def save_session(self):
        with self.lock:
            self.dirty = False
            had = {q["id"] for q in self.saved_written}
            if any(q["id"] not in had for q in self.saved):  # written before it leaves the waiting list, so it's never in neither
                self.save_saved()
            store.write_json(self.folder / "session.json", dict(
                session=self.session, queue=self.queue, known_followers=sorted(self.known_followers)[-50000:],
                timer=self.timer))
            if self.wallets:
                store.write_json(self.folder / "points.json", self.wallets)
            if self.saved != self.saved_written:
                self.save_saved()

    def save_saved(self):
        store.write_json(self.folder / "saved.json", dict(rewards=self.saved))
        self.saved_written = list(self.saved)

    def log(self, kind, text, who="", safe=None, platform=""):
        with self.lock:
            self.counter += 1
            self.events.append(dict(id=self.counter, at=time.time(), kind=kind, text=clean(text, 240), who=who, tag=self.tag(platform) if platform else "", safe=clean(safe or text, 240)))

    # ---------- profiles ----------
    def row(self, identity=None):
        identity = identity or self.settings["profile"]
        return next((p for p in self.settings["profiles"] if p["id"] == identity), None)

    def kind(self, identity=None):
        """What a profile can do in a game, or None for one that only shows an overlay or whose add-on can't be read."""
        kind = self.game(identity)
        return self.extras.wrap(kind, identity or self.settings["profile"]) if kind and self.extras else kind

    def game(self, identity=None):
        """The same, without what add-ons for the stream put on top."""
        row = self.row(identity)
        if row and row["kind"] == "seven":
            return SevenDays(self.game_factory, addons.extending(self.folder, "seven"))
        if row and row["kind"].startswith("addon:"):
            try:
                return addons.load(self.folder, row["kind"][6:])
            except (OSError, ValueError, KeyError, TypeError):
                return None
        return None

    def has_seven(self):
        """Whether anything about 7 Days to Die is shown: only with its add-on, or for people who already had the profile."""
        return any(p["kind"] == "seven" for p in self.settings["profiles"]) or addons.extending(self.folder, "seven") is not None

    # ---------- rewards from friends who join this world ----------
    def takes_friends(self):
        extra = addons.extending(self.folder, "seven")
        return extra is not None and extra.friends

    def tell_friends(self, settings, paused=None):
        friends.write(self.folder, settings, self.hazards_paused if paused is None else paused, self.takes_friends())

    def watch_friends(self):
        if self.takes_friends():
            for person in friends.status(self.folder)[1]:
                if person["id"] not in self.settings["friends"]["players"] and person["id"] not in self.asked:
                    self.asked.add(person["id"])
                    self.log("system", f"{person['name']} joined your world and wants to send rewards. Allow them under Friends in my world.")

    def actions(self):
        kind = self.kind()
        return {**(kind.actions if kind else {}), MESSAGE: MESSAGE_LABEL}

    def rules(self):
        name = self.settings["profile"]
        return (self.settings["rules"] if name == "seven" else []) + self.settings["profile_rules"].get(name, []) + self.settings["platform_rules"].get(name, [])

    def shown_rules(self):
        """Without the rows that only work on a platform the user didn't choose. Those are kept for when they do."""
        return [r for r in self.rules() if platforms.fits(platforms.TRIGGERS, r["trigger"], self.settings)]

    def set_rules(self, rows, everything=False):
        name = self.settings["profile"]
        rows = check_rules(rows, self.kind(), self.kept())
        if not everything:
            rows += [r for r in self.rules() if not platforms.fits(platforms.TRIGGERS, r["trigger"], self.settings) and r["id"] not in [x["id"] for x in rows]]
        self.settings["platform_rules"][name] = [r for r in rows if r["trigger"] not in platforms.FIRST]
        rows = [r for r in rows if r["trigger"] in platforms.FIRST]
        if name == "seven":  # older versions read "rules" and refuse messages and add-on rewards in it
            self.settings["rules"] = [r for r in rows if game7d.valid_action(r["action"])]
            rows = [r for r in rows if not game7d.valid_action(r["action"])]
        self.settings["profile_rules"][name] = rows
        self.save_settings()

    def commands(self):
        """The commands of this profile. Messages belong to every profile, game rewards to the one they were made in."""
        return [c for c in self.settings["commands"] if c["profile"] in ("", self.settings["profile"])]

    def kept(self):
        """Rewards already in this profile that stay when the add-on they need is gone."""
        return {r["action"] for r in self.rules() + self.commands() if self.row()["kind"] == "seven" or extra_action(r["action"])}

    def set_commands(self, rows, adding=False):
        name, mine = self.settings["profile"], self.commands()
        rows = check_commands(rows, self.kind(), name, self.kept())
        if adding:  # from a package: never replaces a command that is already there
            for row in rows:
                row["profile"] = name
            rows = [r for r in rows if r["command"] not in [c["command"] for c in mine]]
            self.settings["commands"] = self.settings["commands"] + rows
        else:
            self.settings["commands"] = [c for c in self.settings["commands"] if c not in mine] + rows
        self.save_settings()

    def free_name(self, name):
        name, taken = clean(name, 26) or "Profile", {p["name"].casefold() for p in self.settings["profiles"]}
        return next(n for n in [name, *(f"{name} {i}" for i in range(2, 30))] if n.casefold() not in taken)

    def add_profile(self, name, kind):
        name, profiles = clean(name, 30), self.settings["profiles"]
        if not name:
            raise ValueError("Give the profile a name.")
        if any(p["name"].casefold() == name.casefold() for p in profiles):
            raise ValueError("There is already a profile with that name.")
        if len(profiles) >= 20:
            raise ValueError("20 profiles is the most.")
        if kind.startswith("addon:"):
            if addons.load(self.folder, kind[6:]).extends == "seven":  # it brings in the 7 Days to Die profile, or adds to it
                if not self.row("seven"):
                    row = dict(store.SEVEN)
                    if any(p["name"].casefold() == row["name"].casefold() for p in profiles):
                        row["name"] = self.free_name(row["name"])
                    self.settings["looks"]["seven"] = self.look.current()  # starts out looking like the profile they were in
                    self.settings["overlay"]["seven"] = dict(self.settings["overlay"][self.settings["profile"]])
                    self.settings["profiles"] = profiles + [row]
                return self.update_settings({"profile": "seven"})
            if addons.load(self.folder, kind[6:]).extends == "stream":
                raise ValueError("That add-on works in every profile, so it doesn't need one.")
        elif kind not in ("general", "seven"):
            raise ValueError("Choose what the profile is for.")
        elif kind == "seven" and not self.has_seven():
            raise ValueError("That needs the add-on 7 Days to Die Plus. Add it in Setup first. Nothing was changed.")
        identity = "p" + uuid.uuid4().hex[:8]
        self.settings["looks"][identity] = self.look.current()
        self.settings["overlay"][identity] = dict(self.settings["overlay"][self.settings["profile"]])
        if kind == "seven":
            self.settings["profile_rules"][identity] = [
                dict(r, id=uuid.uuid4().hex[:8]) for r in self.settings["rules"] + self.settings["profile_rules"].get("seven", [])]
            self.settings["platform_rules"][identity] = [dict(r, id=uuid.uuid4().hex[:8]) for r in self.settings["platform_rules"].get("seven", [])]
            self.extras.copy("seven", identity)
        profiles.append(dict(id=identity, name=name, kind=kind))
        self.update_settings({"profile": identity})

    def remove_profile(self, identity):
        if identity == "general" or not self.row(identity):
            raise ValueError("That profile can't be removed.")
        if self.settings["profile"] == identity:
            self.update_settings({"profile": "general"})
        self.settings["profiles"] = [p for p in self.settings["profiles"] if p["id"] != identity]
        self.settings["overlay"].pop(identity, None)
        self.settings["profile_rules"].pop(identity, None)
        self.settings["platform_rules"].pop(identity, None)
        self.settings["looks"].pop(identity, None)
        self.extras.forget(identity)
        self.settings["commands"] = [c for c in self.settings["commands"] if c["profile"] != identity]
        self.queue = [q for q in self.queue if q["profile"] != identity]
        self.saved = [q for q in self.saved if q["profile"] != identity]
        self.save_settings()

    # ---------- platforms ----------
    def uses(self, platform):
        return bool(self.settings["platforms"].get(platform))

    @property
    def connected(self):
        return bool(self.links.get("tiktok"))

    @property
    def live(self):
        """True while live anywhere, None while nobody knows."""
        return any(self.lives.values()) if self.lives else None

    def on_link(self, platform, connected):
        with self.lock:
            name = platforms.NAMES[platform]
            if connected != self.links.get(platform, False) and self.uses(platform):
                self.log("system", f"Connected to {name}." if connected else f"{name} disconnected. Trying again.")
            self.links[platform] = connected

    def link_list(self):
        """One line for each chosen platform, as the pages show it."""
        closed = {"tiktok": "Open TikFinity to connect", "twitch": "Connect Twitch in Setup", "youtube": "Open Streamer.bot for YouTube"}
        source = self.sources
        if "twitch" in source and source["twitch"].saved:
            closed["twitch"] = "Connecting to Twitch"
        if "youtube" in source and source["youtube"].text:
            closed["youtube"] = "YouTube needs you, see Setup"
        return [dict(platform=p, ok=bool(self.links.get(p)), text=closed[p] if not self.links.get(p) else f"{platforms.NAMES[p]} is live" if self.lives.get(p)
                     else "TikFinity connected" if p == "tiktok" else f"{platforms.NAMES[p]} connected") for p in platforms.chosen(self.settings)]

    def tag(self, platform):
        """The platform's name next to an event, when there is more than one to tell apart."""
        return platforms.NAMES[platform] if len(platforms.chosen(self.settings)) > 1 else ""

    def set_viewers(self, platform, count):
        self.viewers[platform] = number(count)
        self.session["viewers"] = sum(self.viewers.values())

    def go_live(self, platform):
        if not self.live and self.settings["auto_timer"] and not self.timer["running"]:
            self.timer.update(running=True, since=time.time())
        self.lives[platform] = True

    def on_platform(self, platform, kind, key="", user="", name="", handle="", **data):
        """Everything from Twitch and YouTube. Viewers' ids get the platform in front, so nobody is mixed up with someone elsewhere."""
        with self.lock:
            if not self.uses(platform):
                return
            if key and not self.first_time(f"{platform}:{key}"):
                return
            self.heard_from[platform] = time.monotonic()
            if kind in ("live", "viewers"):
                if not self.lives.get(platform):
                    self.reset_if_old()
                    if not self.session["heard"]:  # people also chat and follow between streams, which doesn't count for this one
                        self.fresh_counts()
                self.go_live(platform)
            if self.lives.get(platform):  # chat goes on between streams, so only a live keeps the counts
                self.reset_if_old()
                self.session["heard"] = time.time()
            who = dict(user=f"{platform}:{clean(user, 60)}" if user else "", name=clean(name, 40) or "Someone")
            if kind == "offline":
                if self.lives.get(platform):
                    self.live_over(platform, f"{platforms.NAMES[platform]} says the live has ended.")
                self.lives[platform] = False
            elif kind == "viewers":
                self.set_viewers(platform, data.get("count"))
            elif kind == "likes":
                self.youtube_likes(number(data.get("count")), data.get("broadcast"))
            elif kind == "chat":
                text = clean(data.get("text"), 200)
                if text:
                    handles = [clean(handle, 60).casefold().lstrip("@")] if handle else []
                    self.said(who["user"], who["name"], text, handles + [f"{platform}:{h}" for h in handles], platform, data.get("home", True))
            elif kind == "follow":
                self.followed(who["user"], who["name"], platform)
            elif kind != "live":
                self.support(platform, kind, **who, **data)
            self.dirty = True

    def support(self, platform, kind, user, name, count=1, tier="", level=1, amount="", reward="", text="", months=0):
        """Everything viewers give on Twitch and YouTube, and raids and channel point rewards."""
        count, level, reward = max(1, number(count, 1)), min(11, max(1, number(level, 1))), clean(reward, 60)
        amount, sub = clean(amount, 30) or "a Super Chat", platforms.SUB_WORTH.get(str(tier), 500)
        many = lambda word: f"{count:,} {word}{'' if count == 1 else 's'}"
        # what the activity list says, which count goes up and by how much, what it's worth, and what the rules look at
        line, counter, more, worth, value, times = {
            "sub": ("subscribed" + (f" for {number(months)} months" if number(months) > 1 else ""), "subs", 1, sub, None, 1),
            "giftsub": ("gifted " + many("sub"), "subs", count, sub * count, None, count),
            "bits": ("cheered " + many("Bit"), "bits", count, count, count, 1),
            "raid": ("raided with " + many("viewer"), "", 0, 0, count, 1),
            "redeem": (f"used {reward or 'a reward'}", "", 0, 0, None, 1),
            "superchat": (f"sent {amount}", "superchats", 1, platforms.LEVEL_WORTH[min(level, 7)], level, 1),
            "jewels": (f"sent a gift worth {many('Jewel')}", "", 0, count, count, 1),
            "member": ("is a member", "subs", 1, 500, None, 1),
            "giftmember": ("gifted " + many("membership"), "subs", count, 500 * count, None, count),
        }[kind]
        if counter:
            self.session[counter] += more
        text = clean(text, 160)
        self.log("gift", line + (f": {text}" if text else ""), name, platform=platform)
        if worth:
            unit = {"bits": "Bits", "superchat": "Super Chats", "jewels": "Jewels", "member": "memberships", "giftmember": "memberships"}.get(kind, "subs")
            self.supporter(user or name, name, worth, unit, more or count)
            points = self.settings["points"]
            self.earn(user, name, count * (points["bit"] if kind in ("bits", "jewels") else points["support"]))
        values = dict(count=count, amount=amount, reward=reward, coins=worth)
        if kind in self.settings["alerts"] and not (kind == "bits" and count < self.settings["alerts"]["min_bits"]):
            self.alert(kind, name=name, **values)
        if self.rewards_on and self.settings["game"]["show_gifts"] and kind != "redeem":
            self.chat_out.append((time.time(), f"{name} {line}"))
        if worth:
            self.extras.each("gift", dict(platform=platform, kind=kind, user=user or name, name=name, gift={"superchat": "Super Chat", "bits": "Bits", "jewels": "Jewels", "sub": "Sub", "giftsub": "Gifted sub", "member": "Membership", "giftmember": "Gifted membership"}[kind],
                                          count=count, worth=worth, amount=amount if kind == "superchat" else ""))
        rows = [r for r in self.rules() if r["enabled"] and r["trigger"] == kind]
        if value is not None:
            self.best(rows, value, name, times, **values)
        else:
            for row in rows:
                if kind != "redeem" or str(row["value"]).casefold() == reward.casefold():
                    self.give(row, name, times, **values)

    def best(self, rows, value, name, times, own=(), **values):
        """The highest row an amount reaches, or the rows made for exactly this. A message and a game reward don't push each other aside."""
        tiers = sorted((r for r in rows if 0 < number(r["value"]) <= value), key=lambda r: -number(r["value"]))
        for message in (False, True):
            exact, worth = ([r for r in some if (r["action"] == MESSAGE) == message] for some in (own, tiers))
            for chosen in exact or worth[:1]:
                self.give(chosen, name, times, **values)

    def supporter(self, key, name, worth, unit, count):
        row = self.session["supporters"].setdefault(key, dict(name=name, coins=0))
        parts = row.get("parts") or ({"coins": row["coins"]} if row["coins"] else {})
        parts[unit] = parts.get(unit, 0) + count
        row.update(name=name, coins=row["coins"] + worth, parts=parts)

    def youtube_likes(self, total, broadcast):
        """YouTube gives the total of the broadcast. What was there before the app looked never pays."""
        s = self.session
        before = s["yt_likes"] if s["yt_broadcast"] == broadcast else total
        s.update(yt_broadcast=broadcast, yt_likes=max(before, total))
        self.milestones("likes", s["likes"] + before, s["likes"] + s["yt_likes"], "Everyone")

    def likes(self):
        return (self.session["likes"] if self.uses("tiktok") else 0) + (self.session["yt_likes"] if self.uses("youtube") else 0)

    # ---------- TikTok ----------
    def on_status(self, connected):
        with self.lock:
            if connected != self.connected and self.uses("tiktok"):
                self.log("system", "Connected to TikFinity." if connected else "TikFinity disconnected. Trying again.")
            self.links["tiktok"] = connected
            if not connected:
                self.lives.pop("tiktok", None)

    def first_time(self, key):
        if not key:
            return True
        if key in self.seen:
            return False
        self.seen.add(key)
        self.seen_order.append(key)
        if len(self.seen_order) > 20000:
            self.seen.discard(self.seen_order.popleft())
        return True

    def on_event(self, kind, data):
        handler = getattr(self, "event_" + kind, None) if kind in (
            "chat", "gift", "like", "follow", "share", "roomUser", "streamEnd") else None
        if handler and self.uses("tiktok"):
            try:
                with self.lock:
                    self.heard = time.monotonic()
                    if kind != "streamEnd":  # an end that arrives late belongs to the old stream
                        self.reset_if_old()
                        self.session["heard"] = time.time()
                    handler(data)
                    self.dirty = True
            except Exception:
                logging.exception("Skipped a %s event", kind)

    def event_roomUser(self, data):
        if time.monotonic() < self.not_live_until:
            return
        if self.session["ended"]:  # live again soon after the end: TikTok counts likes from zero, the rest carries on
            self.session.update(ended=False, likes=0, likes_seen=False, viewer_likes={})
        self.go_live("tiktok")
        self.set_viewers("tiktok", data.get("viewerCount"))

    def event_streamEnd(self, _data):
        self.session["ended"] = True
        self.not_live_until = time.monotonic() + 30  # a last viewer count can still arrive after the end
        self.live_over("tiktok", "TikTok says the live has ended.")

    def live_over(self, platform, text, silent=0):
        self.lives[platform] = False
        self.set_viewers(platform, 0)
        if not self.live and self.settings["auto_timer"] and self.timer["running"]:
            self.timer = dict(running=False, since=0, total=max(int(self.timer["total"]), self.elapsed() - int(silent)))
        self.dirty = True
        self.log("system", text)

    def fresh_counts(self):
        """Counts for a new stream. Waiting rewards stay: viewers paid for them."""
        self.session = new_session()
        self.dirty = True

    def reset_if_old(self):
        """Start the counts at zero when TikTok has been quiet so long that the saved ones belong to an earlier stream."""
        if not self.session["heard"] or abs(time.time() - self.session["heard"]) < NEW_STREAM:
            return
        self.fresh_counts()
        if self.settings["auto_timer"] or not self.timer["running"]:  # a timer started by hand is left alone
            self.timer = dict(running=False, since=0, total=0)
        self.log("system", "Counts are back to zero for the next stream." + (" Waiting rewards are kept." if self.queue else ""))

    def check_live(self):
        """TikFinity doesn't always say that a live ended. A real one keeps sending viewer counts, so a long silence means it's over."""
        with self.lock:
            silent = time.monotonic() - self.heard
            if self.lives.get("tiktok") and silent > SILENT:
                self.live_over("tiktok", "Nothing came from TikTok for 5 minutes, so the app takes it that the live has ended.", silent)
            for platform in ("twitch", "youtube"):  # these say when a live ends, unless the connection is gone
                silent = time.monotonic() - self.heard_from.get(platform, 0)
                if self.lives.get(platform) and not self.links.get(platform) and silent > SILENT:
                    self.live_over(platform, f"Nothing came from {platforms.NAMES[platform]} for 5 minutes, so the app takes it that the live has ended.", silent)
            if self.live is False:
                self.reset_if_old()

    def event_chat(self, data):
        user, name = person(data)
        text = clean(data.get("comment"), 200)
        if text and self.first_time("chat:" + clean(data.get("msgId"), 80) if data.get("msgId") else ""):
            handle = clean(data.get("uniqueId") or (data.get("user") or {}).get("uniqueId"), 60).casefold()
            self.said(user, name, text, [handle, "tiktok:" + handle] if handle else [], "tiktok")

    def said(self, user, name, text, handles, platform, home=True):
        self.log("chat", text, name, platform=platform)
        shown = self.on_chat and self.on_chat(self.tag(platform), name, text)
        if not shown and self.rewards_on and self.settings["game"]["show_chat"]:
            self.chat_out.append((time.time(), f"{name}: {text}"))
        if not home:
            return
        if text.startswith("!"):
            if not any(self.extras.each("command", platform, user, name, text.split()[0].casefold())):
                self.command(handles, user, name, text.split()[0].casefold())
        elif user and time.time() - self.earned.get(user, 0) >= self.settings["points"]["wait"]:
            self.earned[user] = time.time()
            self.earn(user, name, self.settings["points"]["chat"])

    # ---------- chat commands and points ----------
    def earn(self, user, name, points):
        if user and points > 0 and self.settings["points"]["on"] and (user in self.wallets or len(self.wallets) < 50_000):
            self.wallets[user] = [name, min(10**9, self.balance(user) + points)]

    def balance(self, user):
        row = self.wallets.get(user)
        return number(row[1]) if isinstance(row, list) and len(row) == 2 else 0

    def command(self, handles, user, name, word):
        rows = [c for c in self.commands() if c["enabled"] and c["command"] == word and (not c["viewer"] or c["viewer"] in handles)]
        row = next(iter(sorted(rows, key=lambda c: (not c["viewer"], not c["profile"]))), None)
        if not row or "{points}" in row.get("text", "") and not self.settings["points"]["on"]:
            return
        now, everyone, each = time.monotonic(), (row["id"], ""), (row["id"], user or name)
        if now - self.used.get(everyone, -1e9) < row["all_wait"] or now - self.used.get(each, -1e9) < row["each_wait"]:
            return
        cost = row["cost"] if self.settings["points"]["on"] else 0
        if cost > self.balance(user):
            self.used[each] = now - row["each_wait"] + min(10, row["each_wait"])
            return self.log("system", f"{name} needs {cost:,} points for {word}.", safe=f"Not enough points for {word}.")
        if not self.give(row, name, points=self.balance(user) - cost):
            return
        if cost:
            self.wallets[user] = [name, self.balance(user) - cost]
        if len(self.used) > 20_000:
            self.used.clear()
        self.used[everyone] = self.used[each] = now
        self.log("command", f"used {word}", name)

    def give(self, row, name, times=1, **values):
        """Carry out one row of the gift, like or command list. False if it couldn't be."""
        if row["action"] == MESSAGE:
            text = row.get("text", "")
            values = dict(name=name, value=number(row.get("value")), **values)
            text = re.sub(r"\{(\w+)\}", lambda m: (f"{v:,}" if isinstance(v := values.get(m[1], m[0]), int) else v), text)
            self.show("message", text)
            return True
        return self.enqueue(row["action"], number(row["amount"], 1) * times, name)

    def event_follow(self, data):
        self.followed(*person(data), "tiktok")

    def followed(self, user, name, platform):
        if user and user in self.session["followed"]:
            return
        if user:
            self.session["followed"].append(user)
        self.session["followers"] += 1
        self.log("follow", "subscribed" if platform == "youtube" else "followed", name, platform=platform)
        if user not in self.known_followers:
            self.earn(user, name, self.settings["points"]["follow"])
        self.alert("follow", name=name)
        if user not in self.known_followers:  # unfollow and refollow never pays twice
            if user:
                self.known_followers.add(user)
            self.match("follow", name)

    def event_share(self, data):
        user, name = person(data)
        if not self.first_time(f"share:{user}:{int(time.time() // 300)}"):
            return
        self.session["shares"] += 1
        self.log("share", "shared the stream", name, platform="tiktok")
        self.earn(user, name, self.settings["points"]["share"])
        self.alert("share", name=name)
        self.match("share", name)

    def event_gift(self, data):
        gift = gift_details(data)
        if gift is None or not self.first_time("gift:" + gift["key"] if gift["key"] else ""):
            return
        user, name = person(data)
        coins = gift["coins"] * gift["count"]
        self.session["gifts"] += gift["count"]
        self.session["coins"] += coins
        self.gifts.seen(gift["name"], gift["coins"], data, self.settings["gift_pictures"])
        counts = self.session["gift_counts"]
        if gift["name"] in counts or len(counts) < 500:
            counts[gift["name"]] = counts.get(gift["name"], 0) + gift["count"]
        self.supporter(user or name, name, coins, "coins", coins)
        self.earn(user, name, coins * self.settings["points"]["coin"])
        self.log("gift", f"sent {gift['count']} x {gift['name']} ({coins} coin{"" if coins == 1 else "s"})", name, platform="tiktok")
        if gift["coins"] >= number(self.settings["alerts"]["min_coins"]):
            self.alert("gift", name=name, gift=gift["name"], count=gift["count"], coins=coins)
        if self.rewards_on and self.settings["game"]["show_gifts"]:
            self.chat_out.append((time.time(), f"{name} sent {gift['count']} x {gift['name']}"))
        self.extras.each("gift", dict(platform="tiktok", kind="gift", user=user or name, name=name, gift=gift["name"], count=gift["count"], worth=coins, amount=""))
        rules = [r for r in self.rules() if r["enabled"]]
        exact = [r for r in rules if r["trigger"] == "gift" and gifts.same(r["value"], gift["name"])]
        self.best([r for r in rules if r["trigger"] == "coins"], gift["coins"], name, gift["count"], exact, gift=gift["name"], count=gift["count"], coins=coins)

    def event_like(self, data):
        user, name = person(data)
        key = clean(data.get("msgId"), 80)
        if key and not self.first_time("like:" + key):
            return
        count, total = number(data.get("likeCount")), number(data.get("totalLikeCount"))
        before = self.session["likes"]
        if not self.session["likes_seen"] or total and total < before * 0.5:
            # Opened mid-stream, or a new live began: milestones already passed never pay out.
            before = max(0, total - count)
            self.session.update(likes_seen=True, start_likes=before, likes=before, viewer_likes={})
        after = max(before, total) if total else before + count
        self.session["likes"] = after
        more = self.session["yt_likes"]
        self.milestones("likes", before + more, after + more, "Everyone")
        if user and count:
            had = number(self.session["viewer_likes"].get(user))
            self.session["viewer_likes"][user] = had + count
            self.milestones("viewer_likes", had, had + count, name)

    def milestones(self, trigger, before, after, name):
        for row in self.rules():
            step = number(row["value"]) if row["trigger"] == trigger and row["enabled"] else 0
            crossed = after // step - before // step if step else 0
            if crossed > 0:
                self.give(row, name, min(crossed, LIKES_LIMIT))

    def match(self, trigger, name):
        for row in self.rules():
            if row["enabled"] and row["trigger"] == trigger:
                self.give(row, name)

    def alert(self, kind, test=False, **values):
        options = self.settings["alerts"][kind]
        if not options["on"] and not test:
            return
        text = options["text"]
        for key in ("name", "gift", "count", "coins", "amount", "reward"):
            text = text.replace("{" + key + "}", str(values.get(key, "")))
        self.show(kind, text, number(values.get("coins")), self.gifts.find(values.get("gift", "")))

    def show(self, kind, text, coins=0, icon=""):
        self.counter += 1
        # Designs made before 1.9 know follow, gift, share and message. `type` says it exactly.
        known = "gift" if kind in ("sub", "giftsub", "bits", "superchat", "jewels", "member", "giftmember") else "share" if kind == "raid" else kind
        self.alerts.append(dict(id=self.counter, kind=known, type=kind, text=clean(text, 160), coins=coins, icon=icon, at=time.time()))

    # ---------- rewards ----------
    def enqueue(self, action, amount, sender, test=False):
        off = not test and not self.rewards_on
        if off and (not self.settings["game"]["save_when_off"] or sender == "Test Viewer"):
            return False
        kind = self.kind()
        if amount < 1 or kind is None:
            return False
        if not kind.valid(action):
            self.log("problem", f"{kind.label(action)} from {sender} was skipped: the add-on it needs is missing.",
                     safe=f"{kind.label(action)} was skipped: the add-on it needs is missing.")
            return False
        rows = kind.split(action, amount) if hasattr(kind, "split") else [dict(action=action, amount=amount)]  # one reward can be several
        items = [row | dict(id=uuid.uuid4().hex[:8], amount=min(row["amount"], kind.limit(row["action"])), sender=sender, profile=self.settings["profile"]) for row in rows]
        if off:
            return all([self.keep(item, "came in while rewards were off") for item in items])
        if len(self.waiting()) + len(items) > self.settings["game"]["max_waiting"]:
            if test:
                raise ValueError("The waiting list is full.")
            kept = all([self.keep(item, "the waiting list was full") for item in items])
            if kept:
                self.log("problem", f"The waiting list is full, so {sender}'s reward is in Saved for later.", safe="The waiting list is full, so a reward was saved for later.")
            return kept
        self.queue += items
        self.dirty = True
        self.extras.each("started", action, sender, items)
        return True

    def waiting(self):
        """What is waiting for this profile. Other profiles' rewards stay until it's their turn again."""
        return [q for q in self.queue if q["profile"] == self.settings["profile"]]

    # ---------- saved for later: sent only when the user says so ----------
    def keep(self, item, why="", maybe=False):
        """maybe: the game may have done it already."""
        if len(self.saved) >= 5000:
            self.log("problem", f"Saved for later is full, so {item['sender']}'s reward was skipped.", safe="Saved for later is full, so a reward was skipped.")
            return False
        self.saved = self.saved + [item | dict(why=why, maybe=maybe)]
        self.dirty = True
        return True

    def saved_here(self):
        return [q for q in self.saved if q["profile"] == self.settings["profile"]]

    def act_saved(self, do, identity):
        """One reward, or all of this profile's when there is no id."""
        if do == "keep":
            items = [q for q in self.waiting() if q is not self.sending and identity in (None, q["id"])]
            items = items[:max(0, 5000 - len(self.saved))]
            self.queue = [q for q in self.queue if not any(q is x for x in items)]
            for item in items:
                self.keep(item)
            self.log("system", f"Saved {len(items):,} for later." if items else "Nothing could be saved for later right now.")
            return
        items = [q for q in self.saved_here() if identity in (None, q["id"])]
        if do == "send":
            room = self.settings["game"]["max_waiting"] - len(self.waiting())
            if items and room < 1:
                raise ValueError("The waiting list is full. Try again when some have been delivered.")
            left, items = len(items) - room, items[:room]
            self.queue += [{k: v for k, v in q.items() if k not in ("why", "maybe")} for q in items]
            self.log("system", f"Moved {len(items):,} from Saved for later to Waiting." + (f" {left:,} didn't fit and are still saved." if left > 0 else ""))
        else:
            self.log("system", f"Deleted {len(items):,} from Saved for later.")
        gone = {q["id"] for q in items}
        self.saved = [q for q in self.saved if q["id"] not in gone]

    def next_item(self, kind, now, held_until, next_wave):
        """Helpful rewards go ahead of spawns that are waiting for room or for the player to leave base."""
        held = self.hazards_paused or getattr(kind, "holding", bool)()
        for item in self.waiting():
            if not kind.valid(item["action"]):  # its add-on is gone: keep it, don't block the rest
                continue
            hazard = kind.danger(item["action"])
            if hazard and (held or now < held_until or now < next_wave):
                continue
            return item, hazard
        return None, False

    def status(self, state, text):
        with self.lock:
            if self.game_status["text"] != text and state in ("waiting", "problem"):
                self.log("system" if state == "waiting" else "problem", text)
            self.game_status = dict(state=state, text=text)

    def run_game(self):
        game, used = None, None
        held_until = next_wave = next_check = next_chat = retry_at = 0
        spawn_hold = ""

        def close():
            try:
                if game:
                    game.close()
            except Exception:
                logging.exception("Closing the reward link")

        while not self.stopping.wait(0.25):
            with self.lock:
                on, kind = self.rewards_on, self.kind()
                config = dict(self.settings["game"])
                name = self.settings["profile"]
            if on and kind is None:
                self.status("problem", "This profile's add-on can't be read. See Setup.")
            if not on or kind is None:
                close()
                game = self.alive = None
                continue
            try:
                wanted = (name, kind.stamp(), config)
            except OSError:
                continue
            if used != wanted:
                close()
                game, used = None, wanted
                next_check = retry_at = held_until = 0
                spawn_hold = ""
            now = time.monotonic()
            if now < retry_at:
                continue
            item = self.sending = None
            try:
                if game is None:
                    game = kind.open(config)
                if now >= next_check:
                    next_check = now + 5
                    ready = kind.ready(game)
                    self.alive = kind.alive(game) if hasattr(kind, "alive") else None
                    if not self.creatures:
                        self.creatures = game.creatures()
                    with self.lock:
                        if not any(kind.danger(q["action"]) for q in self.waiting()):
                            spawn_hold = ""
                    if not spawn_hold:
                        self.status("ready", ready)
                with self.lock:
                    item, hazard = self.next_item(kind, now, held_until, next_wave)
                    self.sending = item
                if item:
                    try:
                        done = game.deliver(item["action"], item["amount"], item["sender"])
                    except game7d.Hold as error:
                        if not hazard:
                            raise
                        # Only spawns wait here. Heals, ammo and the rest keep arriving.
                        self.sending = None
                        spawn_hold, held_until = str(error), time.monotonic() + 5
                        self.status("waiting", spawn_hold)
                        continue
                    if hazard:
                        next_wave = time.monotonic() + max(1, number(config["gap"]))
                        if spawn_hold:
                            spawn_hold, next_check = "", 0
                    self.settle(item, done)
                elif now >= next_chat:
                    line = None
                    with self.lock:
                        while self.chat_out and line is None:
                            at, text = self.chat_out.popleft()
                            line = text if time.time() - at < 30 else None
                    if line:
                        next_chat = now + 2
                        game.say(line)
            except game7d.Hold as error:
                self.alive = self.sending = None
                self.status("waiting", str(error))
                retry_at, next_check, spawn_hold = time.monotonic() + 5, 0, ""
            except (game7d.Failed, game7d.Uncertain) as error:
                if item:
                    self.settle(item, item["amount"], str(error), isinstance(error, game7d.Uncertain))
                else:
                    self.status("problem", str(error))
            except Exception as error:
                logging.exception("Reward link")
                if item:
                    self.settle(item, item["amount"], f"Unexpected problem: {error}", True)
                self.status("problem", f"Unexpected problem: {error}")
                retry_at, next_check = time.monotonic() + 5, 0
        close()

    def label(self, item, amount):
        kind = self.kind(item["profile"])
        return kind.label(item["action"], amount) if kind else item["action"]

    def settle(self, item, done, problem="", maybe=False):
        with self.lock:
            self.sending = None
            text = self.label(item, min(done, item["amount"]))
            if problem and not maybe and item in self.queue and item.get("others"):  # picked at random: the game doesn't have it, so the next one
                action, amount = item["others"][0]
                self.log("problem", f"{text} from {item['sender']}: {problem} Trying {self.label(dict(item, action=action), amount)} instead.", safe=f"{text}: {problem} Trying another one.")
                item.update(action=action, amount=amount, others=item["others"][1:])
                self.dirty = True
                return
            if problem:
                kept = item["sender"] not in ("You", "Test Viewer") and self.keep(dict(item), problem[:120], maybe)
                after = ("It may have arrived, so it's in Saved for later." if maybe else "It's in Saved for later.") if kept else "It won't be sent again."
                self.log("problem", f"{text} from {item['sender']}: {problem} {after}", safe=f"{text}: {problem}")
            else:
                self.log("reward", f"{text} delivered", item["sender"])
            if item in self.queue:
                item["amount"] -= done
                if item["amount"] < 1:
                    self.queue.remove(item)
            self.dirty = True

    # ---------- timer ----------
    def elapsed(self):
        return int(self.timer["total"] + (time.time() - self.timer["since"] if self.timer["running"] else 0))

    # ---------- what the pages see ----------
    def overlay_state(self):
        with self.lock:
            s, session = self.settings, self.session
            goal = s["goal"]
            value = session["followers"] if goal["kind"] == "followers" else session["coins"] if goal["kind"] == "coins" else session[goal["kind"]] if goal["kind"] in ("subs", "bits") else self.likes()
            kind, show = self.kind(), dict(s["overlay"][s["profile"]])
            menu = [dict(when=platforms.title(r["trigger"], r["value"], s), game=r["action"] != MESSAGE, on=r["action"] == MESSAGE or self.rewards_on, symbol=gifts.SYMBOLS[r["trigger"]],
                         what="A message on stream" if r["action"] == MESSAGE else kind.label(r["action"], number(r["amount"], 1)),
                         icon=self.gifts.find(r["value"] if r["trigger"] == "gift" else "", r.get("icon", "")))
                    for r in self.shown_rules() if r["enabled"] and (r["action"] == MESSAGE or kind and kind.valid(r["action"]))]
            rewards = [[m["when"], m["what"]] for m in menu if m["game"] and self.rewards_on]
            if show["gift_strip"]:  # the strip says the same, better
                show["reward_list"] = False
            show.update({key: False for key in platforms.SHOWS if not platforms.fits(platforms.SHOWS, key, s)})
            show["icon"] = show["icon"] and store.has_logo(self.folder)
            return dict(accent=s["accent"], colors=colors.overlay(s), has_logo=store.has_logo(self.folder), name=s["stream_name"], handle=s["handle"], profile=self.row()["name"], show=show, gift_strip=s["gift_strip"], gift_menu=menu, revision=self.look.revision, viewers=session["viewers"],
                        likes=self.likes(), followers=session["followers"], subs=session["subs"], bits=session["bits"], platforms=platforms.chosen(s), elapsed=self.elapsed(),
                        goal=dict(label=goal["label"], target=max(1, number(goal["target"], 1)), value=value),
                        notice=s["notice"], socials=s["socials"], top=self.top(), gifts=self.gift_list()[:10], alert_seconds=s["alerts"]["seconds"], rewards=rewards,
                        alerts=[a for a in self.alerts if time.time() - a["at"] < 30], reward_icons={m["when"]: m["icon"] for m in menu if m["icon"]})

    def top(self):
        rows = sorted(self.session["supporters"].values(), key=lambda r: -r["coins"])[:5]
        return [dict(name=r["name"], coins=r["coins"], text=", ".join(f"{n:,} {unit[:-1] if n == 1 else unit}" for unit, n in (r.get("parts") or {"coins": r["coins"]}).items())) for r in rows]

    def gift_list(self):
        return sorted(([name, count] for name, count in self.session["gift_counts"].items()), key=lambda r: -r[1])

    def state(self):
        with self.lock:
            kind, waiting = self.kind(), self.waiting()
            return dict(settings=self.settings, look=self.look.state(), connected=self.connected, links=self.link_list(), available=platforms.available(self.settings), live=self.live, elapsed=self.elapsed(),
                        timer=self.timer["running"], rewards_on=self.rewards_on, hazards_paused=self.hazards_paused,
                        game=self.game_status, creatures=self.creatures, alive=self.alive, colors=colors.page(self.settings), template=colors.template(self.settings),
                        readable=colors.contrast(self.settings["colors"]["face"], self.settings["colors"]["text"]) >= 4.5,
                        zombies=sum(q["amount"] for q in waiting if q["action"].startswith("spawn:")),
                        kind=self.row()["kind"], has_seven=self.has_seven(), held={p["id"]: sum(q["profile"] == p["id"] for q in self.queue + self.saved) for p in self.settings["profiles"]}, friends=friends.state(self.folder, self.settings) if self.takes_friends() else None, actions=self.actions(), rules=self.shown_rules(), commands=self.commands(), game_rewards=kind is not None,
                        wallets=len(self.wallets), gift_icons=self.gifts.state(), addons=self.extras.found(), extras=self.extras.state(),
                        saved=dict(count=len(self.saved_here()), rows=[dict(id=q["id"], text=self.label(q, q["amount"]), sender=q["sender"], why=q["why"], maybe=q["maybe"]) for q in self.saved_here()[:100]]),
                        elsewhere=len(self.queue) - len(waiting), gifts=[[n, c, self.gifts.find(n)] for n, c in self.gift_list()[:40]],
                        launch=game7d.launch_options(self.settings["game"]), events=list(self.events),
                        queue=[dict(id=q["id"], text=self.label(q, q["amount"]), sender=q["sender"]) for q in waiting],
                        stats={k: self.likes() if k == "likes" else self.session[k] for k in platforms.STATS if platforms.fits(platforms.STATS, k, self.settings)}, top=self.top())

    # ---------- buttons ----------
    def update_settings(self, changes):
        with self.lock:
            merged = store.merge(self.settings, changes)
            merged["friends"] = {**merged["friends"], "players": self.settings["friends"]["players"]}  # only the Allow button adds people
            merged["extras"] = self.settings["extras"]  # add-ons check these themselves
            validate(merged)
            if merged["friends"] != self.settings["friends"] or merged["game"]["max_alive"] != self.settings["game"]["max_alive"]:
                self.tell_friends(merged)
            if merged["platforms"] != self.settings["platforms"]:
                platforms.fit(merged)
                if changes.get("welcomed") and not platforms.fits(platforms.SHOWS, "likes", merged):  # a fuller bar to start with
                    for shown in merged["overlay"].values():
                        shown["followers"] = True
                for name in platforms.NAMES:
                    if not merged["platforms"][name]:
                        self.lives.pop(name, None)
                        self.set_viewers(name, 0)
            if merged["profile"] != self.settings["profile"] and self.rewards_on:
                self.set_rewards(False)
            self.settings = merged
            self.save_settings()

    def set_rewards(self, on):
        with self.lock:
            if on and self.kind() is None:
                raise ValueError("This profile has no game rewards. Switch to one that does." if self.row()["kind"] == "general"
                                 else "This profile's add-on can't be read. See Setup.")
            self.rewards_on = on
            self.creatures = []
            self.chat_out.clear()
            self.game_status = dict(state="waiting", text="Connecting to the game.") if on else dict(state="off", text="Rewards are off.")
            self.log("system", "Rewards turned on." if on else "Rewards turned off. Anything waiting is kept.")

    def wants_gift_pictures(self):
        """Only for people on TikTok, once they said so, and never during a live, when the connection is needed."""
        s = self.settings
        return bool(s["welcomed"] and s["platforms"]["tiktok"] and s["gift_pictures"] and not self.live)

    def step(self, name):
        """Ticks off one of the first steps on the Live tab."""
        with self.lock:
            if not self.settings["first_steps"][name]:
                self.settings["first_steps"][name] = True
                self.save_settings()

    def act(self, name, body):
        with self.lock:
            if name == "rewards":
                self.set_rewards(bool(body.get("on")))
            elif name == "hazards":
                paused = bool(body.get("paused"))
                try:
                    self.tell_friends(self.settings, paused)
                finally:  # the user's own zombies stop in any case
                    self.hazards_paused = paused
            elif name == "clear_queue":
                gone = self.waiting()
                self.queue = [q for q in self.queue if q not in gone]
                self.log("system", f"Cleared {len(gone)} waiting rewards.")
            elif name in ("saved_keep", "saved_send", "saved_delete"):
                self.act_saved(name[6:], None if body.get("id") is None else str(body["id"]))
            elif name == "queue_remove":
                self.queue = [q for q in self.queue if q["id"] != body.get("id")]
            elif name == "template":
                chosen = colors.find(body.get("id"))
                if not chosen:
                    raise ValueError("Choose a template from the list.")
                self.update_settings({"accent": chosen["accent"], "colors": {k: chosen[k] for k in ("second", "face", "text")}})
            elif name == "send":
                action, amount = str(body.get("action", "")), number(body.get("amount"), 1)
                if action == MESSAGE:
                    return self.show("message", clean(body.get("text"), 120) or "This is a test message")
                if not self.rewards_on:
                    raise ValueError("Turn rewards on first, then test in the game.")
                if not self.kind().valid(action) or amount < 1:
                    raise ValueError("Choose a reward and an amount of at least 1.")
                self.enqueue(action, amount, "You", test=True)
            elif name == "rules":
                self.set_rules(body.get("rows"))
                self.step("actions")
            elif name == "commands":
                self.set_commands(body.get("rows"))
            elif name == "command_test":
                row = next((c for c in self.commands() if c["id"] == body.get("id")), None)
                if not row:
                    raise ValueError("Save your commands first.")
                if not self.give(row, "Test Viewer", points=100):
                    raise ValueError("Turn rewards on first, then test in the game.")
            elif name == "points_reset":
                self.wallets = {}
                (self.folder / "points.json").unlink(missing_ok=True)
                (self.folder / "points.bak").unlink(missing_ok=True)
            elif name == "starter":
                packages.add(self, self.starters()[int(body.get("number"))])
            elif name == "profile_add":
                self.add_profile(body.get("name"), str(body.get("kind", "")))
            elif name == "profile_rename":
                row, new = self.row(str(body.get("id"))), clean(body.get("name"), 30)
                if not row or not new or any(p["name"].casefold() == new.casefold() for p in self.settings["profiles"] if p is not row):
                    raise ValueError("Choose a name that isn't used yet.")
                row["name"] = new
                self.save_settings()
            elif name == "profile_remove":
                self.remove_profile(str(body.get("id")))
            elif name == "prompt_save":
                title, text = clean(body.get("title"), 60), str(body.get("text", "")).strip()[:20_000]
                if not title or not text:
                    raise ValueError("Give the prompt a name and some text.")
                rows = [p for p in self.settings["prompts"] if p["title"] != title]
                if len(rows) >= 50:
                    raise ValueError("50 saved prompts is the most.")
                self.settings["prompts"] = rows + [dict(title=title, text=text)]
                self.save_settings()
            elif name == "prompt_remove":
                self.settings["prompts"] = [p for p in self.settings["prompts"] if p["title"] != body.get("title")]
                self.save_settings()
            elif name in ("friend_allow", "friend_remove"):
                identity, players = str(body.get("id")), dict(self.settings["friends"]["players"])
                if name == "friend_allow":
                    person = next((p for p in friends.status(self.folder)[1] if p["id"] == identity), None)
                    if not person:
                        raise ValueError("They aren't in your world right now. Try again when they have joined.")
                    players[identity] = person["name"]
                else:
                    players.pop(identity, None)
                    self.asked.add(identity)  # they know, so no message about it
                changed = {**self.settings, "friends": {**self.settings["friends"], "players": players}}
                self.tell_friends(changed)
                self.settings = changed
                self.save_settings()
            elif name == "timer":
                total = self.elapsed()
                if body.get("do") == "reset":
                    self.timer = dict(running=False, since=0, total=0)
                else:
                    running = body.get("do") == "start"
                    self.timer = dict(running=running, since=time.time(), total=total)
            elif name == "new_stream":
                self.fresh_counts()
                self.events.clear()
                self.alerts.clear()
                self.timer = dict(running=False, since=0, total=0)
                self.log("system", "New stream started. Counts are back to zero." + (" Waiting rewards are kept." if self.queue else ""))
            elif name == "look":
                self.look.act(str(body.get("do", "")), body)
            elif name == "test_alert":
                kind = body.get("kind") if body.get("kind") in platforms.ALERTS else "gift"
                count = {"bits": 500, "raid": 25, "jewels": 100}.get(kind, 5)
                self.step("tested")
                self.alert(kind, test=True, name="Test Viewer", gift="Rose", count=count, coins=count, amount="$5.00")
            else:
                raise ValueError("Unknown button.")
            self.dirty = True

    @staticmethod
    def starters():
        return json.loads((Path(__file__).resolve().parent / "starters.json").read_text(encoding="utf-8"))

    def housekeeping(self):
        while not self.stopping.wait(2):
            self.check_live()
            try:
                self.watch_friends()
            except (OSError, ValueError, KeyError) as error:
                logging.warning("Friends' rewards: %s", error)
            with self.lock:
                self.extras.each("tick")
            if self.dirty:
                try:
                    self.save_session()
                except OSError:
                    self.dirty = True



def whole(value, low, high, what):
    if isinstance(value, bool) or not str(value).strip().isdigit() or not low <= int(value) <= high:
        raise ValueError(f"{what} must be a whole number from {low:,} to {high:,}.")
    return int(value)


def validate(s):
    """Raises ValueError with a sentence the person can act on."""
    if s["profile"] not in [p["id"] for p in s["profiles"]]:
        raise ValueError("Choose a profile.")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(s["accent"])):
        raise ValueError("Choose a color.")
    for key in ("second", "face", "text"):
        if not colors.is_color(s["colors"][key]) and (key != "second" or s["colors"][key]):
            raise ValueError("Choose a color.")
    s["stream_name"] = clean(s["stream_name"], 40)
    # A pasted profile link or a name with or without @ all become @name.
    handle = re.sub(r"^\s*(https?://)?(www\.)?tiktok\.com/", "", str(s["handle"]), flags=re.I).strip().lstrip("@").split("?")[0].split("/")[0]
    if not re.fullmatch(r"[A-Za-z0-9._]{0,30}", handle):
        raise ValueError("A TikTok username has only letters, numbers, dots and underscores.")
    s["handle"] = "@" + handle if handle else ""
    s["platforms"] = {name: bool(s["platforms"].get(name)) for name in platforms.NAMES}
    if not any(s["platforms"].values()):
        raise ValueError("Choose at least one place where you stream.")
    channel = re.sub(r"^\s*(https?://)?((www|m)\.)?youtube\.com/", "", str(s["youtube"]["channel"]), flags=re.I).strip()
    channel = "" if re.match(r"(channel|c|user)/", channel) and not channel.startswith("@") else channel.lstrip("@").split("?")[0].split("/")[0] if channel else None
    if channel == "" or channel and not re.fullmatch(r"[\w.·-]{1,30}", channel):
        raise ValueError("Type your YouTube handle, the name that starts with @.")
    s["youtube"] = dict(channel="@" + channel if channel else "", port=whole(s["youtube"]["port"], 1, 65535, "Streamer.bot's port"), password=str(s["youtube"]["password"])[:200])
    goal, alerts, game = s["goal"], s["alerts"], s["game"]
    goal["target"] = whole(goal["target"], 1, 100_000_000, "The goal")
    alerts["min_coins"] = whole(alerts["min_coins"], 0, 1_000_000, "Smallest gift to show")
    alerts["seconds"] = whole(alerts["seconds"], 2, 30, "Alert length")
    alerts["min_bits"] = whole(alerts["min_bits"], 0, 1_000_000, "Fewest Bits to show")
    for kind in platforms.ALERTS:
        alerts[kind]["text"] = str(alerts[kind]["text"])[:120]
    if game["mode"] not in ("local", "server"):
        raise ValueError("Choose how the game runs.")
    for key, low, high, what in (("port", 1024, 65533, "Game port"), ("server_port", 1, 65535, "Console port"),
                                 ("max_alive", 1, 100, "Most zombies alive"), ("max_waiting", 10, 2000, "Most rewards waiting"), ("wave", 1, 50, "Zombies per wave"),
                                 ("gap", 1, 120, "Seconds between waves")):
        game[key] = whole(game[key], low, high, what)
    for key in ("player", "server_host", "server_password"):
        game[key] = "".join(c for c in str(game[key]) if c.isprintable())[:120].strip()
    if not re.fullmatch(r"[0-9A-Za-z_]{16,64}", str(game["token"])):
        raise ValueError("The game link key is not valid.")
    friends.tidy(s["friends"], whole)
    strip = s["gift_strip"]
    strip["title"] = clean(strip["title"], 30) or "Gift effects"
    strip["style"] = "scroll" if strip["style"] == "scroll" else "one"
    strip["seconds"] = whole(strip["seconds"], 2, 60, "Seconds for each gift")
    strip["wide"], strip["tall"] = (whole(strip[k], 5, 95, "Height on screen") for k in ("wide", "tall"))
    s["gift_pictures"] = bool(s["gift_pictures"])
    points, socials = s["points"], s["socials"]
    points["on"] = bool(points["on"])
    for key, what in (("chat", "Points per message"), ("coin", "Points per coin"), ("follow", "Points for a follow"), ("share", "Points for a share"), ("bit", "Points per Bit"),
                      ("support", "Points for a sub, membership or Super Chat")):
        points[key] = whole(points[key], 0, 10_000, what)
    points["wait"] = whole(points["wait"], 0, 86_400, "Seconds between messages that earn points")
    socials["seconds"] = whole(socials["seconds"], 3, 60, "Seconds for each social")
    socials["rest"] = whole(socials["rest"], 3, 3600, "Seconds for the icon")
    if not isinstance(socials["list"], list) or len(socials["list"]) > 12:
        raise ValueError("12 socials is the most.")
    socials["list"] = [dict(site=clean(x.get("site"), 20), name=clean(x.get("name"), 40)) for x in socials["list"] if clean(x.get("name"), 40)]
    game["backpack"], game["save_when_off"] = bool(game["backpack"]), game["save_when_off"] is True
    s["rules"] = check_rules(s["rules"], SevenDays(None))


def check_rules(rows, kind, kept=()):
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("Keep the reward list under 100 rows.")
    rules = []
    for row in rows:
        trigger, value = row.get("trigger"), row.get("value", "")
        if trigger not in platforms.TRIGGERS:
            raise ValueError("Choose what triggers each reward.")
        if trigger in platforms.NAMED:
            value = clean(value, 60)
            if not value:
                raise ValueError("Type the gift's name, such as Rose." if trigger == "gift" else "Type the channel point reward's name, as it is on Twitch.")
        elif trigger in platforms.AMOUNTS:
            value = whole(value, 1, platforms.AMOUNTS[trigger], "Coins and likes" if trigger in platforms.FIRST else "How many")
        else:
            value = ""
        rules.append(dict(id=clean(row.get("id"), 20) or uuid.uuid4().hex[:8], enabled=bool(row.get("enabled")), trigger=trigger,
                          value=value, **({"icon": clean(row["icon"], 100)} if row.get("icon") else {}), **check_action(row, kind, kept)))
    return rules


def check_action(row, kind, kept=()):
    action = str(row.get("action", ""))
    if action == MESSAGE:
        text = clean(row.get("text"), 120)
        if not text:
            raise ValueError("Type the message to show.")
        return dict(action=action, amount=1, text=text)
    if kind is None or not (kind.valid(action) or action in kept):
        raise ValueError("Choose what happens. Creature and item names use only letters, numbers and _.")
    most = kind.limit(action) if kind.valid(action) else 100_000  # its add-on is gone, so its own limit is unknown
    return dict(action=action, amount=whole(row.get("amount"), 1, most, "Amount for " + kind.label(action, 1 if action != "xp" else 0)))


def check_commands(rows, kind, profile, kept=()):
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("Keep the command list under 100 rows.")
    result, seen = [], set()
    for row in rows:
        word, viewer = "!" + clean(row.get("command"), 30).casefold().lstrip("!"), clean(row.get("viewer"), 60).casefold().lstrip("@")
        if not re.fullmatch(r"![^\s!]{1,29}", word):
            raise ValueError("Type each command as one word, such as !hello.")
        if (word, viewer) in seen:
            raise ValueError(f"{word} is in the list twice.")
        seen.add((word, viewer))
        what = check_action(row, kind, kept)
        result.append(dict(id=clean(row.get("id"), 20) or uuid.uuid4().hex[:8], enabled=bool(row.get("enabled")), command=word, viewer=viewer,
                           profile="" if what["action"] == MESSAGE and not row.get("profile") else profile, cost=whole(row.get("cost", 0), 0, 1_000_000, "Points cost"),
                           all_wait=whole(row.get("all_wait", 30), 0, 86_400, "Wait for everyone"),
                           each_wait=whole(row.get("each_wait", 120), 0, 86_400, "Wait per viewer"), **what))
    return result
