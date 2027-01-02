"""The Stream Events add-on, with the built-in game, the 7 Days to Die add-on and another game."""
import io, json, sys, threading, time, unittest, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_lite import Base, addons, engine, packages, shutil, store, tempfile, until

SOURCE = Path(__file__).resolve().parent.parent / "addons" / "stream-events"
GAME = ('{"id": "balls", "name": "Balls", "rewards": [{"id": "ball", "label": "Ball", "max": 50}, {"id": "chaos", "label": "Chaos", "max": 2, "danger": true}]}',
        "from addons import Failed\nclass Link:\n def __init__(self, folder): pass\n def status(self): return 'ok'\n def deliver(self, a, n, s):\n  with open(__file__ + '.txt', 'a') as out: out.write(f'{a} {n} {s}\\n')\n")


def bundle(folder=SOURCE):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for path in folder.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts: z.write(path, path.relative_to(folder).as_posix())
    return out.getvalue()


def other_game():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z: z.writestr("addon.json", GAME[0]); z.writestr("addon.py", GAME[1])
    return out.getvalue()


def mix(name, *parts, how="all", text="", **more):
    return dict(name=name, how=how, text=text, parts=[dict(action=a, amount=n) for a, n in parts], **more)


def group(word="!rescue", action="clear", need=3, **more):
    return dict(dict(enabled=True, command=word, action=action, amount=1, need=need, window=60, rest=300, where=""), **more)


