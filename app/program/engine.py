"""Stream state: what TikTok sends in, what the overlay shows, and what is waiting for the game."""
import logging
import os
import re
import threading
import time
import uuid
from collections import deque
from pathlib import Path

import addons
import game7d
import store

HAZARDS = ("spawn:", "horde")
QUEUE_LIMIT = 500
LIKES_LIMIT = 20  # most rewards one jump in likes can earn


class SevenDays:
    """The built-in 7 Days to Die link. Add-ons offer the same things, see addons.AddOn."""
    actions = game7d.ACTIONS
    valid, label = staticmethod(game7d.valid_action), staticmethod(game7d.label)

    def __init__(self, factory):
        self.factory = factory

    def stamp(self):
        return []

    def limit(self, action):
        return game7d.MAX_AMOUNT.get(action, 100)

    def danger(self, action):
        return action.startswith(HAZARDS)

    def open(self, config):
        return self.factory(config)

    def ready(self, game):
        return f"Connected. Playing as {game.player()['name']}."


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
                gifts=0, coins=0, viewer_likes={}, supporters={}, followed=[], gift_counts={})


class Engine:
    def __init__(self, folder=None, game_factory=game7d.Game):
        self.folder = folder or store.data_folder()
        self.lock = threading.RLock()
        self.settings = store.merge(store.default_settings(), store.read_json(self.folder / "settings.json"))
        saved = store.read_json(self.folder / "session.json") or {}
        self.session = store.merge(new_session(), saved.get("session"))
        self.session["viewers"] = 0
        self.queue = [{"profile": "seven"} | q for q in saved.get("queue", []) if isinstance(q, dict) and q.get("action")]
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
        self.connected = False
        self.live = None
        self.rewards_on = False   # always starts off: nothing reaches the game until he presses the button
        self.hazards_paused = False
        self.game_status = dict(state="off", text="Rewards are off.")
        self.creatures = []
        self.dirty = False
        self.look = Look(self.folder)
        self.stopping = threading.Event()

    # ---------- saving ----------
    def save_settings(self):
        with self.lock:
            store.write_json(self.folder / "settings.json", self.settings)

    def save_session(self):
        with self.lock:
            self.dirty = False
            store.write_json(self.folder / "session.json", dict(
                session=self.session, queue=self.queue, known_followers=sorted(self.known_followers)[-50000:],
                timer=self.timer))

    def log(self, kind, text, who="", safe=None):
        with self.lock:
            self.counter += 1
            self.events.append(dict(id=self.counter, at=time.time(), kind=kind, text=clean(text, 240), who=who, safe=clean(safe or text, 240)))

    # ---------- profiles ----------
    def row(self, identity=None):
        identity = identity or self.settings["profile"]
        return next((p for p in self.settings["profiles"] if p["id"] == identity), None)

    def kind(self, identity=None):
        """What a profile can do in a game, or None for one that only shows an overlay or whose add-on can't be read."""
        row = self.row(identity)
        if row and row["kind"] == "seven":
            return SevenDays(self.game_factory)
        if row and row["kind"].startswith("addon:"):
            try:
                return addons.load(self.folder, row["kind"][6:])
            except (OSError, ValueError, KeyError, TypeError):
                return None
        return None

    def rules(self):
        name = self.settings["profile"]
        return self.settings["rules"] if name == "seven" else self.settings["profile_rules"].get(name, [])

    def set_rules(self, rows):
        kind, name = self.kind(), self.settings["profile"]
        if kind is None:
            raise ValueError("This profile has no game rewards.")
        rows = check_rules(rows, kind)
        if name == "seven":
            self.settings["rules"] = rows
        else:
            self.settings["profile_rules"][name] = rows
        self.save_settings()

    def add_profile(self, name, kind):
        name, profiles = clean(name, 30), self.settings["profiles"]
        if not name:
            raise ValueError("Give the profile a name.")
        if any(p["name"].casefold() == name.casefold() for p in profiles):
            raise ValueError("There is already a profile with that name.")
        if len(profiles) >= 20:
            raise ValueError("20 profiles is the most.")
        if kind.startswith("addon:"):
            addons.load(self.folder, kind[6:])
        elif kind not in ("general", "seven"):
            raise ValueError("Choose what the profile is for.")
        identity = "p" + uuid.uuid4().hex[:8]
        self.settings["overlay"][identity] = dict(self.settings["overlay"][self.settings["profile"]])
        if kind == "seven":
            self.settings["profile_rules"][identity] = [dict(r, id=uuid.uuid4().hex[:8]) for r in self.settings["rules"]]
        profiles.append(dict(id=identity, name=name, kind=kind))
        self.update_settings({"profile": identity})

    def remove_profile(self, identity):
        if identity in ("general", "seven") or not self.row(identity):
            raise ValueError("That profile can't be removed.")
        if self.settings["profile"] == identity:
            self.update_settings({"profile": "general"})
        self.settings["profiles"] = [p for p in self.settings["profiles"] if p["id"] != identity]
        self.settings["overlay"].pop(identity, None)
        self.settings["profile_rules"].pop(identity, None)
        self.queue = [q for q in self.queue if q["profile"] != identity]
        self.save_settings()

    # ---------- TikTok ----------
    def on_status(self, connected):
        with self.lock:
            if connected != self.connected:
                self.log("system", "Connected to TikFinity." if connected else "TikFinity disconnected. Trying again.")
            self.connected = connected
            if not connected:
                self.live = None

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
        if handler:
            try:
                with self.lock:
                    handler(data)
                    self.dirty = True
            except Exception:
                logging.exception("Skipped a %s event", kind)

    def event_roomUser(self, data):
        if not self.live and self.settings["auto_timer"] and not self.timer["running"]:
            self.timer.update(running=True, since=time.time())
        self.live = True
        self.session["viewers"] = number(data.get("viewerCount"))

    def event_streamEnd(self, _data):
        self.live = False
        self.session["viewers"] = 0
        if self.settings["auto_timer"] and self.timer["running"]:
            self.timer = dict(running=False, since=0, total=self.elapsed())
        self.log("system", "TikTok says the live has ended.")

    def event_chat(self, data):
        _, name = person(data)
        text = clean(data.get("comment"), 200)
        if text and self.first_time("chat:" + clean(data.get("msgId"), 80) if data.get("msgId") else ""):
            self.log("chat", text, name)
            if self.rewards_on and self.settings["game"]["show_chat"]:
                self.chat_out.append((time.time(), f"{name}: {text}"))

    def event_follow(self, data):
        user, name = person(data)
        if user and user in self.session["followed"]:
            return
        if user:
            self.session["followed"].append(user)
        self.session["followers"] += 1
        self.log("follow", "followed", name)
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
        self.log("share", "shared the stream", name)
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
        counts = self.session["gift_counts"]
        if gift["name"] in counts or len(counts) < 500:
            counts[gift["name"]] = counts.get(gift["name"], 0) + gift["count"]
        row = self.session["supporters"].setdefault(user or name, dict(name=name, coins=0))
        row.update(name=name, coins=row["coins"] + coins)
        self.log("gift", f"sent {gift['count']} x {gift['name']} ({coins} coin{"" if coins == 1 else "s"})", name)
        if gift["coins"] >= number(self.settings["alerts"]["min_coins"]):
            self.alert("gift", name=name, gift=gift["name"], count=gift["count"], coins=coins)
        if self.rewards_on and self.settings["game"]["show_gifts"]:
            self.chat_out.append((time.time(), f"{name} sent {gift['count']} x {gift['name']}"))
        rules = [r for r in self.rules() if r["enabled"]]
        exact = [r for r in rules if r["trigger"] == "gift" and str(r["value"]).casefold() == gift["name"].casefold()]
        tiers = sorted((r for r in rules if r["trigger"] == "coins" and 0 < number(r["value"]) <= gift["coins"]),
                       key=lambda r: -number(r["value"]))
        for chosen in exact or tiers[:1]:
            self.enqueue(chosen["action"], number(chosen["amount"], 1) * gift["count"], name)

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
        self.milestones("likes", before, after, "Total likes")
        if user and count:
            had = number(self.session["viewer_likes"].get(user))
            self.session["viewer_likes"][user] = had + count
            self.milestones("viewer_likes", had, had + count, name)

    def milestones(self, trigger, before, after, name):
        for row in self.rules():
            step = number(row["value"]) if row["trigger"] == trigger and row["enabled"] else 0
            crossed = after // step - before // step if step else 0
            if crossed > 0:
                self.enqueue(row["action"], number(row["amount"], 1) * min(crossed, LIKES_LIMIT), name)

    def match(self, trigger, name):
        for row in self.rules():
            if row["enabled"] and row["trigger"] == trigger:
                self.enqueue(row["action"], number(row["amount"], 1), name)

    def alert(self, kind, test=False, **values):
        options = self.settings["alerts"][kind]
        if not options["on"] and not test:
            return
        text = options["text"]
        for key in ("name", "gift", "count", "coins"):
            text = text.replace("{" + key + "}", str(values.get(key, "")))
        self.counter += 1
        self.alerts.append(dict(id=self.counter, kind=kind, text=clean(text, 160), coins=number(values.get("coins")), at=time.time()))

    # ---------- rewards ----------
    def enqueue(self, action, amount, sender, test=False):
        if not test and not self.rewards_on:
            return
        kind = self.kind()
        if amount < 1 or kind is None or not kind.valid(action):
            return
        if len(self.queue) >= QUEUE_LIMIT:
            self.log("problem", f"The waiting list is full, so {sender}'s reward was skipped.",
                     safe="The waiting list is full, so a reward was skipped.")
            return
        self.queue.append(dict(id=uuid.uuid4().hex[:8], action=action, amount=min(amount, kind.limit(action)), sender=sender,
                               profile=self.settings["profile"]))
        self.dirty = True

    def waiting(self):
        """What is waiting for this profile. Other profiles' rewards stay until it's their turn again."""
        return [q for q in self.queue if q["profile"] == self.settings["profile"]]

    def next_item(self, kind, now, held_until, next_wave):
        """Helpful rewards go ahead of spawns that are waiting for room or for the player to leave base."""
        for item in self.waiting():
            hazard = kind.danger(item["action"])
            if hazard and (self.hazards_paused or now < held_until or now < next_wave):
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
                game = None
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
            item = None
            try:
                if game is None:
                    game = kind.open(config)
                if now >= next_check:
                    next_check = now + 5
                    ready = kind.ready(game)
                    if not self.creatures:
                        self.creatures = game.creatures()
                    with self.lock:
                        if not any(kind.danger(q["action"]) for q in self.waiting()):
                            spawn_hold = ""
                    if not spawn_hold:
                        self.status("ready", ready)
                with self.lock:
                    item, hazard = self.next_item(kind, now, held_until, next_wave)
                if item:
                    try:
                        done = game.deliver(item["action"], item["amount"], item["sender"])
                    except game7d.Hold as error:
                        if not hazard:
                            raise
                        # Only spawns wait here. Heals, ammo and the rest keep arriving.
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
                self.status("waiting", str(error))
                retry_at, next_check, spawn_hold = time.monotonic() + 5, 0, ""
            except (game7d.Failed, game7d.Uncertain) as error:
                if item:
                    self.settle(item, item["amount"], str(error))
                else:
                    self.status("problem", str(error))
            except Exception as error:
                logging.exception("Reward link")
                if item:
                    self.settle(item, item["amount"], f"Unexpected problem: {error}")
                self.status("problem", f"Unexpected problem: {error}")
                retry_at, next_check = time.monotonic() + 5, 0
        close()

    def label(self, item, amount):
        kind = self.kind(item["profile"])
        return kind.label(item["action"], amount) if kind else item["action"]

    def settle(self, item, done, problem=""):
        with self.lock:
            text = self.label(item, min(done, item["amount"]))
            if problem:
                self.log("problem", f"{text} from {item['sender']}: {problem} It won't be sent again.", safe=f"{text}: {problem}")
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
            value = session["followers"] if goal["kind"] == "followers" else session["coins"] if goal["kind"] == "coins" else session["likes"]
            rewards = []
            kind = self.kind() if self.rewards_on else None
            if kind:
                titles = {"follow": lambda v: "Follow", "share": lambda v: "Share", "gift": str,
                          "coins": lambda v: f"Any {number(v)}+ coin gift", "likes": lambda v: f"Every {number(v):,} likes",
                          "viewer_likes": lambda v: f"Your {number(v):,} likes"}
                rewards = [[titles[r["trigger"]](r["value"]), kind.label(r["action"], number(r["amount"], 1))]
                           for r in self.rules() if r["enabled"]]
            return dict(accent=s["accent"], name=s["stream_name"], profile=self.row()["name"], show=s["overlay"][s["profile"]], revision=self.look.revision, viewers=session["viewers"],
                        likes=session["likes"], followers=session["followers"], elapsed=self.elapsed(),
                        goal=dict(label=goal["label"], target=max(1, number(goal["target"], 1)), value=value),
                        notice=s["notice"], top=self.top(), gifts=self.gift_list()[:10], alert_seconds=s["alerts"]["seconds"], rewards=rewards,
                        alerts=[a for a in self.alerts if time.time() - a["at"] < 30])

    def top(self):
        return sorted(self.session["supporters"].values(), key=lambda r: -r["coins"])[:5]

    def gift_list(self):
        return sorted(([name, count] for name, count in self.session["gift_counts"].items()), key=lambda r: -r[1])

    def state(self):
        with self.lock:
            kind, waiting = self.kind(), self.waiting()
            return dict(settings=self.settings, look=self.look.state(), connected=self.connected, live=self.live, elapsed=self.elapsed(),
                        timer=self.timer["running"], rewards_on=self.rewards_on, hazards_paused=self.hazards_paused,
                        game=self.game_status, creatures=self.creatures,
                        kind=self.row()["kind"], actions=kind.actions if kind else {}, rules=self.rules(), addons=addons.found(self.folder),
                        elsewhere=len(self.queue) - len(waiting), gifts=self.gift_list()[:40],
                        launch=game7d.launch_options(self.settings["game"]), events=list(self.events),
                        queue=[dict(id=q["id"], text=self.label(q, q["amount"]), sender=q["sender"]) for q in waiting],
                        stats={k: self.session[k] for k in ("viewers", "likes", "followers", "shares", "gifts", "coins")}, top=self.top())

    # ---------- buttons ----------
    def update_settings(self, changes):
        with self.lock:
            merged = store.merge(self.settings, changes)
            validate(merged)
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

    def act(self, name, body):
        with self.lock:
            if name == "rewards":
                self.set_rewards(bool(body.get("on")))
            elif name == "hazards":
                self.hazards_paused = bool(body.get("paused"))
            elif name == "clear_queue":
                gone = self.waiting()
                self.queue = [q for q in self.queue if q not in gone]
                self.log("system", f"Cleared {len(gone)} waiting rewards.")
            elif name == "send":
                action, amount = str(body.get("action", "")), number(body.get("amount"), 1)
                if not self.rewards_on:
                    raise ValueError("Turn rewards on first, then test in the game.")
                if not self.kind() or not self.kind().valid(action) or amount < 1:
                    raise ValueError("Choose a reward and an amount of at least 1.")
                self.enqueue(action, amount, "You", test=True)
            elif name == "rules":
                self.set_rules(body.get("rows"))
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
            elif name == "timer":
                total = self.elapsed()
                if body.get("do") == "reset":
                    self.timer = dict(running=False, since=0, total=0)
                else:
                    running = body.get("do") == "start"
                    self.timer = dict(running=running, since=time.time(), total=total)
            elif name == "new_stream":
                self.session = new_session()
                self.queue.clear()
                self.events.clear()
                self.alerts.clear()
                self.timer = dict(running=False, since=0, total=0)
                self.log("system", "New stream started. Counts are back to zero.")
            elif name == "look":
                self.look.act(str(body.get("do", "")), body.get("code", ""))
            elif name == "test_alert":
                kind = body.get("kind") if body.get("kind") in ("follow", "gift", "share") else "gift"
                self.alert(kind, test=True, name="Test Viewer", gift="Rose", count=5, coins=5)
            else:
                raise ValueError("Unknown button.")
            self.dirty = True

    def housekeeping(self):
        while not self.stopping.wait(2):
            if self.dirty:
                try:
                    self.save_session()
                except OSError:
                    self.dirty = True


