"""The 7 Days to Die Plus add-on, against a pretend game that answers like the mod in addons/seven-days-plus/source."""
import base64, io, json, os, sys, threading, time, unittest, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_lite import Base, addons, engine, packages, shutil, store, tempfile, until

SOURCE = Path(__file__).resolve().parent.parent / "addons" / "seven-days-plus"


def bundle():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for path in SOURCE.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts: z.write(path, path.relative_to(SOURCE).as_posix())
    return out.getvalue()


class Plus(Base):
    def setUp(self):
        super().setUp()
        self.mod, self.busy, self.sent = True, False, []
        plain = self.world.run

        def run(command):
            words = command.split(" ")
            if command == "help hqplus":
                return "*** Command(s): hqplus ***\nUsed by Stream HQ Lite.\n" if self.mod else 'No command or topic found by "hqplus"\n'
            if words[0] != "hqplus":
                return plain(command)
            if words[1] == "hello":
                return "OK 1.0.0\n"
            name = words[-1] + "=" * (-len(words[-1]) % 4)
            self.sent.append((" ".join(words[1:-1]), "" if words[-1] == "-" else base64.urlsafe_b64decode(name).decode()))
            if words[1] == "spawn":
                return plain(f"spawnentity 171 {words[2]} 1")
            return "WAIT Dance-off is already running.\n" if self.busy else "OK Done\n"
        self.world.run = run
        addons.install(self.folder, bundle())

    def plain_spawns(self):
        return [c for c in self.world.log if c.startswith("spawnentity 0")]

    def test_joins_the_profile_that_is_there(self):
        self.e.act("profile_add", dict(name="x", kind="addon:seven-days-plus"))
        self.assertEqual((self.e.settings["profile"], len(self.e.settings["profiles"])), ("seven", 2))
        self.e.act("rules", dict(rows=[store.rule("gift", "Rose", "spawn:zombieSteve", 2), store.rule("follow", "", "effect:slow", 2), store.rule("share", "", "@message", 1) | {"text": "hi"}]))
        self.assertEqual([r["action"] for r in self.e.settings["rules"]], ["spawn:zombieSteve"])  # what older versions read
        self.go(); self.gift(); self.e.on_event("follow", dict(userId="f", nickname='A"; kill \u00e9'))
        self.assertTrue(until(lambda: len(self.sent) == 3))
        self.assertEqual(sorted(self.sent), [("effect slow 60", 'A"; kill \u00e9'), ("spawn zombieSteve", "Vi ewer"), ("spawn zombieSteve", "Vi ewer")])
        self.assertEqual(self.plain_spawns(), []); self.assertIn("Game mod 1.0.0", self.e.game_status["text"]); self.assertTrue(until(lambda: self.e.creatures))
        self.world.spot = False; self.gift(); self.assertTrue(until(lambda: "No open ground" in self.e.game_status["text"])); self.assertEqual(len(self.e.queue), 1)
        self.e.act("send", dict(action="heal:cure", amount=1)); self.assertTrue(until(lambda: ("heal cure", "You") in self.sent))  # spawns wait, heals don't

    def test_brings_the_game_into_a_new_setup(self):
        folder = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, folder, True); new = engine.Engine(folder)
        addons.install(folder, bundle()); new.act("profile_add", dict(name="x", kind="addon:seven-days-plus"))
        self.assertEqual([p["name"] for p in new.settings["profiles"]], ["General", "7 Days to Die"]); self.assertEqual(new.settings["profile"], "seven")
        self.assertEqual(len(new.shown_rules()), 11); self.assertEqual(len(new.starters()), 1); self.assertTrue(new.overlay_state()["gift_menu"]); self.assertEqual(new.state()["kind"], "seven")
        new.act("rules", dict(rows=[store.rule("gift", "Rose", "xp", 5)])); new.act("profile_remove", dict(id="seven")); new.act("profile_add", dict(name="x", kind="addon:seven-days-plus"))
        self.assertEqual([r["amount"] for r in new.rules()], [5]); self.assertEqual(engine.Engine(folder).settings["profile"], "seven")

    def test_without_the_mod_the_built_in_rewards_still_work(self):
        self.mod = False; self.go()
        self.e.act("send", dict(action="spawn:zombieSteve", amount=1)); self.e.act("send", dict(action="effect:slow", amount=1))
        self.assertTrue(until(lambda: self.plain_spawns() and any("isn't installed" in e["text"] and e["kind"] == "problem" for e in self.e.events)))
        self.assertEqual(self.sent, [])

    def test_a_missing_add_on_loses_nothing(self):
        self.e.settings["profile"] = "seven"; self.e.act("rules", dict(rows=[store.rule("gift", "Rose", "effect:slow", 1), store.rule("coins", 5, "spawn:random", 1)]))
        self.e.set_rewards(True); self.gift(); self.assertEqual(len(self.e.queue), 1); self.e.set_rewards(False); self.e.save_session()
        (self.folder / "addons/seven-days-plus/addon.json").rename(self.folder / "gone.json")
        self.assertEqual([r["action"] for r in self.e.shown_rules()], ["spawn:random", "effect:slow"])
        self.e.act("rules", dict(rows=self.e.shown_rules()))  # saving something else keeps it
        self.assertEqual(len(self.e.shown_rules()), 2)
        with self.assertRaises(ValueError): self.e.act("rules", dict(rows=[store.rule("gift", "Rose", "effect:fast", 1)]))
        self.assertEqual([m["what"] for m in self.e.overlay_state()["gift_menu"]], ["Random zombies"])
        self.go(); self.gift(coins=1); self.e.act("send", dict(action="spawn:zombieSteve", amount=1))
        self.assertTrue(until(self.plain_spawns)); self.assertEqual([q["action"] for q in self.e.queue], ["effect:slow"])
        (self.folder / "gone.json").rename(self.folder / "addons/seven-days-plus/addon.json")
        self.assertTrue(until(lambda: ("effect slow 30", "Vi ewer") in self.sent))

    def test_a_big_amount_can_still_be_saved_without_its_add_on(self):
        place = self.folder / "addons/seven-days-plus/addon.json"; info = json.loads(place.read_text())
        info["rewards"].append(dict(id="big", label="Big", max=5000)); place.write_text(json.dumps(info))
        self.e.settings["profile"] = "seven"; self.e.act("rules", dict(rows=[store.rule("gift", "Rose", "big", 5000)])); place.unlink()
        self.e.act("rules", dict(rows=self.e.rules())); self.assertEqual(self.e.rules()[0]["amount"], 5000)

    def test_a_broken_add_on_leaves_the_built_in_link(self):
        (self.folder / "addons/seven-days-plus/addon.py").write_text("def x(")
        self.go(); self.e.act("send", dict(action="spawn:zombieSteve", amount=1))
        self.assertTrue(until(self.plain_spawns)); self.assertIn("has a problem", self.e.game_status["text"])

    def test_a_busy_event_waits_then_gives_up(self):
        kind = addons.extending(self.folder, "seven"); module = kind.module(); link = module.Link(kind.folder, self.e.settings["game"]); link.status()
        self.busy = True
        with self.assertRaises(addons.Hold): link.deliver("event:dance_off", 1, "x")
        with self.assertRaises(addons.Hold): link.deliver("event:dance_off", 1, "x")
        link.busy[1] -= 100
        with self.assertRaises(addons.Failed): link.deliver("event:dance_off", 1, "x")
        self.busy = False; self.assertEqual(link.deliver("event:supply_drop", 2, "x"), 2)

    def test_works_as_its_own_profile_too(self):  # what 1.7.3 and older do with it: Link(folder), rewards from addon.json only
        self.e.save_settings(); addon = addons.load(self.folder, "seven-days-plus"); game = addon.open({})
        self.assertIn("Game mod", addon.ready(game)); self.assertEqual(game.deliver("spawn:zombieSteve", 1, "Ann"), 1); self.assertEqual(self.sent[-1], ("spawn zombieSteve", "Ann"))
        self.assertTrue(set(engine.game7d.ACTIONS) <= set(addon.actions))

    def test_packages_say_what_they_need(self):
        self.e.settings["profile"] = "seven"; self.e.act("rules", dict(rows=[store.rule("gift", "Rose", "effect:slow", 1)]))
        info, design, inside = packages.read(packages.make(self.e)[1]); self.assertEqual(info["needs"], "7 Days to Die Plus")
        self.assertEqual(packages.add(self.e, info, design, inside), "7 Days to Die 2"); self.assertEqual(self.e.rules()[0]["action"], "effect:slow")
        (self.folder / "addons/seven-days-plus/addon.json").unlink(); before = json.dumps(self.e.settings, sort_keys=True)
        with self.assertRaisesRegex(ValueError, "needs the add-on 7 Days to Die Plus"): packages.add(self.e, info, design, inside)
        self.assertEqual(json.dumps(self.e.settings, sort_keys=True), before)

    # ---------- friends who join this world ----------
    def friends_file(self):
        path = self.folder / "7 Days Plus/friends.txt"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else None

    def asks(self, *rows):
        path = self.folder / "7 Days Plus/friends-status.txt"; path.parent.mkdir(exist_ok=True)
        path.write_text("mod\t1.2.0\n" + "".join("\t".join(map(str, r)) + "\n" for r in rows), encoding="utf-8"); return path

    def test_friends_are_off_until_switched_on_and_allowed(self):
        self.assertIsNone(self.friends_file()); self.assertEqual(self.e.state()["friends"]["people"], [])
        self.e.update_settings(dict(game=dict(max_alive=30))); self.assertIsNone(self.friends_file())  # nothing for people who don't use it
        self.e.update_settings(dict(friends=dict(on=True, block="zombieDemolition, animalDireWolf")))
        lines = self.friends_file(); self.assertEqual(lines[:5], ["on=1", "paused=0", "world_max=30", "max_alive=25", "per_minute=30"])
        self.assertIn("block=animalDireWolf", lines); self.assertNotIn("allow=horde", lines); self.assertFalse([x for x in lines if x.startswith("player=")])
        path = self.asks(("EOS_1", "Jo", "asking", 0, 0)); self.e.watch_friends(); self.e.watch_friends()
        self.assertEqual(len([e for e in self.e.events if "Jo joined your world" in e["text"]]), 1)
        with self.assertRaisesRegex(ValueError, "aren't in your world"): self.e.act("friend_allow", dict(id="EOS_2"))
        self.e.update_settings(dict(friends=dict(players={"EOS_2": "X"}))); self.assertEqual(self.e.settings["friends"]["players"], {})
        self.e.act("friend_allow", dict(id="EOS_1")); self.assertIn("player=EOS_1", self.friends_file())
        self.asks(("EOS_1", "Jo", "allowed", 4, 9)); self.assertEqual(self.e.state()["friends"]["people"], [dict(id="EOS_1", name="Jo", allowed=True, here=True, alive=4, delivered=9)])
        os.utime(path, (1, 1)); self.assertEqual((self.e.state()["friends"]["mod"], self.e.state()["friends"]["people"][0]["here"]), ("", False))  # the game is closed
        self.e.act("friend_remove", dict(id="EOS_1")); self.assertNotIn("player=EOS_1", self.friends_file())

    def test_friends_follow_pause_restart_and_the_add_on(self):
        self.e.update_settings(dict(friends=dict(on=True))); self.e.act("hazards", dict(paused=True)); self.assertIn("paused=1", self.friends_file())
        engine.Engine(self.folder); self.assertEqual(self.friends_file()[:2], ["on=1", "paused=0"])  # a pause ends with the app
        for wrong in (dict(max_alive=0), dict(per_minute=999), dict(block="a\nplayer=EOS_9;")):
            with self.assertRaises(ValueError): self.e.update_settings(dict(friends=wrong))
        self.assertEqual(self.e.settings["friends"]["block"], [])
        shutil.rmtree(self.folder / "addons/seven-days-plus"); self.assertIsNone(self.e.state()["friends"])
        engine.Engine(self.folder); self.assertEqual(self.friends_file()[0], "on=0")

    def test_packages_leave_friends_out(self):
        self.asks(("EOS_1", "Jo", "asking", 0, 0)); self.e.act("friend_allow", dict(id="EOS_1")); self.e.settings["profile"] = "seven"
        self.assertNotIn("EOS_1", json.dumps(packages.read(packages.make(self.e)[1])[0]))

    def test_every_reward_is_known_to_the_mod(self):
        code = (SOURCE / "source/Command.cs").read_text(encoding="utf-8")
        for row in json.loads((SOURCE / "addon.json").read_text())["rewards"]:
            what, _, key = row["id"].partition(":")
            if what in ("effect", "event"): self.assertIn('{"' + key + '", new[]', code, row["id"])

    def test_nothing_private_or_from_other_mods(self):
        for path in SOURCE.rglob("*"):
            if path.is_file():
                data = path.read_bytes().lower()
                for word in ("a777", "avarice", "hollow", "dsd", "mcbeth", "usarm"):
                    self.assertNotIn(word.encode(), data, path); self.assertNotIn(word.encode("utf-16-le"), data, path)


    def test_lite_needs_nobody_elses_mods(self):
        for path in (Path(engine.__file__).parent).rglob("*"):
            if path.suffix in (".py", ".js", ".html", ".json"):
                text = path.read_text(encoding="utf-8").lower()
                for word in ("hollow", "dsd_", "mcbeth", "a777"): self.assertNotIn(word, text, path)


del Base
if __name__ == "__main__":
    unittest.main()