class Events(Base):
    def setUp(self):
        super().setUp()
        self.assertEqual(packages.bring_in(self.e, addons.install(self.folder, bundle())), "Stream Events")
        self.x = self.e.extras.all["stream-events"][1]

    def act(self, do, **more): return self.e.extras.act("stream-events", dict(do=do, **more))
    def on(self, profile="seven"): self.e.update_settings({"profile": profile}); self.e.set_rewards(True)
    def waiting(self): return [(q["action"], q["amount"]) for q in self.e.queue]
    def shown(self): return [a["text"] for a in self.e.alerts if a["kind"] == "message"]
    def say(self, user, text="!rescue", platform="twitch"): self.e.on_platform(platform, "chat", user=user, name=user, handle=user, text=text)
    def both(self): self.e.update_settings(dict(platforms=dict(tiktok=True, twitch=True, youtube=True)))

    def made(self, *rows, profile="seven"):
        self.e.update_settings({"profile": profile}); self.act("mixes", rows=list(rows)); return [m["id"] for m in self.x.setup()["mixes"]]

    def test_makes_no_profile_and_shows_up_everywhere(self):
        self.assertEqual(len(self.e.settings["profiles"]), 2); self.assertEqual(self.e.settings["profile"], "general")
        self.assertEqual(self.e.state()["extras"][0]["id"], "stream-events"); self.assertIn(b"extraPage", self.e.extras.page("stream-events")); self.assertIsNone(self.e.extras.page("../x"))
        self.assertTrue(packages.check_folder(self.e).startswith("Nothing new")); self.assertEqual(len(self.e.settings["profiles"]), 2)
        with self.assertRaises(ValueError): self.e.act("profile_add", dict(name="x", kind="addon:stream-events"))

    def test_a_combo_sends_everything_for_each_gift(self):
        boss, = self.made(mix("Boss and horde", ("spawn:zombieDemolition", 1), ("spawn:random", 5), text="{name} sent in {what}!")); self.assertTrue(boss.startswith("mix:boss_and_horde_"))
        self.e.act("rules", dict(rows=[store.rule("gift", "Galaxy", boss, 1)])); self.assertEqual(self.e.settings["rules"], [])  # older versions would refuse it there
        self.assertEqual(self.e.overlay_state()["gift_menu"][0]["what"], "Boss and horde")
        self.gift("Galaxy", 1000); self.assertEqual((self.waiting(), self.shown()), ([], []))
        self.on(); self.gift("Galaxy", 1000, count=2); self.assertEqual(self.waiting(), [("spawn:zombieDemolition", 2), ("spawn:random", 10)]); self.assertEqual(self.shown(), ["Vi ewer sent in 2 x Demolisher, 10 x Random zombies!"])
        self.e.save_settings(); self.e.save_session(); again = engine.Engine(self.folder); self.assertEqual(again.kind().label(boss), "Boss and horde"); self.assertEqual(len(again.queue), 2)

    def test_a_combo_is_never_half_lost(self):
        boss, = self.made(mix("B", ("spawn:random", 1), ("xp", 5))); self.on(); self.e.settings["game"]["max_waiting"] = 10
        for _ in range(9): self.e.enqueue("xp", 1, "a")
        self.assertTrue(self.e.enqueue(boss, 1, "Ann")); self.assertEqual((len(self.e.queue), [q["action"] for q in self.e.saved]), (9, ["spawn:random", "xp"]))
        with self.assertRaises(ValueError): self.e.act("send", dict(action=boss, amount=1))
        self.e.set_rewards(False); self.e.settings["game"]["save_when_off"] = True; self.e.enqueue(boss, 1, "Bo"); self.assertEqual(len(self.e.saved), 4)

    def test_random_picks_take_turns(self):
        names = [f"spawn:z{n}" for n in range(4)]; boss, = self.made(mix("Boss", *[(n, 1) for n in names], how="one")); self.on()
        for _ in range(12): self.e.enqueue(boss, 1, "Ann")
        got = [a for a, _ in self.waiting()]
        for start in (0, 4, 8): self.assertEqual(sorted(got[start:start + 4]), names)
        self.assertTrue(all(a != b for a, b in zip(got, got[1:])))
        self.e.enqueue(boss, 3, "Ann"); self.assertEqual(len(self.e.queue), 15)

    def test_a_boss_the_game_doesnt_have_is_swapped(self):
        boss, = self.made(mix("Boss", ("spawn:zombieNope", 1), ("spawn:zombieAlsoNope", 1), ("spawn:zombieDemolition", 1), how="one")); self.go()
        self.x.draw = lambda key, parts: parts[0]
        for _ in range(2): self.e.enqueue(boss, 1, "Ann")
        self.assertTrue(until(lambda: list(self.world.entities.values()) == ["zombieDemolition"] * 2, 15)); self.assertEqual(self.e.saved, []); self.assertTrue(until(lambda: not self.e.queue))
        self.act("mixes", rows=[mix("Boss", ("spawn:zombieNope", 1), ("spawn:zombieAlsoNope", 1), how="one", id=boss)]); self.e.enqueue(boss, 1, "Bo")
        self.assertTrue(until(lambda: self.e.saved, 15)); self.assertEqual(len(self.e.saved), 1)  # nothing worked: kept, once

    def test_what_may_have_arrived_is_not_swapped(self):
        boss, = self.made(mix("Boss", ("spawn:a", 1), ("spawn:b", 1), how="one")); self.on(); self.e.enqueue(boss, 1, "Ann")
        self.e.settle(self.e.queue[0], 1, "Cut off.", True); self.assertEqual(self.e.queue, []); self.assertTrue(self.e.saved[0]["maybe"])

    def test_games_stay_apart(self):
        addons.install(self.folder, other_game()); self.e.act("profile_add", dict(name="Balls", kind="addon:balls")); balls = self.e.settings["profile"]
        mine, = self.made(mix("Mess", ("ball", 5), ("chaos", 1)), profile=balls); boss, = self.made(mix("Boss", ("spawn:random", 1)))
        self.assertIn(boss, self.e.actions()); self.assertNotIn(mine, self.e.actions())
        with self.assertRaises(ValueError): self.e.act("rules", dict(rows=[store.rule("gift", "Rose", mine, 1)]))
        with self.assertRaises(ValueError): self.act("mixes", rows=[mix("Wrong", ("ball", 1))])
        self.assertEqual(self.x.setup()["mixes"][0]["name"], "Boss")
        self.e.update_settings({"profile": balls}); self.assertNotIn(boss, self.e.actions())
        with self.assertRaises(ValueError): self.act("mixes", rows=[mix("Wrong", ("spawn:random", 1))])
        self.on(balls); threading.Thread(target=self.e.run_game, daemon=True).start(); self.assertFalse(self.e.enqueue(boss, 1, "Ann")); self.e.enqueue(mine, 1, "Ann")
        out = self.folder / "addons/balls/addon.py.txt"; self.assertTrue(until(lambda: out.exists() and len(out.read_text().splitlines()) == 2)); self.assertEqual(out.read_text(), "ball 5 Ann\nchaos 1 Ann\n"); self.assertEqual(self.world.log, [])
        self.e.act("profile_remove", dict(id=balls)); self.assertNotIn(balls, self.e.settings["extras"]["stream-events"])
        self.e.update_settings({"profile": "general"})
        with self.assertRaisesRegex(ValueError, "need a game"): self.act("mixes", rows=[mix("X", ("xp", 1))])

    def test_safe_time_holds_danger_back_then_lets_it_through(self):
        self.go(); self.e.enqueue("safetime", 600, "Ann"); self.assertTrue(until(lambda: self.x.safe_left("seven") > 0)); self.assertIn("Safe time: 600 seconds", self.shown())
        self.e.enqueue("spawn:zombieSteve", 1, "Bo"); self.e.enqueue("xp", 7, "Cy"); self.assertTrue(until(lambda: "givexp 171 7" in self.world.log)); time.sleep(.6)
        self.assertEqual(self.world.entities, {}); self.assertEqual(self.waiting(), [("spawn:zombieSteve", 1)]); self.assertFalse(self.e.hazards_paused); self.assertEqual(self.x.safe_left("general"), 0)
        self.act("end_safe"); self.assertTrue(until(lambda: self.world.entities)); self.assertIn("Safe time is over!", self.shown())
        self.assertEqual(self.e.kind().limit("safetime"), 600)

    def test_group_call_needs_different_viewers_on_one_platform(self):
        self.both(); self.e.update_settings({"profile": "seven"}); self.act("calls", rows=[group()])
        for who in "abc": self.say(who)
        self.assertEqual(self.e.queue, []); self.on()
        for who in "aab": self.say(who)
        self.say("c", platform="youtube"); self.say("d", platform="youtube"); self.assertEqual(self.e.queue, [])  # four people, but not on one platform
        self.assertIn("a called !rescue! 2 more needed on Twitch", self.shown())
        self.say("c"); self.assertEqual([(q["action"], q["sender"]) for q in self.e.queue], [("clear", "The chat")])
        for who in "xyz": self.say(who)
        self.assertEqual(len(self.e.queue), 1)  # resting
        self.say("e", platform="youtube"); self.assertEqual(len(self.e.queue), 2)  # YouTube has its own count and its own rest

    def test_group_call_runs_out_of_time_and_can_be_for_one_platform(self):
        self.both(); self.act("calls", rows=[group(action="@message", text="Saved by {count}!", need=2, where="twitch")]); row = self.x.setup()["calls"][0]
        self.say("a"); key = (row["id"], "twitch"); self.x.groups[key]["twitch:a"] = (time.monotonic() - 61, "a"); self.say("b"); self.assertNotIn("Saved by 2!", self.shown())
        self.say("a", platform="youtube"); self.say("c", platform="youtube"); self.assertNotIn("Saved by 2!", self.shown()); self.assertEqual(list(self.x.groups), [key])
        self.say("c"); self.assertIn("Saved by 2!", self.shown()); self.x.groups[key] = {"z": (time.monotonic() - 61, "z")}; self.x.tick(); self.assertEqual(self.x.groups, {})

    def test_group_call_can_set_off_a_combo(self):
        help_, = self.made(mix("Rescue", ("clear", 1), ("safetime", 60))); self.act("calls", rows=[group(action=help_, need=2)]); self.e.update_settings(dict(platforms=dict(twitch=True))); self.on()
        self.say("a"); self.say("b"); self.assertEqual(self.waiting(), [("clear", 1), ("safetime", 60)])
        with self.assertRaisesRegex(ValueError, "still used by !rescue"): self.act("mixes", rows=[])

    def test_says_what_is_wrong(self):
        self.e.update_settings({"profile": "seven"}); boss, = self.made(mix("Boss", ("xp", 5)))
        for rows, text in (([mix("", ("xp", 1))], "name"), ([mix("A", ("xp", 1)), mix("a", ("xp", 1))], "Two of them"), ([mix("A")], "1 to 12"), ([mix("A", ("xp", 0))], "whole number"), ([mix("A", (boss, 1))], "Choose what"), ([mix("A", ("@message", 1))], "Choose what"), ("x", "50")):
            with self.subTest(text), self.assertRaisesRegex(ValueError, text): self.act("mixes", rows=rows)
        for rows, text in (([group(need=1)], "How many viewers"), ([group("two words")], "one word"), ([group(), group()], "twice"), ([group("!points")], "already one of your chat commands"), ([group(action="nope")], "Choose what")):
            with self.subTest(text), self.assertRaisesRegex(ValueError, text): self.act("calls", rows=rows)
        self.assertEqual(self.x.setup(), dict(mixes=[dict(mix("Boss", ("xp", 5)), id=boss)], calls=[]))
        self.e.act("rules", dict(rows=[store.rule("gift", "Rose", boss, 1)]))
        with self.assertRaisesRegex(ValueError, "still used by Rose"): self.act("mixes", rows=[])

    def test_history_keeps_platforms_apart(self):
        self.both(); self.gift("Rose", 1, count=5); self.gift("Galaxy", 1000, who="u2"); self.gift("Rose", 1, count=5, end=False); self.gift("Rose", 1, key="k"); self.gift("Rose", 1, key="k")
        self.e.on_platform("twitch", "bits", user="t", name="Tia", count=300); self.e.on_platform("twitch", "giftsub", user="t", name="Tia", count=2, tier="1000"); self.e.on_platform("twitch", "raid", user="r", name="R", count=50)
        self.e.on_platform("youtube", "superchat", user="y", name="Yo", amount="$5.00", level=3)
        h = self.act("history", stream=""); tiktok, twitch, youtube = h["totals"]
        self.assertEqual((tiktok["count"], tiktok["coins"], tiktok["people"]), (7, 1006, 2)); self.assertEqual(tiktok["gifts"][0], dict(gift="Galaxy", count=1, coins=1000))
        self.assertEqual((twitch["coins"], twitch["top"]), (None, [dict(name="Tia", text="300 x Bits, 2 x Gifted sub")])); self.assertEqual(youtube["top"], [dict(name="Yo", text="1 x Super Chat")]); self.assertEqual(h["last"][0]["amount"], "$5.00")
        self.e.update_settings(dict(platforms=dict(twitch=False, youtube=False))); self.assertEqual([t["platform"] for t in self.act("history", stream="all")["totals"]], ["tiktok"]); self.assertEqual({r["platform"] for r in self.act("rows", stream="all")["rows"]}, {"tiktok"})

    def test_history_has_one_list_for_each_stream(self):
        self.gift(); self.e.save_session(); again = engine.Engine(self.folder); x = again.extras.all["stream-events"][1]; self.assertEqual(x.file, self.x.file)  # a restart goes on in the same list
        self.e.act("new_stream", {}); self.assertEqual(len(self.act("history", stream="")["streams"]), 1); self.gift(); self.assertEqual(len(self.x.streams()), 2)
        self.assertEqual(self.act("history", stream="")["totals"][0]["count"], 1); self.assertEqual(self.act("history", stream="all")["totals"][0]["count"], 2)
        with self.x.file.open("a") as out: out.write('{"at": 1, "pla\n[]\n')
        self.gift(); self.assertEqual(self.act("history", stream="")["totals"][0]["count"], 2)
        self.act("forget", stream="../settings"); self.assertEqual(len(self.x.streams()), 2); self.act("forget", stream=self.x.file.stem); self.assertEqual(len(self.x.streams()), 1); self.gift(); self.assertEqual(len(self.x.streams()), 2)
        self.act("options", history=False, shoutout=False); self.gift(); self.assertEqual(self.act("history", stream="")["totals"][0]["count"], 1)

    def test_shoutout_when_someone_is_overtaken(self):
        self.gift(coins=5); self.gift(coins=50, who="u2"); self.assertEqual(self.shown(), []); self.act("options", history=True, shoutout=True)
        self.gift(coins=500); self.assertEqual(self.shown(), ["Vi ewer is the new top supporter!"]); self.gift(coins=900, who="u2"); self.assertEqual(len(self.shown()), 1)

    def test_taking_it_out_loses_nothing_else(self):
        boss, = self.made(mix("Boss", ("xp", 5))); rows = [store.rule("gift", "Rose", boss, 1), store.rule("coins", 5, "xp", 1)]; self.e.act("rules", dict(rows=rows)); self.e.save_session()
        shutil.move(self.folder / "addons/stream-events", self.folder / "gone"); packages.check_folder(self.e); self.assertEqual(self.e.state()["extras"], [])
        self.e.act("rules", dict(rows=self.e.shown_rules())); self.assertEqual(len(self.e.shown_rules()), 2); self.on(); self.gift(); self.gift("Other", 9); self.assertEqual(self.waiting(), [("xp", 1)]); self.e.set_rewards(False)
        shutil.move(self.folder / "gone", self.folder / "addons/stream-events"); packages.check_folder(self.e); self.on(); self.gift(); self.assertEqual(self.waiting()[-1], ("xp", 5))

    def test_a_mistake_in_it_never_stops_the_stream(self):
        for name in ("gift", "command", "state", "wrap", "tick", "started"): setattr(self.x, name, lambda *a: 1 / 0)
        self.e.update_settings(dict(platforms=dict(twitch=True))); self.rules(("gift", "Rose", "xp", 5)); self.on(); self.gift(); self.say("a", "!points"); self.assertEqual(self.waiting(), [("xp", 5)]); self.assertEqual(self.e.state()["extras"], [])
        (self.folder / "addons/stream-events/addon.py").write_text("1 / 0"); again = engine.Engine(self.folder); self.assertIn("couldn't be started", again.state()["addons"][0]["problem"])

    def test_packages_take_combos_along(self):
        boss, = self.made(mix("Boss", ("xp", 5))); self.act("calls", rows=[group(action=boss)]); self.e.act("rules", dict(rows=[store.rule("gift", "Rose", boss, 1)])); self.gift()
        info, design, inside = packages.read(packages.make(self.e)[1]); self.assertNotIn("Vi ewer", json.dumps(info)); self.assertNotIn("needs", info)
        folder = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, folder, True); new = engine.Engine(folder); new.settings["profiles"].append(dict(store.SEVEN)); new.settings["overlay"]["seven"] = store.overlay_choices()
        with self.assertRaisesRegex(ValueError, "needs the add-on Stream Events"): packages.add(new, info, design, inside)
        self.assertEqual(len(new.settings["profiles"]), 2); packages.bring_in(new, addons.install(folder, bundle())); packages.add(new, info, design, inside)
        self.assertEqual(new.rules()[0]["action"], boss); self.assertEqual(new.extras.all["stream-events"][1].setup()["calls"][0]["command"], "!rescue"); self.assertIn(boss, new.actions())
        broken = json.loads(json.dumps(info)); broken["extras"]["stream-events"]["setup"]["mixes"][0]["parts"] = [dict(action="ball", amount=1)]; before = json.dumps(new.settings, sort_keys=True)
        with self.assertRaises(ValueError): packages.add(new, broken, design, inside)
        self.assertEqual(json.dumps(new.settings, sort_keys=True), before)

    def test_a_second_profile_for_the_same_game_has_its_own(self):
        boss, = self.made(mix("Boss", ("xp", 5))); self.e.act("rules", dict(rows=[store.rule("gift", "Rose", boss, 1)])); self.e.act("profile_add", dict(name="Second", kind="seven"))
        self.assertEqual(self.e.rules()[0]["action"], boss); self.act("mixes", rows=[mix("Changed", ("xp", 9), id=boss)]); self.e.update_settings({"profile": "seven"}); self.assertEqual(self.x.setup()["mixes"][0]["name"], "Boss")

    def test_works_with_seven_days_plus(self):
        addons.install(self.folder, bundle(SOURCE.parent / "seven-days-plus")); rescue, = self.made(mix("Rescue", ("heal:cure", 1), ("event:fog", 1))); self.on(); self.e.enqueue(rescue, 1, "Ann"); self.assertEqual(self.waiting(), [("heal:cure", 1), ("event:fog", 1)])
        self.e.set_rewards(False); (self.folder / "addons/seven-days-plus/addon.json").unlink(); self.act("mixes", rows=self.x.setup()["mixes"]); self.assertEqual(len(self.x.setup()["mixes"][0]["parts"]), 2)

    def test_nothing_private_or_from_other_mods(self):
        for path in SOURCE.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                text = path.read_text(encoding="utf-8").lower().replace("usarm16a2/stream-hq-lite", "")
                for word in ("a777", "avarice", "hollow", "dsd", "mcbeth", "usarm", "greg", "josh"): self.assertNotIn(word, text, path)


del Base
if __name__ == "__main__":
    unittest.main()
