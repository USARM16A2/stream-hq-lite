import json, os, re, shutil, sys, tempfile, threading, time, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "app" / "program")]
from unittest import mock
import http.server, io, ssl, urllib.error, urllib.request, zipfile
import addons, certs, colors, engine, fakes, game7d, gifts, packages, phone, reports, shortcuts, store, tikfinity


def with_seven(e):
    """Someone who already has the 7 Days to Die profile."""
    if not e.row("seven"):
        e.settings["profiles"].append(dict(store.SEVEN)); e.settings["overlay"]["seven"] = store.overlay_choices()
    return e


def until(check, seconds=8):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.folder, True)
        self.e = with_seven(engine.Engine(self.folder))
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


class Saved(Base):
    def on(self):
        self.e.settings["profile"] = "seven"; self.e.set_rewards(True)

    def saved(self):
        return [(q["action"], q["amount"], q["sender"], q["maybe"]) for q in self.e.saved]

    def test_waiting_rewards_can_be_saved_and_sent_later(self):
        self.e.update_settings({"profile": "seven"}); self.on()
        for name in ("Ann", "Bo", "Cy"): self.e.enqueue("spawn:zombieSteve", 3, name)
        first = self.e.queue[0]; self.e.act("saved_keep", dict(id=first["id"])); self.assertEqual([q["sender"] for q in self.e.queue], ["Bo", "Cy"])
        self.e.sending = self.e.queue[0]; self.e.act("saved_keep", {}); self.assertEqual([q["sender"] for q in self.e.queue], ["Bo"])  # on its way to the game already
        self.e.save_session(); again = engine.Engine(self.folder); self.assertEqual([q["sender"] for q in again.saved], ["Ann", "Cy"]); self.assertEqual([q["sender"] for q in again.queue], ["Bo"])
        again.act("new_stream", {}); self.assertEqual(again.state()["saved"]["count"], 2)
        again.act("saved_send", dict(id=first["id"])); self.assertEqual(again.queue[-1], first); self.assertEqual(len(again.saved), 1)
        again.act("saved_delete", {}); self.assertEqual(again.saved, [])
        again.save_session(); self.assertEqual(engine.Engine(self.folder).saved, [])

    def test_sending_respects_the_waiting_list(self):
        self.on(); self.e.settings["game"]["max_waiting"] = 10
        for n in range(13): self.e.enqueue("spawn:zombieSteve", 1, f"v{n}")
        self.assertEqual((len(self.e.queue), len(self.e.saved)), (10, 3)); self.assertIn("full", self.e.saved[0]["why"])
        with self.assertRaises(ValueError): self.e.act("saved_send", {})
        self.e.queue = self.e.queue[2:]; self.e.act("saved_send", {}); self.assertEqual((len(self.e.queue), len(self.e.saved)), (10, 1))

    def test_rewards_off(self):
        self.rules(("gift", "Rose", "spawn:zombieSteve", 2)); self.e.settings["profile"] = "seven"
        self.gift(); self.assertEqual(self.e.saved, [])
        self.e.update_settings(dict(game=dict(save_when_off=True))); self.gift(); self.assertEqual([x[:2] for x in self.saved()], [("spawn:zombieSteve", 2)]); self.assertEqual(self.e.queue, [])
        self.on(); self.assertEqual(self.e.queue, []); self.e.act("profile_remove", dict(id="seven")); self.assertEqual(self.e.saved, [])

    def test_what_fails_is_saved_and_never_sent_by_itself(self):
        self.go(); self.e.enqueue("spawn:zombieNope", 2, "Ann"); self.assertTrue(until(lambda: self.e.saved)); time.sleep(.6)
        self.assertEqual(self.saved(), [("spawn:zombieNope", 2, "Ann", False)]); self.assertEqual(self.e.queue, [])
        item = dict(id="u", action="xp", amount=5, sender="Bo", profile="seven"); self.e.queue.append(item); self.e.settle(item, 5, "Cut off.", True)
        self.assertEqual(self.saved()[1], ("xp", 5, "Bo", True)); self.assertIn("may have arrived", self.e.events[-1]["text"])
        self.e.act("send", dict(action="spawn:zombieNope", amount=1)); self.assertTrue(until(lambda: not self.e.queue)); self.assertEqual(len(self.e.saved), 2)  # a try of the user's own isn't kept

    def test_stopped_in_the_middle_of_a_move(self):
        self.on(); self.e.enqueue("xp", 5, "Ann"); self.e.save_session(); store.write_json(self.folder / "saved.json", dict(rewards=[dict(self.e.queue[0])]))
        again = engine.Engine(self.folder); self.assertEqual((len(again.queue), len(again.saved)), (0, 1))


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
        self.e.act("new_stream", {}); self.e.act("clear_queue", {}); self.e.on_event("follow", dict(userId="z", nickname="Z"))
        self.assertEqual(self.waiting(), []); self.assertEqual(self.e.session["followers"], 1)

    def test_waiting_list(self):
        self.rules(("gift", "Rose", "item:a", 1)); self.on(); self.e.update_settings({"game": {"max_waiting": 10}})
        for n in range(12): self.gift(who=f"u{n}")
        self.assertEqual(len(self.waiting()), 10); self.assertIn("full", self.e.events[-1]["text"])
        self.e.act("queue_remove", {"id": self.e.queue[3]["id"]}); self.assertEqual(len(self.waiting()), 9)
        self.e.act("new_stream", {}); self.assertEqual(len(self.waiting()), 9); self.e.save_session(); self.assertEqual(len(engine.Engine(self.folder).queue), 9)
        self.e.act("clear_queue", {}); self.assertEqual(self.waiting(), [])
        with self.assertRaises(ValueError): self.e.update_settings({"game": {"max_waiting": 5}})

    def test_timer_follows_the_live(self):
        self.e.on_event("roomUser", dict(viewerCount=3)); self.assertTrue(self.e.timer["running"])
        self.e.act("timer", {"do": "stop"}); self.e.on_event("roomUser", dict(viewerCount=4)); self.assertFalse(self.e.timer["running"])
        self.e.act("timer", {"do": "start"}); self.e.on_event("streamEnd", {}); self.assertFalse(self.e.timer["running"])

    def test_a_live_that_ended_without_word(self):
        viewers = lambda n=3: self.e.on_event("roomUser", dict(viewerCount=n))
        self.e.timer.update(total=100); viewers(); self.e.heard -= 200; self.e.check_live(); self.assertTrue(self.e.live)  # quiet, but still live
        self.e.heard -= 200; self.e.timer["since"] -= 1000; self.e.check_live()
        self.assertFalse(self.e.live); self.assertFalse(self.e.timer["running"]); self.assertAlmostEqual(self.e.timer["total"], 700, delta=3); self.assertEqual(self.e.session["viewers"], 0)
        viewers(); self.assertTrue(self.e.live); self.assertTrue(self.e.timer["running"])  # it was live after all
        self.e.on_event("streamEnd", {}); viewers(); self.assertFalse(self.e.live)  # a late viewer count
        self.e.not_live_until = 0; viewers(); self.assertTrue(self.e.live)

    def test_each_stream_starts_at_zero(self):
        like = lambda total, count=1: self.e.on_event("like", dict(userId="a", nickname="A", likeCount=count, totalLikeCount=total, msgId=os.urandom(4).hex()))
        viewers = lambda: self.e.on_event("roomUser", dict(viewerCount=3))
        later = lambda seconds: self.e.session.update(heard=self.e.session["heard"] - seconds)
        counts = lambda: [self.e.session[k] for k in ("likes", "followers", "coins")]
        self.rules(("likes", 1000, "item:t", 1)); self.on()
        viewers(); like(5000); self.gift(); self.e.on_event("follow", dict(userId="z", nickname="Z")); self.e.enqueue("item:t", 1, "A")
        self.assertEqual(counts(), [5000, 1, 1])
        # The app restarts, or TikFinity drops, in the middle of a live: everything stays.
        self.e.on_status(False); self.e.on_status(True); later(600); viewers(); self.assertEqual(counts(), [5000, 1, 1])
        self.e.save_session(); again = engine.Engine(self.folder); self.assertEqual(again.session["likes"], 5000)
        # Opened again the next day: clean before the live starts, and waiting rewards are kept.
        later(engine.NEW_STREAM + 60); self.e.save_session(); again = engine.Engine(self.folder)
        self.assertEqual((again.session["likes"], again.session["followers"], again.elapsed(), len(again.queue)), (0, 0, 0, len(self.e.queue)))
        # Left open, with an end that never came: the first sign of the next live clears it. No old milestone is paid.
        self.assertEqual(self.e.session["likes"], 5000); viewers(); self.assertEqual(counts(), [0, 0, 0])
        waiting = len(self.e.queue); like(4500); self.assertEqual((self.e.session["likes"], len(self.e.queue)), (4500, waiting))
        # Left open after a proper end: clean by itself half an hour later, not before.
        self.e.on_event("streamEnd", {}); self.e.check_live(); self.assertEqual(self.e.session["likes"], 4500)
        later(engine.NEW_STREAM + 60); self.e.check_live(); self.assertEqual(self.e.session["likes"], 0)

    def test_live_again_soon_after_an_end(self):
        self.e.on_event("roomUser", dict(viewerCount=3)); self.gift()
        self.e.on_event("like", dict(userId="a", likeCount=5, totalLikeCount=100, msgId="1")); self.e.on_event("streamEnd", {})
        self.e.on_event("roomUser", dict(viewerCount=3)); self.assertEqual(self.e.session["likes"], 100)  # a late count, not a new live
        self.e.not_live_until = 0; self.e.on_event("roomUser", dict(viewerCount=3))
        self.assertEqual((self.e.session["likes"], self.e.session["coins"]), (0, 1))
        self.e.on_event("like", dict(userId="a", likeCount=5, totalLikeCount=80, msgId="2")); self.assertEqual(self.e.session["likes"], 80)

    def test_a_timer_started_by_hand_is_left_alone(self):
        self.e.settings["auto_timer"] = False
        self.e.on_event("roomUser", dict(viewerCount=3)); self.e.act("timer", {"do": "start"})
        self.e.session["heard"] -= engine.NEW_STREAM + 60; self.e.on_event("roomUser", dict(viewerCount=3)); self.assertTrue(self.e.timer["running"])

    def test_counts_saved_by_an_older_version(self):
        self.e.session.update(likes=700); self.e.save_session(); file = self.folder / "session.json"
        data = json.loads(file.read_text()); del data["session"]["heard"], data["session"]["ended"]; file.write_text(json.dumps(data))
        self.assertEqual(engine.Engine(self.folder).session["likes"], 700)
        os.utime(file, (time.time() - 9000,) * 2); self.assertEqual(engine.Engine(self.folder).session["likes"], 0)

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
        mine = look.current(); self.e.act("look", {"do": "choose", "id": ""}); self.assertEqual(look.page(), first)
        self.e.act("look", {"do": "choose", "id": mine}); self.e.update_settings({"profile": "seven"}); self.assertEqual(look.page(), first)
        self.e.act("look", {"do": "choose", "id": "@clean"}); self.assertIn("border-radius:16px", look.page())
        self.e.update_settings({"profile": "general"}); self.assertIn("<p>", look.page()); self.e.act("look", {"do": "remove", "id": mine}); self.assertEqual(look.page(), first)

    def test_look_from_before_designs_is_kept(self):
        (self.folder / "overlay-custom.html").write_text("<html>old look /overlay/state</html>"); store.write_json(self.folder / "settings.json", dict(profiles=[*store.default_settings()["profiles"], store.SEVEN]))
        again = engine.Engine(self.folder)
        for profile in ("general", "seven"): again.update_settings({"profile": profile}); self.assertIn("old look", again.look.page())
        again.act("look", {"do": "choose", "id": ""}); again.save_settings(); self.assertEqual(engine.Engine(self.folder).look.current(), "")

    def messages(self): return [a["text"] for a in self.e.alerts if a["kind"] == "message"]
    def say(self, text, user="u", **more): self.n = getattr(self, "n", 0) + 1; self.e.on_event("chat", dict(comment=text, userId=user, nickname=user.title(), msgId=f"c{self.n}", **more))
    def order(self, **row): return dict(enabled=True, command="hi", action="@message", text="{name} says hi", all_wait=0, each_wait=0) | row

    def test_messages_from_gifts_and_likes_in_any_profile(self):
        self.e.act("rules", {"rows": [dict(enabled=True, trigger="gift", value="Rose", action="@message", text="{name} {count}x{gift} {coins}"),
                                      dict(enabled=True, trigger="viewer_likes", value=100, action="@message", text="{name} {value}")]})
        self.e.on_event("gift", dict(giftName="Rose", diamondCount=2, repeatCount=3, giftType=0, userId="b", nickname="Bo {gift}", msgId="1"))
        self.e.on_event("like", dict(likeCount=120, totalLikeCount=120, userId="b", nickname="Bo"))
        self.assertEqual(self.messages(), ["Bo {gift} 3xRose 6", "Bo 100"]); self.assertEqual(self.waiting(), [])

    def test_seven_keeps_messages_where_old_versions_accept_them(self):
        self.e.update_settings({"profile": "seven"}); rows = self.e.rules()
        self.e.act("rules", {"rows": rows + [dict(enabled=True, trigger="follow", value="", action="@message", text="hey")]})
        self.assertEqual(len(self.e.rules()), len(rows) + 1); self.assertNotIn("@message", [r["action"] for r in self.e.settings["rules"]])

    def test_commands_wait_and_belong_to_profiles(self):
        self.e.act("commands", {"rows": [self.order(each_wait=60), self.order(command="!ONE", all_wait=60), self.order(viewer="@Boss", text="boss")]})
        self.say("!hi"); self.say("!HI there"); self.say("!hi", "v"); self.say("!one"); self.say("!one", "v"); self.say("!hi", "w", uniqueId="boss"); self.say("hi !hi")
        self.assertEqual(self.messages(), ["U says hi", "V says hi", "U says hi", "boss"])
        self.e.update_settings({"profile": "seven"}); self.assertEqual(len(self.e.commands()), 3)
        self.e.act("commands", {"rows": self.e.commands() + [self.order(command="!zombie", action="spawn:random", amount=2, each_wait=60)]})
        self.say("!zombie"); self.assertEqual(self.waiting(), [])
        self.on(); self.say("!zombie"); self.assertEqual(len(self.waiting()), 1); self.say("!zombie"); self.assertEqual(len(self.waiting()), 1)
        self.e.update_settings({"profile": "general"}); self.assertEqual(len(self.e.commands()), 3)
        self.e.act("commands", {"rows": []}); self.e.update_settings({"profile": "seven"}); self.assertEqual([c["command"] for c in self.e.commands()], ["!zombie"])
        for bad in (dict(command="two words"), dict(command=""), dict(text=""), dict(action="spawn:a b"), dict(each_wait="x"), dict(cost=-1)):
            with self.assertRaises(ValueError, msg=bad): self.e.act("commands", {"rows": [self.order(**bad)]})
        with self.assertRaises(ValueError): self.e.act("commands", {"rows": [self.order(), self.order(command="!HI")]})

    def test_message_and_reward_for_one_gift(self):
        self.on(); self.e.act("rules", {"rows": [dict(enabled=True, trigger="gift", value="Rose", action="@message", text="thanks"), dict(enabled=True, trigger="coins", value=1, action="spawn:random", amount=1)]})
        self.gift(); self.assertEqual((len(self.waiting()), self.messages()), (1, ["thanks"]))

    def test_username(self):
        for typed, kept in (("nova.live", "@nova.live"), (" @nova_1 ", "@nova_1"), ("https://www.tiktok.com/@nova?lang=en", "@nova"), ("tiktok.com/@nova/live", "@nova"), ("", "")):
            self.e.update_settings({"handle": typed}); self.assertEqual(self.e.settings["handle"], kept)
        with self.assertRaises(ValueError): self.e.update_settings({"handle": "two words"})

    PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 20

    def pack(self, **files):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for name, data in files.items(): z.writestr(name, data)
        return out.getvalue()

    def test_gift_pictures_from_the_list(self):
        g, asked = self.e.gifts, []
        self.assertGreater(len(g.list), 1300); self.assertEqual(len({gifts.key(r[0]) for r in g.list}), len(g.list))
        for row in g.list:
            self.assertTrue(gifts.from_tiktok((row[2] if row[2].startswith("https:") else gifts.PLACE + row[2]) + "~tplv-obj.webp"), row)
        g.list = [["Rose", 1, "img/a"], ["2026 Blind box", 5, "img/b"], ["Blind box", 5, "img/c"], ["Old one", 1, "https://p19-webcast.tiktokcdn.com/img/d"], ["You're awesome!", 1, "img/e"]]
        def answer(address):
            asked.append(address)
            if "img/d" in address:
                raise urllib.error.HTTPError(address, 404, "", None, None)
            return b"RIFF1234WEBP" + address.encode()
        with mock.patch.object(gifts, "download", answer):
            g.get_all(); self.assertEqual((g.state()["count"], g.state()["missing"], g.trouble), (4, 0, "")); g.get_all()
        self.assertEqual(len(asked), 5); self.assertIn("https://p19-webcast.tiktokcdn.com/img/d~tplv-obj.webp", asked)
        for name, place in (("Rose", b"img/a"), ("2026 blind box", b"img/b"), ("Blind Box", b"img/c"), ("you're awesome!", b"img/e")):
            self.assertIn(place, g.picture(g.find(name))[0])
        self.assertIn("You're awesome!", [r["name"] for r in g.catalog()])  # not as the file name has it
        self.e.act("rules", {"rows": [dict(enabled=True, trigger="gift", value="Youre awesome", action="@message", text="hi")]})
        with mock.patch.object(self.e, "best") as best:
            self.gift("You're awesome!", 1); self.gift("Rose", 1)
        self.assertEqual([len(c.args[4]) for c in best.call_args_list], [1, 0])
        g.list.append(["New", 1, "img/f"])
        with mock.patch.object(gifts, "download", side_effect=OSError):
            g.get_all(); self.assertEqual(g.state()["missing"], 1); self.assertTrue(g.trouble); self.assertFalse(g.getting)
        with mock.patch.object(gifts, "download", answer):
            g.get_all(lambda: False); self.assertEqual(g.state()["missing"], 1)
        self.e.update_settings({"welcomed": False}); self.assertFalse(self.e.wants_gift_pictures()); self.e.update_settings({"welcomed": True}); self.assertTrue(self.e.wants_gift_pictures())
        self.e.lives["tiktok"] = True; self.assertFalse(self.e.wants_gift_pictures()); self.e.lives["tiktok"] = False
        self.e.update_settings({"platforms": {"tiktok": False, "twitch": True}}); self.assertFalse(self.e.wants_gift_pictures())

    def test_gift_icons(self):
        g = self.e.gifts; self.assertEqual(g.find("Rose"), "")
        pack = self.pack(**{"icons/0012_Rose.webp": self.PNG, "icons/0400_Finger_Heart.png": self.PNG, "../../evil.png": self.PNG, "notes.txt": b"x", "0500_Fake.png": b"<script>"})
        self.assertEqual(g.add("pack.zip", pack), 3); self.assertFalse((self.folder.parent / "evil.png").exists())
        rose = g.find(" ROSE"); self.assertEqual(g.picture(rose), (self.PNG, "image/png")); self.assertTrue(g.find("finger heart")); self.assertEqual(g.find("Fake"), "")
        for bad in ("../settings.json", "", "nope"): self.assertIsNone(g.picture(bad))
        for bad in (b"hello", self.pack(**{"a.txt": b"x"})):
            with self.assertRaises(ValueError): g.add("x.zip", bad)
        self.e.update_settings({"profile": "seven"}); heart = g.find("Finger Heart")
        self.e.act("rules", {"rows": [dict(enabled=True, trigger="gift", value="Rose", action="xp", amount=5), dict(enabled=True, trigger="gift", value="Rosa", icon=heart, action="@message", text="hi"),
                                      dict(enabled=False, trigger="gift", value="Corgi", action="xp", amount=5), dict(enabled=True, trigger="follow", value="", action="xp", amount=5)]})
        menu = self.e.overlay_state()["gift_menu"]; self.assertEqual([(m["when"], m["icon"], m["on"]) for m in menu], [("Rose", rose, False), ("Follow", "", False), ("Rosa", heart, True)])
        self.on(); self.assertTrue(all(m["on"] for m in self.e.overlay_state()["gift_menu"])); self.assertEqual(engine.Engine(self.folder).gifts.find("rose"), rose)

    def test_gift_pictures_only_from_tiktok(self):
        good = "https://p16-webcast.tiktokcdn.com/img/rose.png~tplv-obj.webp"
        self.assertEqual(gifts.address_in({"profilePictureUrl": "https://p16-sign.tiktokcdn-us.com/me.png", "giftPictureUrl": good}), good)
        self.assertEqual(gifts.address_in({"giftDetails": {"giftImage": {"url": [good]}}}), good)
        for bad in ("http://p16-webcast.tiktokcdn.com/a", "https://tiktokcdn.com.evil.example/a", "https://evil.example/tiktokcdn.com", "file:///c:/x", None, 5):
            self.assertIsNone(gifts.address_in({"giftPictureUrl": bad}))
        event = dict(giftName="Corgi", diamondCount=299, repeatCount=1, giftType=0, giftPictureUrl=good, userId="u", nickname="U")
        self.e.on_event("gift", event | {"msgId": "1"}); self.e.on_event("gift", event | {"msgId": "2"}); self.assertEqual(self.e.gifts.jobs.qsize(), 1)
        self.assertIn(("Corgi", 299), [(g["name"], g["coins"]) for g in self.e.gifts.catalog()]); self.assertIn("Rose", [g["name"] for g in self.e.gifts.catalog()])
        self.e.update_settings({"gift_pictures": False}); self.e.on_event("gift", event | {"giftName": "Rose", "msgId": "3"}); self.assertEqual(self.e.gifts.jobs.qsize(), 1)

    def test_points(self):
        self.say("!points"); self.assertEqual(self.messages(), [])
        self.e.update_settings({"points": {"on": True}}); self.e.act("commands", {"rows": self.e.commands() + [self.order(cost=8)]})
        self.say("hello"); self.say("again"); self.say("!hi"); self.assertEqual(self.messages(), [])
        self.e.on_event("gift", dict(giftName="Rose", diamondCount=1, repeatCount=5, giftType=0, userId="u", nickname="U", msgId="g"))
        self.e.used.clear(); self.say("!hi"); self.say("!points"); self.assertEqual(self.messages(), ["U says hi", "U has 2 points"])
        self.e.save_session(); self.assertEqual(engine.Engine(self.folder).balance("u"), 2)

    def test_packages(self):
        self.e.act("look", {"do": "try", "code": "<html>mine /overlay/state</html>"}); self.e.act("look", {"do": "use", "name": "Neon"})
        self.e.update_settings({"game": {"player": "SecretName", "server_password": "hunter2"}, "socials": {"list": [dict(site="X", name="@privateme")]}})
        self.e.act("commands", {"rows": [self.order(), self.order(command="vip", viewer="someone")]})
        _, data = packages.make(self.e); text = b"".join(zipfile.ZipFile(io.BytesIO(data)).read(n) for n in zipfile.ZipFile(io.BytesIO(data)).namelist())
        for secret in ("SecretName", "hunter2", "privateme", "someone", self.e.settings["game"]["token"]): self.assertNotIn(secret.encode(), text)
        folder = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, folder, True); friend = with_seven(engine.Engine(folder)); before = json.dumps(friend.settings["rules"])
        name = packages.add(friend, *packages.read(data)); self.assertEqual(name, "General 2")
        self.assertIn("mine", friend.look.page()); self.assertIn("!hi", [c["command"] for c in friend.commands()]); self.assertNotIn("!vip", [c["command"] for c in friend.commands()])
        friend.update_settings({"profile": "general"}); self.assertNotIn("mine", friend.look.page()); self.assertNotIn("!hi", [c["command"] for c in friend.commands()]); self.assertEqual(json.dumps(friend.settings["rules"]), before)
        kept = json.dumps(friend.settings, sort_keys=True)
        for bad in (dict(rules=[{"trigger": "gift"}]), dict(rules=5), dict(kind="addon:none"), dict(commands=[{"command": "a b"}]), dict(kind="seven", rules=[None]), dict(overlay=3, rules="x")):
            with self.assertRaises(ValueError, msg=bad): packages.add(friend, dict(format=1, name="Bad", kind="general") | bad)
            self.assertEqual(json.dumps(friend.settings, sort_keys=True), kept, bad)
        with self.assertRaises(ValueError): packages.read(b"nope")

    def test_every_starter_works(self):
        self.assertFalse([s for s in self.e.starters() if "7 Days" in s["name"]])  # one 7 Days to Die profile is enough
        for number, starter in enumerate(self.e.starters()):
            self.e.act("starter", {"number": number}); self.assertEqual(self.e.row()["name"], starter["name"]); self.assertEqual(len(self.e.rules()), len(starter["rules"]))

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

    def test_limit_can_change_while_playing(self):
        self.e.settings["game"].update(max_alive=2, wave=5); self.go(); self.e.enqueue("spawn:random", 6, "V")
        self.assertTrue(until(lambda: len(self.world.entities) == 2 and self.e.state()["alive"] == 2)); self.assertEqual(self.e.state()["zombies"], 4)
        self.e.update_settings({"game": {"max_alive": 4}}); self.assertTrue(until(lambda: len(self.world.entities) == 4, 7))
        self.assertTrue(until(lambda: self.e.state()["alive"] == 4, 7)); self.assertEqual(self.e.state()["zombies"], 2)
        self.e.act("rewards", {"on": False}); self.assertTrue(until(lambda: self.e.alive is None)); self.assertEqual(len(self.e.queue), 1)

    def test_base_holds_spawns_but_not_help(self):
        self.world.spot = False; self.go()
        self.e.enqueue("spawn:zombieSteve", 1, "V")
        self.assertTrue(until(lambda: "open ground" in self.e.game_status["text"]))
        self.e.enqueue("item:medicalFirstAidBandage", 1, "V")
        self.assertTrue(until(lambda: "giveself medicalFirstAidBandage 3 1 true" in self.world.log, 2))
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