class Look:
    """An overlay page changed with an AI assistant: tried in the preview first, then put on stream."""

    def __init__(self, folder):
        self.original = Path(__file__).resolve().parent / "web" / "overlay.html"
        self.custom, self.draft = folder / "overlay-custom.html", folder / "overlay-draft.html"
        self.revision = uuid.uuid4().hex[:8]  # open overlays reload when this changes

    def page(self, draft=False):
        path = self.draft if draft and self.draft.exists() else self.custom if self.custom.exists() else self.original
        return path.read_text(encoding="utf-8")

    def state(self):
        return dict(custom=self.custom.exists(), draft=self.draft.exists(), revision=self.revision)

    def act(self, do, code):
        if do == "try":
            code = str(code)
            start = re.search(r"<!doctype html|<html", code, re.I)
            end = code.lower().rfind("</html>")
            if not start or end < start.start():
                raise ValueError("Paste the whole page, from <!doctype html> to </html>. Ask ChatGPT for the complete file.")
            code = code[start.start():end + 7]
            if "/overlay/state" not in code:
                raise ValueError("That page doesn't read your stream's numbers. Ask ChatGPT to keep the /overlay/state part.")
            if len(code) > 400_000:
                raise ValueError("That page is too big.")
            self.draft.write_text(code, encoding="utf-8")
        elif do == "use":
            if not self.draft.exists():
                raise ValueError("Try a new look first.")
            os.replace(self.draft, self.custom)
        elif do == "drop":
            self.draft.unlink(missing_ok=True)
        elif do == "original":
            if self.custom.exists():
                os.replace(self.custom, self.draft)  # still there to put back
        else:
            raise ValueError("Unknown button.")
        self.revision = uuid.uuid4().hex[:8]


