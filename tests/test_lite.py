import json, os, sys, tempfile, threading, time, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "app" / "program")]
import engine, fakes, game7d, store, tikfinity


def until(check, seconds=8):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.e = engine.Engine(self.folder)
        self.world = fakes.World()
        self.server = fakes.game(self.world, self.e.settings["game"]["token"])
        self.e.settings["game"].update(port=self.server.server_port, gap=1)
        self.addCleanup(self.server.server_close); self.addCleanup(self.server.shutdown); self.addCleanup(self.e.stopping.set)

    def rules(self, *rules):
        self.e.settings["rules"] = [store.rule(*r) for r in rules]

    def go(self):
        self.e.settings["profile"] = "seven"
        self.e.set_rewards(True)
        threading.Thread(target=self.e.run_game, daemon=True).start()

    def gift(self, name="Rose", coins=1, count=1, end=True, kind=1, key=None, who="u1"):
        self.e.on_event("gift", dict(giftName=name, diamondCount=coins, repeatCount=count, repeatEnd=end, giftType=kind,
                                     msgId=key or os.urandom(4).hex(), userId=who, nickname="Vi\u202eewer"))


class Counting(Base):
    def on(self):
        self.e.settings["profile"] = "seven"; self.e.set_rewards(True)

    def waiting(self):
        return [(q["action"], q["amount"]) for q in self.e.queue]

    def test_streak_counts_once_and_duplicates_ignored(self):
        self.rules(("gift", "rose", "item:x", 2)); self.on()
        self.gift(count=1, end=False); self.gift(count=4, end=False); self.gift(count=5, key="k"); self.gift(count=5, key="k")
        self.assertEqual(self.waiting(), [("item:x", 10)])
        self.assertEqual(self.e.session["coins"], 5)

    def test_named_gift_beats_tier_and_best_tier_wins(self):
        self.rules(("gift", "Rose", "item:a", 1), ("coins", 1, "item:b", 1), ("coins", 100, "item:c", 1)); self.on()
        self.gift(); self.gift("Other", 50); self.gift("Big", 500); self.gift("Free", 0)
        self.assertEqual([a for a, _ in self.waiting()], ["item:a", "item:b", "item:c"])

    def test_likes_never_replay_passed_milestones(self):
        self.rules(("likes", 1000, "item:t", 1), ("viewer_likes", 100, "item:v", 1)); self.on()
        like = lambda total, n, u="a": self.e.on_event("like", dict(totalLikeCount=total, likeCount=n, userId=u, nickname=u))
        like(5400, 15); self.assertEqual(self.waiting(), [])
        like(6001, 90); self.assertEqual(self.waiting(), [("item:t", 1), ("item:v", 1)])
        like(5990, 15); like(6002, 1); self.assertEqual(len(self.waiting()), 2)
        like(30, 15); self.assertEqual((self.e.session["likes"], len(self.waiting())), (30, 2))

    def test_follow_pays_once_ever(self):
        self.rules(("follow", "", "item:f", 1)); self.on()
        for _ in range(2):
            self.e.on_event("follow", dict(userId="z", nickname="Z"))
        self.e.act("new_stream", {}); self.e.on_event("follow", dict(userId="z", nickname="Z"))
        self.assertEqual(self.waiting(), []); self.assertEqual(self.e.session["followers"], 1)

    def test_timer_follows_the_live(self):
        self.e.on_event("roomUser", dict(viewerCount=3)); self.assertTrue(self.e.timer["running"])
        self.e.act("timer", {"do": "stop"}); self.e.on_event("roomUser", dict(viewerCount=4)); self.assertFalse(self.e.timer["running"])
        self.e.act("timer", {"do": "start"}); self.e.on_event("streamEnd", {}); self.assertFalse(self.e.timer["running"])

    def test_each_profile_keeps_its_own_overlay_choices(self):
        self.e.update_settings({"overlay": {"general": {"likes": False}}})
        self.assertFalse(self.e.overlay_state()["show"]["likes"])
        self.e.update_settings({"profile": "seven"}); self.assertTrue(self.e.overlay_state()["show"]["likes"])

    def test_new_look_is_tried_before_it_goes_on_stream(self):
        look = self.e.look; first = look.page()
        for bad in ("hello", "<html></html>", "<!doctype html>/overlay/state"):
            with self.assertRaises(ValueError): self.e.act("look", {"do": "try", "code": bad})
        self.e.act("look", {"do": "try", "code": "Sure!\n```html\n<!doctype html><p>/overlay/state</p></html>\n```\nEnjoy"})
        self.assertEqual(look.page(), first); self.assertEqual(look.page(True), "<!doctype html><p>/overlay/state</p></html>")
        before = look.revision; self.e.act("look", {"do": "use"}); self.assertNotEqual(look.revision, before); self.assertIn("<p>", look.page())
        self.e.act("look", {"do": "original"}); self.assertEqual(look.page(), first)

    def test_general_profile_never_queues(self):
        self.gift(); self.assertEqual(self.waiting(), [])
        with self.assertRaises(ValueError):
            self.e.set_rewards(True)
        self.on(); self.e.update_settings({"profile": "general"}); self.assertFalse(self.e.rewards_on)

    def test_bad_events_and_settings(self):
        for data in ({}, {"giftName": None, "diamondCount": "x"}, {"user": 5, "giftDetails": []}):
            for kind in ("gift", "like", "follow", "chat", "share", "roomUser", "nonsense"):
                self.e.on_event(kind, data)
        good = store.default_settings()["rules"][0]
        for bad in ({"accent": "red;"}, {"game": {"port": "abc"}}, {"goal": {"target": 0}}, {"rules": [good | {"action": "spawn:x y"}]},
                    {"rules": [good | {"action": "item:a\" 1"}]}, {"rules": [good | {"amount": 101}]}, {"rules": [good | {"value": ""}]}):
            with self.assertRaises(ValueError, msg=bad):
                self.e.update_settings(bad)

    def test_restart_keeps_waiting_rewards_but_off(self):
        self.on(); self.gift("Doughnut", 30); self.e.save_session(); self.e.save_settings()
        again = engine.Engine(self.folder)
        self.assertEqual(len(again.queue), 1); self.assertFalse(again.rewards_on)
        self.assertEqual(again.settings["game"]["token"], self.e.settings["game"]["token"])
        (self.folder / "settings.json").write_text("{broken")
        engine.Engine(self.folder)