ADDON = '''
from addons import Hold, Failed, Uncertain
from pathlib import Path
class Link:
    def __init__(self, folder): self.log = folder / "log.txt"
    def status(self):
        if (self.log.parent / "closed").exists(): raise Hold("Open Playrooms first.")
        return "Connected to Playrooms."
    def deliver(self, action, amount, sender):
        if action == "no": raise Failed("The game said no.")
        if action == "crash": raise RuntimeError("oops")
        with self.log.open("a") as f: f.write(f"{action} {min(amount, 3)} {sender}\\n")
        return min(amount, 3)
'''


def addon(identity="playrooms", code=ADDON, top="", extra=()):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(top + "addon.json", json.dumps(dict(id=identity, name="Playrooms", rewards=[
            dict(id="balls", label="Balls", max=500), dict(id="chaos", danger=True), dict(id="no"), dict(id="crash")])))
        z.writestr(top + "addon.py", code)
        for name in extra: z.writestr(name, "x")
    return out.getvalue()


class AddOns(Base):
    def test_a_tracker_becomes_a_profile_with_its_own_rewards(self):
        self.assertEqual(addons.install(self.folder, addon(top="my tracker/")), "playrooms")
        self.e.act("profile_add", dict(name="Playrooms", kind="addon:playrooms"))
        name = self.e.settings["profile"]
        self.e.act("rules", dict(rows=[store.rule("gift", "Rose", "balls", 7), store.rule("follow", "", "chaos", 1)]))
        with self.assertRaises(ValueError): self.e.act("rules", dict(rows=[store.rule("gift", "Rose", "spawn:random", 1)]))
        self.e.set_rewards(True); threading.Thread(target=self.e.run_game, daemon=True).start()
        log = self.folder / "addons/playrooms/log.txt"
        self.e.act("hazards", dict(paused=True)); self.e.on_event("follow", dict(userId="f", nickname="F")); self.gift()
        self.assertTrue(until(lambda: log.exists() and log.read_text().count("balls") == 3))
        self.assertEqual(log.read_text().split("\n")[2], "balls 1 Vi ewer"); self.assertNotIn("chaos", log.read_text())
        self.assertEqual(self.world.log, [])
        for bad in ("no", "crash"): self.e.act("send", dict(action=bad, amount=1))
        self.assertTrue(until(lambda: sum(e["kind"] == "problem" for e in self.e.events) >= 2))
        # 7 Days to Die doesn't get what was meant for Playrooms, and it is still there afterwards.
        self.e.update_settings({"profile": "seven"}); self.assertFalse(self.e.rewards_on)
        self.assertEqual((self.e.state()["queue"], self.e.state()["elsewhere"]), ([], 1))
        self.e.act("clear_queue", {}); self.assertEqual(len(self.e.queue), 1)
        self.e.update_settings({"profile": name}); self.e.act("hazards", dict(paused=False)); self.e.set_rewards(True)
        self.assertTrue(until(lambda: "chaos 1 F" in log.read_text()))
        self.e.save_settings(); self.e.save_session()
        self.assertEqual(engine.Engine(self.folder).rules()[0]["amount"], 7)

    def test_waits_for_its_game_and_reads_changes(self):
        addons.install(self.folder, addon()); self.e.act("profile_add", dict(name="P", kind="addon:playrooms"))
        folder = self.folder / "addons/playrooms"; (folder / "closed").touch(); self.e.set_rewards(True)
        threading.Thread(target=self.e.run_game, daemon=True).start()
        self.assertTrue(until(lambda: "Open Playrooms" in self.e.game_status["text"]))
        (folder / "closed").unlink(); (folder / "addon.py").write_text(ADDON.replace("Connected to Playrooms.", "Second version."))
        self.assertTrue(until(lambda: self.e.game_status["text"] == "Second version."))
        (folder / "addon.py").write_text("def broken(")
        self.assertTrue(until(lambda: self.e.game_status["state"] == "problem"))
        (folder / "addon.json").write_text("{}"); self.assertTrue(until(lambda: "can't be read" in self.e.game_status["text"]))
        self.assertTrue(self.e.state()["addons"][0]["problem"])

    def test_bad_files_change_nothing(self):
        addons.install(self.folder, addon()); before = (self.folder / "addons/playrooms/addon.py").read_text()
        for bad in (b"x", addon(code="def x("), addon("../up"), addon(extra=["../out.txt"]), addon(extra=["a/../../out.txt"]), addon(extra=["C:/x"])):
            with self.assertRaises(ValueError): addons.install(self.folder, bad)
        self.assertEqual((self.folder / "addons/playrooms/addon.py").read_text(), before)
        self.assertEqual([p.name for p in (self.folder / "addons").iterdir()], ["playrooms"])
        addons.install(self.folder, addon(code=ADDON + "#2")); self.assertEqual(len(list((self.folder / "addons").iterdir())), 2)
        self.assertEqual(len(addons.found(self.folder)), 1)

    def test_add_ons_put_in_the_folder_by_hand(self):
        place, check, profiles = self.folder / "addons", lambda: packages.check_folder(self.e), lambda: [p["name"] for p in self.e.settings["profiles"]]
        ids = lambda: [a["id"] for a in addons.found(self.folder) if not a["problem"]]
        self.assertIn("no add-on", check()); place.mkdir(exist_ok=True)
        def unpack(where):
            with zipfile.ZipFile(io.BytesIO(addon())) as z: z.extractall(where)
        for way in ("zip", "capitals", "nested", "loose", "right"):
            with self.subTest(way):
                if way == "zip": (place / "Playrooms (1).zip").write_bytes(addon())
                else: unpack(place / dict(capitals="Play-Rooms", nested="Play-Rooms/Play-Rooms", loose=".", right="playrooms")[way])
                if way != "right": self.assertEqual(ids(), []); self.assertIn("Check the folder", addons.found(self.folder)[0]["problem"])
                self.assertIn("Added: Playrooms", check()); self.assertEqual(ids(), ["playrooms"]); self.assertIn("Playrooms", profiles())
                self.assertEqual([p.name for p in place.iterdir()], ["playrooms"]); self.assertIn("Nothing new", check()); self.assertEqual(profiles().count("Playrooms"), 1)
                self.e.act("profile_remove", dict(id=self.e.settings["profile"])); shutil.rmtree(place / "playrooms")
        self.assertEqual(len(list((self.folder / "added add-ons").iterdir())), 4)
        (place / "broken.zip").write_bytes(b"x"); self.assertIn("broken.zip: That isn't", check()); self.assertTrue((place / "broken.zip").exists())
        addons.install(self.folder, addon()); self.assertIn("Added: Playrooms", check())  # a good one still gets its profile
        self.e.rewards_on = True; self.assertRaises(ValueError, check)

    def test_shortcut_icon(self):
        ico = lambda n: b"\0\0\1\0\1\0" + bytes([n]) * 40
        with mock.patch.object(shortcuts, "available", return_value=True), mock.patch.object(shortcuts.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stderr=b"")
            shortcuts.make(self.folder, ["desktop", "start", "C:/x"]); env = run.call_args.kwargs["env"]
            self.assertEqual((env["HQ_PLACES"], env["HQ_ONLY_EXISTING"]), ("desktop,start", "")); self.assertTrue(env["HQ_ICON"].endswith("icon.ico"))
            shortcuts.set_icon(self.folder, ico(1)); first = shortcuts.icon(self.folder); env = run.call_args.kwargs["env"]
            self.assertEqual((env["HQ_ICON"], env["HQ_ONLY_EXISTING"]), (str(first), "1"))
            shortcuts.set_icon(self.folder, ico(2)); self.assertFalse(first.exists()); self.assertNotEqual(shortcuts.icon(self.folder), first)
            with self.assertRaises(ValueError): shortcuts.set_icon(self.folder, b"<svg>")
            shortcuts.set_icon(self.folder, b""); self.assertEqual(shortcuts.stamp(self.folder), "")
            run.return_value = mock.Mock(returncode=1, stderr=b"no")
            with self.assertRaises(ValueError): shortcuts.make(self.folder, ["desktop"])
            with self.assertRaises(ValueError): shortcuts.make(self.folder, ["elsewhere"])

    def test_shortcuts_of_an_installed_copy_open_its_exe(self):
        home = self.folder / "installed"; (home / "app").mkdir(parents=True); (home / "Stream HQ Lite.exe").write_bytes(b"MZ")
        with mock.patch.object(shortcuts, "available", return_value=True), mock.patch.object(shortcuts.subprocess, "run") as run, mock.patch.object(shortcuts.store, "BASE", home / "app"):
            run.return_value = mock.Mock(returncode=0, stderr=b"")
            shortcuts.make(self.folder, ["desktop"]); env = run.call_args.kwargs["env"]
            self.assertEqual((env["HQ_TARGET"], env["HQ_ARGUMENTS"]), (str(home / "Stream HQ Lite.exe"), ""))
            run.reset_mock(); shortcuts.beside_the_app(self.folder); run.assert_not_called()