TRIGGERS = ("gift", "coins", "follow", "share", "likes", "viewer_likes")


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
    s["stream_name"] = clean(s["stream_name"], 40)
    goal, alerts, game = s["goal"], s["alerts"], s["game"]
    goal["target"] = whole(goal["target"], 1, 100_000_000, "The goal")
    alerts["min_coins"] = whole(alerts["min_coins"], 0, 1_000_000, "Smallest gift to show")
    alerts["seconds"] = whole(alerts["seconds"], 2, 30, "Alert length")
    for kind in ("follow", "gift", "share"):
        alerts[kind]["text"] = str(alerts[kind]["text"])[:120]
    if game["mode"] not in ("local", "server"):
        raise ValueError("Choose how the game runs.")
    for key, low, high, what in (("port", 1024, 65533, "Game port"), ("server_port", 1, 65535, "Console port"),
                                 ("max_alive", 1, 100, "Most zombies alive"), ("wave", 1, 50, "Zombies per wave"),
                                 ("gap", 1, 120, "Seconds between waves")):
        game[key] = whole(game[key], low, high, what)
    for key in ("player", "server_host", "server_password"):
        game[key] = "".join(c for c in str(game[key]) if c.isprintable())[:120].strip()
    if not re.fullmatch(r"[0-9A-Za-z_]{16,64}", str(game["token"])):
        raise ValueError("The game link key is not valid.")
    game["backpack"] = bool(game["backpack"])
    s["rules"] = check_rules(s["rules"], SevenDays(None))


def check_rules(rows, kind):
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("Keep the reward list under 100 rows.")
    rules = []
    for row in rows:
        trigger, value, action = row.get("trigger"), row.get("value", ""), str(row.get("action", ""))
        if trigger not in TRIGGERS:
            raise ValueError("Choose what triggers each reward.")
        if trigger == "gift":
            value = clean(value, 60)
            if not value:
                raise ValueError("Type the gift's name, such as Rose.")
        elif trigger in ("coins", "likes", "viewer_likes"):
            value = whole(value, 1, 10_000_000, "Coins and likes")
        else:
            value = ""
        if not kind.valid(action):
            raise ValueError("Choose what happens. Creature and item names use only letters, numbers and _.")
        rules.append(dict(id=clean(row.get("id"), 20) or uuid.uuid4().hex[:8], enabled=bool(row.get("enabled")), trigger=trigger,
                          value=value, action=action,
                          amount=whole(row.get("amount"), 1, kind.limit(action), "Amount for " + kind.label(action, 1 if action != "xp" else 0))))
    return rules