class Delivering(Base):
    def test_spawns_in_waves_up_to_the_limit(self):
        self.e.settings["game"].update(max_alive=7, wave=5); self.go()
        self.e.enqueue("spawn:random", 9, "V")
        self.assertTrue(until(lambda: len(self.world.entities) == 7 and self.e.game_status["state"] == "waiting"))
        self.assertEqual(self.e.queue[0]["amount"], 2)
        self.world.entities.clear()
        self.assertTrue(until(lambda: not self.e.queue)); self.assertEqual(len(self.world.entities), 2)

    def test_base_holds_spawns_but_not_help(self):
        self.world.spot = False; self.go()
        self.e.enqueue("spawn:zombieSteve", 1, "V")
        self.assertTrue(until(lambda: "open ground" in self.e.game_status["text"]))
        self.e.enqueue("item:medicalFirstAidBandage", 1, "V")
        self.assertTrue(until(lambda: "giveself medicalFirstAidBandage 3 1 false" in self.world.log, 2))
        self.world.spot = True
        self.assertTrue(until(lambda: not self.e.queue and self.e.game_status["state"] == "ready", 9))
        self.assertEqual(sum("open ground" in e["text"] for e in self.e.events), 1)

    def test_loading_wrong_key_dead_and_closed(self):
        self.world.loaded = False; self.go(); self.e.enqueue("item:a", 1, "V")
        self.assertTrue(until(lambda: "loading" in self.e.game_status["text"]))
        self.world.loaded = True; self.world.health = 0
        self.assertTrue(until(lambda: "respawn" in self.e.game_status["text"])); self.assertEqual(len(self.e.queue), 1)
        self.world.health = 50
        self.assertTrue(until(lambda: not self.e.queue))
        self.e.settings["game"]["token"] = "0" * 32
        self.assertTrue(until(lambda: "refused" in self.e.game_status["text"]))
        self.e.settings["game"]["port"] = 1
        self.assertTrue(until(lambda: "Start 7 Days" in self.e.game_status["text"]))

    def test_all_reward_kinds(self):
        self.go()
        for _ in range(3): self.world.run("spawnentity 0 zombieBoe 1")
        for action, n in (("clear", 1), ("xp", 1000), ("weapon", 2), ("airdrop", 1), ("horde", 1), ("item:ammo9mmBulletBall", 50), ("spawn:madeUp", 1), ("item:nope", 1)):
            self.e.enqueue(action, n, "V")
        self.assertTrue(until(lambda: not self.e.queue, 12))
        log = "\n".join(self.world.log)
        for expected in ("givexp 171 1000", "giveself ammo9mmBulletBall 3 50 true", "spawnairdrop", "spawnwandering h", "kill 201"):
            self.assertIn(expected, log)
        self.assertEqual(log.count("giveself gun"), 2)
        self.assertEqual(sum(e["kind"] == "problem" for e in self.e.events), 2)

    def test_hostile_names_cannot_inject_commands(self):
        self.go()
        self.e.on_event("gift", dict(giftName='R" "x', diamondCount=1, repeatCount=1, giftType=0, msgId="1", nickname='a"\r\nkillall [ff0000]'))
        self.assertTrue(until(lambda: any(c.startswith("say") for c in self.world.log)))
        said = next(c for c in self.world.log if c.startswith("say"))
        self.assertEqual(said.count('"'), 2); self.assertNotIn("\n", said); self.assertNotIn("[", said)

    def test_lost_answer_is_not_repeated(self):
        class Lost(game7d.Game):
            calls = 0
            def deliver(self, *_):
                Lost.calls += 1
                raise game7d.Uncertain("lost")
        self.e.game_factory = Lost; self.go(); self.e.enqueue("xp", 5, "V")
        self.assertTrue(until(lambda: not self.e.queue)); time.sleep(.6); self.assertEqual(Lost.calls, 1)