class Profiles(Base):
    def test_add_switch_rename_remove(self):
        self.e.act("profile_add", dict(name="Modded", kind="seven")); name = self.e.settings["profile"]
        self.assertEqual(len(self.e.shown_rules()), len(self.e.settings["rules"]))
        self.e.act("rules", dict(rows=[])); self.assertTrue(self.e.settings["rules"])
        self.e.update_settings({"overlay": {name: {"likes": False}}}); self.assertTrue(self.e.settings["overlay"]["general"]["likes"])
        for bad in (dict(name="modded", kind="general"), dict(name=" ", kind="general"), dict(name="x", kind="what"), dict(name="x", kind="addon:none")):
            with self.assertRaises((ValueError, OSError)): self.e.act("profile_add", bad)
        self.e.act("profile_rename", dict(id=name, name="Hard mode")); self.assertEqual(self.e.overlay_state()["profile"], "Hard mode")
        self.e.act("profile_remove", dict(id=name)); self.assertEqual(self.e.settings["profile"], "general")
        with self.assertRaises(ValueError): self.e.act("profile_remove", dict(id="general"))
        self.e.act("profile_remove", dict(id="seven")); self.assertFalse(self.e.has_seven())

    def test_settings_from_before_profiles_still_work(self):
        old = store.default_settings(); [old.pop(k) for k in ("profiles", "profile_rules", "prompts")]; old["game"].pop("backpack"); old["profile"] = "seven"
        store.write_json(self.folder / "settings.json", old)
        store.write_json(self.folder / "session.json", dict(queue=[dict(id="1", action="xp", amount=5, sender="V")]))
        again = engine.Engine(self.folder); self.assertEqual([p["id"] for p in again.settings["profiles"]], ["general", "seven"]); self.assertEqual(again.state()["queue"][0]["text"], "5 bonus XP"); again.update_settings({"accent": "#ff0000"})

    def test_a_new_setup_has_no_games(self):
        folder = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, folder, True); new = engine.Engine(folder)
        for _ in range(2):  # and not after a restart either
            self.assertEqual([p["id"] for p in new.settings["profiles"]], ["general"]); self.assertEqual([s["name"] for s in new.starters()], ["Just chatting"])
            state = new.state(); self.assertFalse(state["has_seven"]); self.assertEqual(list(state["actions"]), ["@message"]); new.overlay_state()
            seen = json.dumps([{k: v for k, v in state.items() if k not in ("settings", "launch")}, new.overlay_state()]).lower()
            for word in ("7 days", "zombie "): self.assertNotIn(word, seen)
            for bad in (dict(name="x", kind="seven"), dict(name="x", kind="addon:none")):
                with self.assertRaises((ValueError, OSError)): new.act("profile_add", bad)
            self.e.settings["profile"] = "seven"; before = json.dumps(new.settings, sort_keys=True)
            with self.assertRaisesRegex(ValueError, "7 Days to Die Plus"): packages.add(new, *packages.read(packages.make(self.e)[1]))
            self.assertEqual(json.dumps(new.settings, sort_keys=True), before)
            new.save_settings(); new.save_session(); new = engine.Engine(folder)

    def test_saved_prompts(self):
        self.e.act("prompt_save", dict(title="A", text="one")); self.e.act("prompt_save", dict(title="A", text="two"))
        self.assertEqual(self.e.settings["prompts"], [dict(title="A", text="two")]); self.e.act("prompt_remove", dict(title="A")); self.assertFalse(self.e.settings["prompts"])


