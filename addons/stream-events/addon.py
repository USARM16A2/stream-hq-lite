"""Stream Events: a gift history for every platform, and combos, random picks, safe time and group calls for any game.

Nothing crosses over. What is made in a game's profile belongs to that profile and only uses that game's rewards. Gifts and
group calls are counted for each platform by itself.
"""
import json
import logging
import random
import re
import time
import uuid

import engine as app
import platforms

SAFE = "safetime"
MOST = 20  # times one gift can set off a combo
SHOUT_EVERY = 300  # seconds between shoutouts on one platform


class Game:
    """The game's own link, which also knows safe time."""
    def __init__(self, game, extra):
        self._game, self._extra = game, extra

    def __getattr__(self, name):
        return getattr(self._game, name)

    def deliver(self, action, amount, sender=""):
        if action == SAFE:
            self._extra.start_safe(amount)
            return amount
        return self._game.deliver(action, amount, sender)


class Kind:
    """What the profile's game can do, plus this profile's combos and safe time."""
    def __init__(self, base, extra, profile, mixes):
        self._base, self._extra, self._profile = base, extra, profile
        self._mixes = {m["id"]: m for m in mixes}
        self.actions = {**base.actions, **{i: ("Random: " if m["how"] == "one" else "Combo: ") + m["name"] for i, m in self._mixes.items()}, SAFE: "Safe time (seconds)"}

    def __getattr__(self, name):
        return getattr(self._base, name)

    def parts(self, mix):
        return [p for p in mix["parts"] if p["action"] == SAFE or self._base.valid(p["action"])]

    def valid(self, action):
        return bool(self.parts(self._mixes[action])) if action in self._mixes else action == SAFE or not app.extra_action(action) and self._base.valid(action)

    def label(self, action, amount=1):
        if action == SAFE:
            return f"{amount} seconds of safe time"
        if app.extra_action(action):
            name = self._mixes[action]["name"] if action in self._mixes else "A combo that was removed"
            return f"{amount} x {name}" if amount > 1 else name
        return self._base.label(action, amount)

    def limit(self, action):
        return 600 if action == SAFE else MOST if app.extra_action(action) else self._base.limit(action)

    def danger(self, action):
        return not app.extra_action(action) and self._base.danger(action)

    def open(self, config):
        return Game(self._base.open(config), self._extra)

    def holding(self):
        return self._extra.safe_left(self._profile) > 0

    def split(self, action, amount):
        """The game's own rewards that one reward stands for."""
        if action not in self._mixes:
            return [dict(action=action, amount=amount)]
        mix, times = self._mixes[action], min(amount, MOST)
        parts = self.parts(mix)
        if mix["how"] == "all":
            return [dict(action=p["action"], amount=p["amount"] * times) for p in parts]
        rows = []
        for _ in range(times):
            pick = self._extra.draw((self._profile, action), parts)
            others = [[p["action"], p["amount"]] for p in parts if p is not pick]  # for when the game doesn't have it
            random.shuffle(others)
            rows.append(dict(action=pick["action"], amount=pick["amount"], others=others))
        return rows