class Feed(unittest.TestCase):
    def test_websocket_split_ping_long_and_reconnect(self):
        got, links = [], []
        server = fakes.TikFinity()
        listener = tikfinity.Listener(lambda k, d: got.append((k, d)), links.append, port=server.server_address[1], retry=.2)
        listener.start()
        self.assertTrue(until(lambda: server.clients))
        server.send("chat", split=True, comment="héllo"); server.send("chat", comment="x" * 300); server.send("chat", comment="y" * 70000)
        self.assertTrue(until(lambda: len(got) == 3)); self.assertEqual(got[0][1]["comment"], "héllo"); self.assertEqual(len(got[2][1]["comment"]), 70000)
        server.clients.pop().shutdown(2)
        self.assertTrue(until(lambda: server.clients)); server.send("follow", userId="1")
        self.assertTrue(until(lambda: len(got) == 4)); self.assertIn(False, links)
        listener.stopping.set(); server.shutdown(); server.server_close()


class DedicatedServer(unittest.TestCase):
    def test_console_with_password(self):
        import socketserver
        world = fakes.World()
        class H(socketserver.StreamRequestHandler):
            def handle(self):
                self.wfile.write(b"Please enter password:\r\n")
                if self.rfile.readline().strip() != b"pw":
                    self.wfile.write(b"Password incorrect\r\n"); return
                self.wfile.write(b"*** Connected with 7DTD server.\r\nPress 'help'. Press 'exit' to end session.\r\n")
                for line in self.rfile:
                    self.wfile.write(world.run(line.decode().strip()).encode() or b"INF Executing command\r\n")
        server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H); server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        config = store.default_settings()["game"] | dict(mode="server", server_port=server.server_address[1], server_password="pw", player="tester, one")
        game = game7d.Game(config)
        self.assertEqual(game.deliver("spawn:zombieSteve", 2), 2); game.deliver("item:a", 9)
        self.assertIn("spawnentity 171 zombieSteve 1", world.log); self.assertIn("give 171 a 9", world.log); game.close()
        for change, words in ((dict(server_password="no"), "password"), (dict(player="x"), "not on the server"), (dict(server_port=1), "reach")):
            with self.assertRaisesRegex(game7d.Hold, words):
                game7d.Game(config | change).player()
        server.shutdown(); server.server_close()


if __name__ == "__main__":
    unittest.main()