class Style(Base):
    def test_outside_links(self):
        import links
        invite, opened = "https://discord.gg/abc-12", []
        with mock.patch.object(links.webbrowser, "open", opened.append), mock.patch.object(links.os, "startfile", opened.append, create=True):
            with mock.patch.object(links, "discord_installed", return_value=True):
                links.show(invite); links.show("https://github.com/x")
            with mock.patch.object(links, "discord_installed", return_value=False):
                links.show(invite)
            with mock.patch.object(links, "discord_installed", return_value=True), mock.patch.object(links.os, "startfile", side_effect=OSError, create=True):
                links.show(invite)
            for bad in ("http://github.com/x", "https://github.com@evil.test/", "file:///c:/x", "discord://-/invite/a", "https://github.com.evil.test/"):
                self.assertRaises(ValueError, links.show, bad)
        self.assertEqual(opened, ["discord://-/invite/abc-12", "https://github.com/x", invite, invite])
        page = (Path(links.__file__).parent / "web/index.html").read_text(encoding="utf-8")
        for url in re.findall(r'href="(https://[^"]+)"', page):
            self.assertIn(url.split("/")[2], links.HOSTS)

    def test_steady_overlay(self):
        import main
        page = "<!doctype html><html><body><img src='logo.png'><script>new Image().src=\"icon.png\"; 'mylogo.png'</script>/overlay/state</body></html>"
        first = main.steady(page, self.e.folder)
        self.assertEqual(first.count("?v=app"), 2); self.assertIn("mylogo.png'", first); self.assertIn("MutationObserver", first); self.assertTrue(first.startswith("<!doctype html>"))
        before = self.e.look.revision; store.set_icon(self.e.folder, b"\x89PNG\r\n\x1a\n1")
        self.assertNotEqual(self.e.look.revision, before); self.assertNotIn("?v=app", main.steady(page, self.e.folder))

    def test_first_steps(self):
        self.assertFalse(self.e.settings["first_steps"]["hidden"]); self.e.act("test_alert", {"kind": "follow"}); self.assertTrue(self.e.settings["first_steps"]["tested"])
        old = dict(self.e.settings); old.pop("first_steps"); store.write_json(self.e.folder / "settings.json", old)
        self.assertTrue(engine.Engine(self.e.folder).settings["first_steps"]["hidden"])

    def test_every_template_can_be_read(self):
        self.assertEqual(len({t["id"] for t in colors.TEMPLATES}), len(colors.TEMPLATES))
        for t in colors.TEMPLATES:
            self.e.act("template", {"id": t["id"]}); self.assertEqual(colors.template(self.e.settings), t["id"])
            page, shown = self.e.state()["colors"], self.e.overlay_state()["colors"]
            self.assertGreaterEqual(colors.contrast(shown["label"], shown["face"]), 4, t["id"])
            for ink, behind in (("text", "panel"), ("text", "field"), ("text", "ink"), ("soft", "panel"), ("label", "panel"), ("on-accent", "accent"), ("warn", "panel")):
                self.assertGreaterEqual(colors.contrast(page[ink], page[behind]), 4 if ink == "label" else 4.5, (t["id"], ink, behind))
        self.assertEqual(json.loads((self.folder / "settings.json").read_text())["accent"], t["accent"])

    def test_own_colors_and_older_settings(self):
        store.write_json(self.folder / "settings.json", {"accent": "#ff0000", "stream_name": "Mine", "game": {"max_alive": 12}})
        base = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, base, True); store.write_json(base / "brand.json", {"generic": True, "template": "dark"})
        with mock.patch.object(store, "BASE", base): e = engine.Engine(self.folder)
        shown = e.overlay_state()
        self.assertEqual((shown["accent"], shown["colors"]["second"], shown["colors"]["face"]), ("#ff0000", "#ff0000", "#0b0e0c"))
        self.assertEqual((e.settings["game"]["max_alive"], e.settings["game"]["max_waiting"], shown["show"]["name"]), (12, 500, False))
        e.update_settings({"colors": {"face": "#ffffff", "text": "#000000"}}); self.assertTrue(e.overlay_state()["colors"]["light"])
        for bad in ("red", "", "#12", "url(x)"):
            with self.assertRaises(ValueError): e.update_settings({"colors": {"face": bad}})
        with self.assertRaises(ValueError): e.act("template", {"id": "zzz"})

    def test_a_general_copy_starts_without_a_logo(self):
        base = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, base, True); png = b"\x89PNG\r\n\x1a\n"
        (base / "icon.png").write_bytes(png + b"app"); store.write_json(base / "brand.json", {"generic": True, "template": "dark"})
        with mock.patch.object(store, "BASE", base):
            e = engine.Engine(self.folder / "new"); e.save_settings(); self.assertEqual(colors.template(e.settings), "dark"); self.assertEqual(e.settings["stream_name"], "My Stream")
            self.assertFalse(e.overlay_state()["show"]["icon"])
            store.set_icon(e.folder, png + b"square"); self.assertEqual(store.logo(e.folder), png + b"square"); store.set_icon(e.folder, png + b"wide", "logo")
            self.assertTrue(e.overlay_state()["show"]["icon"]); self.assertEqual((store.icon(e.folder), store.logo(e.folder)), (png + b"square", png + b"wide"))
            store.set_icon(e.folder, b""); self.assertFalse(e.overlay_state()["show"]["icon"]); self.assertEqual(store.logo(e.folder), png + b"app")