class Extra:
    def __init__(self, engine, folder, store):
        self.engine, self.store = engine, store
        self.place = engine.folder / "gift history"  # not in the add-on's folder, which is replaced by a new version
        self.decks, self.groups, self.rested = {}, {}, {}
        self.safe_until, self.safe_profile = 0, None
        self.shouted = {}  # platform: when
        self.open_stream()

    # ---------- what the app asks for ----------
    def setup(self, profile=None):
        return {"mixes": [], "calls": []} | self.store.get(profile or self.engine.settings["profile"])

    def options(self):
        return {"history": True, "shoutout": False} | self.store.get()

    def wrap(self, kind, profile):
        return Kind(kind, self, profile, self.setup(profile)["mixes"])

    def state(self):
        now = time.monotonic()
        return dict(self.setup(), **self.options(), game=self.engine.game() is not None, safe=int(self.safe_left(self.engine.settings["profile"])),
                    gifts=self.changes, now=self.file.stem if self.file else "",
                    open=[dict(id=i, platform=p, joined=len(g), left=int(max(0, min(t for t, _ in g.values()) + self.window(i) - now)))
                          for (i, p), g in self.groups.items() if g])

    def act(self, body):
        do = body.get("do")
        if do in ("history", "rows"):  # reading old files must not hold up a live
            return self.history(str(body.get("stream", "")), do == "rows")
        with self.engine.lock:
            if do == "options":
                self.store.set({k: body.get(k) is True for k in ("history", "shoutout")})
            elif do in ("mixes", "calls"):
                mine = self.setup()
                mine[do] = body.get("rows")
                mine = self.tidy(mine, self.engine.settings["profile"])
                if do == "mixes":
                    self.still_used(mine)
                self.store.set(mine, self.engine.settings["profile"])
            elif do == "forget":
                self.forget(str(body.get("stream", "")))
            elif do == "end_safe":
                self.safe_until = min(self.safe_until, time.monotonic())
                self.tick()
            else:
                raise ValueError("Unknown button.")

    # ---------- checking ----------
    def tidy(self, setup, profile):
        if not isinstance(setup, dict):
            raise ValueError("That isn't a list of events.")
        base, had = self.engine.game(profile), self.setup(profile)
        kept = {p["action"] for m in had["mixes"] for p in m["parts"]}  # stays when the game's add-on is gone for a while
        mixes, calls = [], []
        rows = setup.get("mixes") or []
        if not isinstance(rows, list) or len(rows) > 50:
            raise ValueError("50 combos is the most for one profile.")
        for row in rows:
            name = app.clean(row.get("name"), 40)
            if not name:
                raise ValueError("Give each combo a name.")
            if any(m["name"].casefold() == name.casefold() for m in mixes):
                raise ValueError(f"Two of them are called {name}. Give one another name.")
            parts = row.get("parts")
            if not isinstance(parts, list) or not 1 <= len(parts) <= 12:
                raise ValueError(f"{name} needs 1 to 12 rewards.")
            if base is None and not all(p.get("action") in kept for p in parts):
                raise ValueError("Combos need a game. Switch to your game's profile first.")
            done = []
            for part in parts:
                action = str(part.get("action", ""))
                if action != SAFE and action not in kept and (app.extra_action(action) or not base.valid(action)):
                    raise ValueError(f"Choose what happens in {name}. Creature and item names use only letters, numbers and _.")
                most = 600 if action == SAFE else base.limit(action) if base and base.valid(action) else 100_000
                done.append(dict(action=action, amount=app.whole(part.get("amount"), 1, most, f"An amount in {name}")))
            identity = str(row.get("id") or "")
            if not re.fullmatch(r"mix:[a-z0-9_]{1,60}", identity) or any(m["id"] == identity for m in mixes):
                identity = "mix:" + (re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")[:30] + "_" + uuid.uuid4().hex[:4]).lstrip("_")
            mixes.append(dict(id=identity, name=name, how="one" if row.get("how") == "one" else "all", text=app.clean(row.get("text"), 120), parts=done))
        rows = setup.get("calls") or []
        if not isinstance(rows, list) or len(rows) > 20:
            raise ValueError("20 group calls is the most for one profile.")
        kind = Kind(base, self, profile, mixes) if base else None
        taken = [c["command"] for c in self.engine.settings["commands"] if c["profile"] in ("", profile)]
        kept = {c["action"] for c in had["calls"] if base}
        for row in rows:
            word = "!" + app.clean(row.get("command"), 30).casefold().lstrip("!")
            if not re.fullmatch(r"![^\s!]{1,29}", word):
                raise ValueError("Type each command as one word, such as !rescue.")
            if word in [c["command"] for c in calls]:
                raise ValueError(f"{word} is in the list twice.")
            if word in taken:
                raise ValueError(f"{word} is already one of your chat commands. Use another word.")
            calls.append(dict(id=app.clean(row.get("id"), 20) or uuid.uuid4().hex[:8], enabled=bool(row.get("enabled")), command=word,
                              where=row.get("where") if row.get("where") in platforms.NAMES else "",
                              need=app.whole(row.get("need"), 2, 500, "How many viewers"), window=app.whole(row.get("window"), 10, 600, "Seconds to join"),
                              rest=app.whole(row.get("rest"), 0, 7200, "Seconds before it works again"), **app.check_action(row, kind, kept)))
        return dict(mixes=mixes, calls=calls)

    def still_used(self, mine):
        """A combo that a gift or command still sets off can't be removed by accident."""
        e, left = self.engine, {m["id"] for m in mine["mixes"]}
        for mix in self.setup()["mixes"]:
            if mix["id"] not in left:
                rule = next((r for r in e.rules() if r["action"] == mix["id"]), None)
                where = next((c["command"] for c in e.commands() + mine["calls"] if c["action"] == mix["id"]), None) or rule and platforms.title(rule["trigger"], rule["value"], e.settings)
                if where:
                    raise ValueError(f"{mix['name']} is still used by {where}. Change that first. Nothing was changed.")

    # ---------- combos and random picks ----------
    def draw(self, key, parts):
        """Like a deck of cards: nothing comes twice until everything has had its turn."""
        deck, last = self.decks.get(key, ([], None))
        known = [(p["action"], p["amount"]) for p in parts]
        deck = [c for c in deck if c in known]
        if not deck:
            deck = list(known)
            random.shuffle(deck)
            if len(deck) > 1 and deck[-1] == last:
                deck[0], deck[-1] = deck[-1], deck[0]
        card = deck.pop()
        self.decks[key] = (deck, card)
        return parts[known.index(card)]

    def started(self, action, sender, items):
        mix = next((m for m in self.setup()["mixes"] if m["id"] == action), None)
        if mix and mix["text"]:
            kind = self.engine.kind()
            what = ", ".join(kind.label(i["action"], i["amount"]) for i in items[:3]) + (" and more" if len(items) > 3 else "")
            self.say(mix["text"], name=sender, what=what, combo=mix["name"])

    def say(self, text, **values):
        self.engine.show("message", re.sub(r"\{(\w+)\}", lambda m: str(values.get(m[1], m[0])), text))

    # ---------- safe time ----------
    def safe_left(self, profile):
        return max(0, self.safe_until - time.monotonic()) if profile == self.safe_profile else 0

    def start_safe(self, seconds):
        with self.engine.lock:
            profile = self.engine.settings["profile"]
            self.safe_until = time.monotonic() + min(600, self.safe_left(profile) + seconds)
            self.safe_profile = profile
            self.engine.log("system", f"Safe time for {int(self.safe_left(profile) + .5)} seconds. Dangerous rewards wait.")
            self.say(f"Safe time: {int(self.safe_left(profile) + .5)} seconds")

    def uses(self, profile):
        """The game's own rewards in this profile's combos, so a package can say which add-on it needs."""
        return [p["action"] for m in self.setup(profile)["mixes"] for p in m["parts"] if p["action"] != SAFE]

    def tick(self):
        now = time.monotonic()
        if self.safe_profile and now >= self.safe_until:
            if self.safe_profile == self.engine.settings["profile"]:
                self.engine.log("system", "Safe time is over.")
                self.say("Safe time is over!")
            self.safe_profile = None
        for key, group in list(self.groups.items()):
            self.groups[key] = {u: row for u, row in group.items() if now - row[0] <= self.window(key[0])}
            if not self.groups[key]:
                del self.groups[key]
        if self.engine.session["id"] != self.stream:
            self.open_stream()

    # ---------- group calls ----------
    def window(self, identity):
        return next((c["window"] for c in self.setup()["calls"] if c["id"] == identity), 0)

    def command(self, platform, user, name, word):
        e = self.engine
        row = next((c for c in self.setup()["calls"] if c["enabled"] and c["command"] == word), None)
        if not row:
            return False
        if not user or row["where"] not in ("", platform) or row["action"] != app.MESSAGE and not e.rewards_on:
            return True
        now, key = time.monotonic(), (row["id"], platform)  # each platform has its own count and its own wait
        if now - self.rested.get(key, -1e9) < row["rest"]:
            return True
        group = {u: r for u, r in self.groups.get(key, {}).items() if now - r[0] <= row["window"]}
        if user in group:
            return True
        group[user] = (now, name)
        self.groups[key] = group
        e.log("command", f"joined {word} ({len(group)} of {row['need']})", name, platform=platform)
        if len(group) < row["need"]:
            if len(group) == 1:
                more, where = row["need"] - 1, platforms.NAMES[platform]
                self.say(f"{name} called {word}! {more} more needed" + (f" on {where}" if len(platforms.chosen(e.settings)) > 1 else ""))
            return True
        del self.groups[key]
        if e.give(row, "The chat", count=row["need"]):
            self.rested[key] = now
            if row["action"] != app.MESSAGE:
                self.say(f"{word} worked!")
        return True

    # ---------- gift history ----------
    def streams(self):
        return sorted((p for p in self.place.glob("*.jsonl")), key=lambda p: p.name, reverse=True) if self.place.is_dir() else []

    @staticmethod
    def read(path):
        rows = []
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                row = json.loads(line)
                row["count"], row["worth"] = int(row["count"]), int(row["worth"])
                if all(isinstance(row[k], str) for k in ("platform", "user", "name", "gift", "amount")) and isinstance(row["at"], (int, float)):
                    rows.append(row)
            except (ValueError, KeyError, TypeError):  # the PC went off in the middle of a line
                continue
        return rows

    def open_stream(self):
        """The file of the stream that is on now. It gets made with its first gift."""
        self.stream = self.engine.session["id"]
        self.file = next((p for p in self.streams() if p.stem.endswith(" " + self.stream[:8])), None)
        self.totals, self.leader, self.changes = {}, {}, uuid.uuid4().hex[:6] + ":0"
        for row in self.read(self.file) if self.file else []:
            self.add(row)

    def add(self, row):
        """Adds to this stream's totals. Returns True when someone else is the platform's top supporter now."""
        key, platform = (row["platform"], row["user"]), row["platform"]
        self.totals[key] = self.totals.get(key, 0) + row["worth"]
        before = self.leader.get(platform)
        if before is None or self.totals[key] > self.totals[before]:
            self.leader[platform] = key
        return before is not None and self.leader[platform] != before

    def gift(self, row):
        if self.engine.session["id"] != self.stream:
            self.open_stream()
        row = dict(at=round(time.time()), **row)
        overtook, options, platform = self.add(row), self.options(), row["platform"]
        if options["history"]:
            try:
                if self.file is None:
                    self.place.mkdir(parents=True, exist_ok=True)
                    self.file = self.place / f"{time.strftime('%Y-%m-%d %H%M%S')} {self.stream[:8]}.jsonl"
                with self.file.open("a", encoding="utf-8") as out:
                    out.write(json.dumps(row, ensure_ascii=False) + "\n")
                head, _, n = self.changes.partition(":")
                self.changes = f"{head}:{int(n) + 1}"
            except OSError:
                logging.exception("Gift history")
        if overtook and options["shoutout"] and time.monotonic() - self.shouted.get(platform, -1e9) >= SHOUT_EVERY:
            self.shouted[platform] = time.monotonic()
            self.say(f"{row['name']} is the new top supporter!")

    def pick(self, stream):
        """The files someone asked for: one stream, all of them, or the one that is on now."""
        files = self.streams()
        return files if stream == "all" else [p for p in files if p.stem == stream] if stream else [self.file] if self.file and self.file.exists() else []

    def history(self, stream, everything):
        shown = platforms.chosen(self.engine.settings)
        rows = [r for p in sorted(self.pick(stream), key=lambda p: p.name) for r in self.read(p) if r["platform"] in shown]
        if everything:
            return dict(rows=rows)
        totals = []
        for platform in shown:  # never added up: a coin, a Bit and a Super Chat aren't the same thing
            mine, gifts, people = [r for r in rows if r["platform"] == platform], {}, {}
            for r in mine:
                g = gifts.setdefault(r["gift"], dict(gift=r["gift"], count=0, coins=0))
                g["count"], g["coins"] = g["count"] + r["count"], g["coins"] + r["worth"]
                who = people.setdefault(r["user"], dict(name="", worth=0, parts={}))
                who["name"], who["worth"] = r["name"], who["worth"] + r["worth"]
                unit = "coins" if platform == "tiktok" else r["gift"]
                who["parts"][unit] = who["parts"].get(unit, 0) + (r["worth"] if platform == "tiktok" else r["count"])
            totals.append(dict(platform=platform, count=sum(r["count"] for r in mine), coins=sum(r["worth"] for r in mine) if platform == "tiktok" else None,
                               people=len(people), gifts=sorted(gifts.values(), key=lambda g: (-g["coins"], g["gift"]))[:100],
                               top=[dict(name=w["name"], text=", ".join(f"{n:,} x {u}" if u != "coins" else f"{n:,} coin{'' if n == 1 else 's'}" for u, n in w["parts"].items()))
                                    for w in sorted(people.values(), key=lambda w: -w["worth"])[:20]]))
        return dict(totals=totals, last=rows[:-61:-1], streams=[dict(id=p.stem, now=p == self.file) for p in self.streams()])

    def forget(self, stream):
        for path in self.pick(stream or "-"):
            path.unlink(missing_ok=True)
        if self.file and not self.file.exists():
            self.open_stream()