class Certificates(unittest.TestCase):
    def test_context(self):
        pem = ssl.PEM_cert_to_DER_cert("-----BEGIN CERTIFICATE-----" + certs.LIST.read_text(encoding="utf-8").split("-----BEGIN CERTIFICATE-----")[1].split("-----END")[0] + "-----END CERTIFICATE-----")
        asked = []
        def stores(name):
            asked.append(name); return [(pem, "x509_asn", True), (pem, "x509_asn", {"1.3.6.1.5.5.7.3.1"}), (b"junk", "x509_asn", True), (b"junk", "x509_asn", {"1.2"}), (b"junk", "pkcs_7_asn", True)]
        with mock.patch.object(ssl, "enum_certificates", stores, create=True): made = certs.context()
        self.assertEqual(asked, ["ROOT"]); self.assertEqual((made.verify_mode, made.check_hostname), (ssl.CERT_REQUIRED, True))
        names = str([c["subject"] for c in made.get_ca_certs()])
        for name in ("ISRG Root X2", "GTS Root R4", "DigiCert Global Root G2"): self.assertIn(name, names)
        with mock.patch.object(ssl, "_create_default_https_context", None): certs.install(); self.assertIs(ssl._create_default_https_context, certs.context)


class Reports(unittest.TestCase):
    def relay(self, status, body):
        got = []
        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                got.append((self.headers, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(status); self.end_headers(); self.wfile.write(body)
            def log_message(self, *a): pass
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}/", got

    def test_sending(self):
        address, got = self.relay(200, b'{"ok": true}')
        reports.send(address, "1.2", "It broke é", "me", "details\udc00"); head, body = got[0]
        self.assertEqual(body, dict(what="It broke é", who="me", version="1.2", details="details?")); self.assertEqual((head["X-Stream-HQ"], head["User-Agent"]), ("1", "StreamHQLite"))
        with self.assertRaisesRegex(ValueError, "what happened"): reports.send(address, "1.2", "  ", "", "")
        self.assertEqual(len(got), 1)

    def test_not_sent(self):
        with self.assertRaisesRegex(ValueError, "by itself.*Copy"): reports.send("", "1.2", "x", "", "")
        for status, body, says in ((429, b"{}", "Too many"), (502, b"{}", "get through"), (200, b"<html>", "get through"), (200, b"[]", "get through"), (200, b"{}", "get through")):
            with self.assertRaisesRegex(ValueError, says + ".*Copy the report"): reports.send(self.relay(status, body)[0], "1.2", "x", "", "")
        with self.assertRaisesRegex(ValueError, "get through"): reports.send("http://127.0.0.1:9/", "1.2", "x", "", "")


class PhoneControl(Base):
    def setUp(self):
        super().setUp(); phone.HOST, phone.PORT = "127.0.0.1", 0  # no firewall question
        self.phone = phone.Phone(self.e); self.phone.set(True); self.addCleanup(self.phone.stop)

    def ask(self, path, key=None, body=None):
        request = urllib.request.Request(f"http://127.0.0.1:{self.phone.server.server_port}{path}", None if body is None else json.dumps(body).encode(),
                                         {} if key is None else {"X-Stream-HQ-Key": key})
        try:
            with urllib.request.urlopen(request, timeout=5) as reply: return reply.status, reply.read().decode()
        except urllib.error.HTTPError as error: return error.code, error.read().decode()

    def test_only_with_the_key_and_only_its_buttons(self):
        key = self.phone.key
        for path, given, body in (("/", None, None), ("/state", "wrong", None), ("/state", "\u00e9", None), ("/press/rewards", None, {}), (f"/press/rewards?key={key}", None, {}),
                                  ("/press/rules", key, dict(rows=[])), ("/press/profile_remove", key, {}), ("/press/look", key, {}), ("/press/prompt_save", key, {})):
            self.assertEqual(self.ask(path, given, body)[0], 403, path)
        for path in ("/api/state", "/api/report", "/overlay", "/api/quit"): self.assertEqual(self.ask(path, key)[0], 404)
        code, text = self.ask("/state", key); self.assertEqual(code, 200)
        self.assertNotIn(self.e.settings["game"]["token"], text); self.assertNotIn(key, text)

    def test_buttons(self):
        key = self.phone.key; press = lambda name, **body: self.ask("/press/" + name, key, body)[0]
        self.assertEqual(press("rewards", on=True), 400)
        self.assertEqual(press("profile", id="seven"), 200); self.assertEqual(press("profile", id="zzz"), 400)
        self.assertEqual(press("rewards", on=True), 200); self.assertTrue(self.e.rewards_on); self.assertEqual(press("send", action="xp", amount=10), 200)
        self.assertEqual(press("show", what="likes", on=False), 200); self.assertFalse(self.e.overlay_state()["show"]["likes"])
        self.assertEqual(press("show", what="token", on=False), 400)
        self.assertEqual(press("limit", most=15), 200); self.assertEqual(self.e.settings["game"]["max_alive"], 15); self.assertEqual(press("limit", most=900), 400)
        self.assertEqual(press("notice", on=True, text="BRB"), 200); self.assertEqual(self.e.settings["notice"], dict(on=True, text="BRB"))

    def test_home_network_comes_first(self):
        listed = [(0, 0, 0, "", (a, 0)) for a in ("100.73.1.2", "10.1.1.1", "127.0.0.1", "192.168.1.5")]
        # This computer's own address must not get into the list.
        with mock.patch.object(phone.socket, "getaddrinfo", return_value=listed), mock.patch.object(phone.socket, "socket", side_effect=OSError):
            found = phone.addresses()
        self.assertEqual(found[0], "192.168.1.5"); self.assertLess(found.index("10.1.1.1"), found.index("100.73.1.2")); self.assertNotIn("127.0.0.1", found)

    def test_new_link_and_off(self):
        old = self.phone.key; self.phone.set(True, new_key=True); self.assertEqual(self.ask("/state", old)[0], 403); self.assertEqual(self.ask("/state", self.phone.key)[0], 200)
        port = self.phone.server.server_port; self.phone.set(False)
        with self.assertRaises(OSError): urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2)
        self.assertEqual(self.phone.state()["links"], [])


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
