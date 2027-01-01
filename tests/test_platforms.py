"""Twitch and YouTube, alone and together with TikTok."""
import base64, hashlib, io, json, shutil, sys, tempfile, threading, time, unittest, zipfile
from pathlib import Path
from unittest import mock
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "app" / "program")]
import engine, fakes, packages, platforms, store, twitch, youtube
from test_lite import until, with_seven


class Base(unittest.TestCase):
    on = ("twitch",)

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.folder, True)
        self.e = engine.Engine(self.folder); self.addCleanup(self.e.stopping.set); self.n = 0
        self.use(*self.on)

    def use(self, *names): self.e.update_settings({"platforms": {p: p in names for p in platforms.NAMES}})
    def rows(self, *rows): self.e.act("rules", {"rows": [dict(enabled=True, trigger=t, value=v, action="@message", text=text, amount=1) for t, v, text in rows]})
    def shown(self, kind="message"): return [a["text"] for a in self.e.alerts if a["type"] == kind]
    def said(self): return [(e["who"], e["text"]) for e in self.e.events if e["kind"] in ("chat", "gift", "follow")]
    def send(self, kind, platform=None, user="1", name="Ann", **data): self.n += 1; self.e.on_platform(platform or self.on[0], kind, key=f"k{self.n}", user=user, name=name, handle=name.lower(), **data)


class TwitchOnly(Base):
    def test_youtube_handle(self):
        for typed, kept in (("nova.live", "@nova.live"), ("@Nova-1", "@Nova-1"), (" https://www.youtube.com/@nova/videos?x=1", "@nova"), ("", "")):
            self.e.update_settings({"youtube": {"channel": typed}}); self.assertEqual(self.e.settings["youtube"]["channel"], kept)
        self.e.update_settings({"youtube": {"channel": "@nova"}}); self.e.update_settings({"youtube": {"port": 8081}}); self.assertEqual(self.e.settings["youtube"]["channel"], "@nova")
        for wrong in ("two words", "youtube.com/channel/UCabc", "@"):
            with self.assertRaises(ValueError): self.e.update_settings({"youtube": {"channel": wrong}})

    def test_everything_about_the_others_is_gone(self):
        state, overlay = self.e.state(), self.e.overlay_state()
        self.assertEqual(list(state["stats"]), ["viewers", "followers", "subs", "bits"]); self.assertEqual([l["platform"] for l in state["links"]], ["twitch"])
        self.assertFalse(overlay["show"]["likes"]); self.assertEqual((overlay["goal"]["label"], overlay["platforms"]), ("Follower goal", ["twitch"]))
        self.assertEqual(state["available"]["triggers"], ["follow", "bits", "sub", "giftsub", "raid", "redeem"])
        self.e.on_event("gift", dict(giftName="Rose", diamondCount=1, giftType=0, userId="1")); self.e.on_status(True); self.e.on_status(False)
        self.assertEqual((self.e.session["coins"], self.said()), (0, [])); self.assertFalse([e for e in self.e.events if "TikFinity" in e["text"]])

    def test_rows_for_other_platforms_are_kept_but_not_shown(self):
        with_seven(self.e).update_settings({"profile": "seven"}); every = [r["id"] for r in self.e.rules()]
        shown = self.e.state()["rules"]; self.assertEqual([r["trigger"] for r in shown], ["follow", "bits", "sub", "giftsub", "raid"])
        self.e.act("rules", {"rows": shown[1:]}); self.assertEqual(sorted(r["id"] for r in self.e.rules()), sorted(set(every) - {shown[0]["id"]}))
        self.assertTrue(all(r["trigger"] in platforms.FIRST for r in self.e.settings["rules"] + self.e.settings["profile_rules"].get("seven", [])))  # older versions refuse the rest
        self.assertEqual({m["when"] for m in self.e.overlay_state()["gift_menu"]}, {"Cheer 100+ Bits", "Subscribe", "Gift a sub", "Raid with 5+"})
        self.use("tiktok"); self.assertIn("gift", [r["trigger"] for r in self.e.shown_rules()]); self.assertNotIn("bits", [r["trigger"] for r in self.e.shown_rules()])

    def test_what_viewers_do(self):
        self.rows(("bits", 100, "hundred"), ("bits", 1000, "{name} {count} thousand"), ("sub", "", "sub {name}"), ("giftsub", "", "gifted {count}"), ("raid", 10, "raid {count}"), ("redeem", "Hydrate", "{name} says {reward}"), ("follow", "", "hi {name}"))
        self.send("live"); self.send("bits", count=50); self.send("bits", count=150); self.send("bits", count=5000); self.send("sub", tier="1000"); self.send("giftsub", count=3, tier="1000", user="2", name="Bo")
        self.send("raid", count=5); self.send("raid", count=30); self.send("redeem", reward="hydrate"); self.send("redeem", reward="Other"); self.send("follow"); self.send("follow")
        self.assertEqual(self.shown(), ["hundred", "Ann 5,000 thousand", "sub Ann", "gifted 3", "raid 30", "Ann says hydrate", "hi Ann"])
        self.assertEqual({k: self.e.session[k] for k in ("subs", "bits", "followers")}, dict(subs=4, bits=5200, followers=1))
        self.assertEqual([t["text"] for t in self.e.top()], ["5,200 Bits, 1 sub", "3 subs"]); self.assertEqual(len(self.shown("bits")), 3)
        self.assertEqual({a["kind"] for a in self.e.alerts}, {"gift", "follow", "share", "message"})  # the only ones older designs know

    def test_commands_points_and_shared_chat(self):
        self.e.update_settings({"points": {"on": True, "chat": 10}}); row = dict(enabled=True, command="!hi", action="@message", text="hi {name}", all_wait=0, each_wait=0)
        self.e.act("commands", {"rows": [row, row | dict(command="!boss", viewer="twitch:ann", text="boss")]})
        self.send("chat", text="hello"); self.send("chat", text="!hi"); self.send("chat", text="!boss"); self.send("chat", text="!boss", name="Eve", user="9"); self.send("chat", text="!hi", home=False, name="Far", user="8")
        self.assertEqual(self.shown(), ["hi Ann", "boss"]); self.assertEqual(self.e.balance("twitch:1"), 10); self.assertEqual(len(self.said()), 5)
        self.send("bits", count=20); self.assertEqual(self.e.balance("twitch:1"), 30)

    def test_between_streams(self):
        self.send("follow"); self.assertEqual(self.e.session["followers"], 1); self.send("live"); self.assertEqual(self.e.session["followers"], 0)  # not part of this stream
        self.assertTrue(self.e.timer["running"]); self.send("viewers", count=7); self.send("sub"); self.assertEqual(self.e.session["viewers"], 7)
        self.send("offline"); self.assertEqual((self.e.live, self.e.timer["running"], self.e.session["viewers"], self.e.session["subs"]), (False, False, 0, 1))
        self.send("live"); self.assertEqual(self.e.session["subs"], 1); self.send("offline")  # a short drop keeps them
        self.e.session["heard"] -= engine.NEW_STREAM + 60; self.send("chat", text="anyone here?"); self.e.check_live(); self.assertEqual(self.e.session["subs"], 0)

    def test_a_lost_connection_is_not_an_end(self):
        self.e.on_link("twitch", True); self.send("live"); self.e.on_link("twitch", False); self.e.check_live(); self.assertTrue(self.e.live)
        self.e.heard_from["twitch"] -= 400; self.e.check_live(); self.assertFalse(self.e.live)
        self.e.on_link("twitch", True); self.send("live"); self.e.heard_from["twitch"] -= 400; self.e.check_live(); self.assertTrue(self.e.live)

    def test_hostile_values(self):
        for kind in ("bits", "sub", "giftsub", "raid", "redeem", "chat", "follow", "viewers"):
            self.e.on_platform("twitch", kind, user=None, name=None, handle=None, **({"text": None} if kind in ("chat", "redeem") else {"count": "x"} if kind not in ("follow", "sub") else {}))
        for bad in ({"platforms": {p: False for p in platforms.NAMES}}, {"youtube": {"port": "x"}}, {"alerts": {"min_bits": -1}}):
            with self.assertRaises(ValueError): self.e.update_settings(bad)
        for bad in (("redeem", ""), ("bits", 0), ("superchat", 12), ("nope", 1)):
            with self.assertRaises(ValueError): self.rows((*bad, "x"))


class YouTubeOnly(Base):
    on = ("youtube",)

    def test_counts_and_words(self):
        self.rows(("superchat", 1, "any"), ("superchat", 4, "{name} {amount}"), ("member", "", "welcome"), ("likes", 10, "ten"))
        self.send("live"); self.send("likes", count=25, broadcast="b"); self.assertEqual(self.e.overlay_state()["likes"], 25); self.assertEqual(self.shown(), [])
        self.send("likes", count=31, broadcast="b"); self.send("likes", count=29, broadcast="b"); self.send("likes", count=31, broadcast="b")
        self.send("superchat", level=2, amount="$2.00"); self.send("superchat", level=5, amount="¥5,000"); self.send("member")
        self.assertEqual(self.shown(), ["ten", "any", "Ann ¥5,000", "welcome"])
        self.assertEqual(list(self.e.state()["stats"]), ["viewers", "likes", "followers", "subs", "superchats"]); self.assertEqual(self.e.overlay_state()["gift_menu"][0]["when"], "Every 10 likes")


class Together(Base):
    on = ("twitch", "tiktok", "youtube")

    def test_added_up_and_told_apart(self):
        self.rows(("likes", 100, "hundred")); tiktok = self.e.on_event
        tiktok("roomUser", dict(viewerCount=10)); self.send("viewers", "twitch", count=5); self.send("viewers", "youtube", count=2); self.assertEqual(self.e.session["viewers"], 17)
        tiktok("like", dict(userId="1", likeCount=60, totalLikeCount=60, msgId="a")); self.send("likes", "youtube", count=0, broadcast="b"); self.send("likes", "youtube", count=45, broadcast="b")
        self.assertEqual((self.e.overlay_state()["likes"], self.shown()), (105, ["hundred"]))
        tiktok("streamEnd", {}); self.assertTrue(self.e.live); self.assertTrue(self.e.timer["running"]); self.assertEqual(self.e.session["viewers"], 7)
        self.send("offline", "twitch"); self.send("offline", "youtube"); self.assertFalse(self.e.live); self.assertFalse(self.e.timer["running"])

    def test_same_name_and_number_elsewhere_is_someone_else(self):
        self.e.act("commands", {"rows": [dict(enabled=True, command="!boss", action="@message", text="boss", all_wait=0, each_wait=0, viewer="tiktok:ann")]})
        self.e.on_event("follow", dict(userId="1", nickname="Ann")); self.send("follow", "twitch"); self.assertEqual(self.e.session["followers"], 2)
        self.send("chat", "twitch", text="!boss"); self.assertEqual(self.shown(), []); self.e.on_event("chat", dict(comment="!boss", userId="1", uniqueId="Ann", nickname="Ann")); self.assertEqual(self.shown(), ["boss"])
        self.assertEqual([e["tag"] for e in self.e.events if e["kind"] == "chat"], ["Twitch", "TikTok"])

    def test_a_platform_that_is_switched_off_lets_go(self):
        self.send("viewers", "twitch", count=5); self.use("tiktok"); self.assertIsNone(self.e.live); self.assertEqual(self.e.session["viewers"], 0)
        self.send("bits", "twitch", count=5); self.assertEqual(self.e.session["bits"], 0)


class Before(unittest.TestCase):
    def test_people_from_before_stay_on_tiktok(self):
        folder = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, folder, True); old = store.default_settings()
        for key in ("platforms", "platform_rules", "youtube"): del old[key]
        old["profiles"].append(dict(store.SEVEN)); old["profile"] = "seven"; old["alerts"] = {k: old["alerts"][k] for k in ("follow", "gift", "share", "min_coins", "seconds")}
        store.write_json(folder / "settings.json", old); store.write_json(folder / "session.json", dict(session=dict(heard=time.time(), coins=9, supporters={"1": dict(name="A", coins=9)})))
        e = engine.Engine(folder); state = e.state()
        self.assertEqual([p for p, on in e.settings["platforms"].items() if on], ["tiktok"]); self.assertEqual(state["rules"], old["rules"]); self.assertEqual(e.overlay_state()["goal"]["label"], "Like goal")
        self.assertEqual(list(state["stats"]), ["viewers", "likes", "followers", "shares", "gifts", "coins"]); self.assertEqual(state["top"][0]["text"], "9 coins"); self.assertEqual(state["links"][0]["text"], "Open TikFinity to connect")
        e.on_event("gift", dict(giftName="Rose", diamondCount=1, giftType=0, userId="1", nickname="A")); self.assertEqual(e.top()[0]["text"], "10 coins"); self.assertEqual(e.events[-1]["tag"], "")

    def test_packages_carry_the_rows(self):
        made, other = (engine.Engine(Path(tempfile.mkdtemp())) for _ in range(2))
        for e in (made, other): self.addCleanup(shutil.rmtree, e.folder, True); e.update_settings({"platforms": {"twitch": True}})
        made.act("rules", {"rows": [dict(enabled=True, trigger=t, value=v, action="@message", text="x", amount=1) for t, v in (("bits", 5), ("follow", ""))]})
        _, data = packages.make(made); info = json.loads(zipfile.ZipFile(io.BytesIO(data)).read("package.json")); self.assertEqual([r["trigger"] for r in info["rules"]], ["follow"])
        packages.add(other, *packages.read(data)); self.assertEqual([r["trigger"] for r in other.shown_rules()], ["follow", "bits"])

    def test_a_first_choice_without_likes(self):
        e = engine.Engine(Path(tempfile.mkdtemp())); self.addCleanup(shutil.rmtree, e.folder, True); e.update_settings({"welcomed": True, "platforms": {"tiktok": False, "twitch": True}})
        show = e.overlay_state()["show"]; self.assertEqual([k for k in ("viewers", "likes", "followers", "timer") if show[k]], ["viewers", "followers", "timer"])


class TwitchLink(Base):
    def setUp(self):
        super().setUp(); self.t = fakes.Twitch(); self.addCleanup(self.t.close); web = f"http://127.0.0.1:{self.t.web.server_port}"
        for name, value in dict(SIGN_IN=web + "/id", API=web + "/helix", EVENTS=f"ws://127.0.0.1:{self.t.feed.server_address[1]}/ws", CHECK=0).items():
            p = mock.patch.object(twitch, name, value); p.start(); self.addCleanup(p.stop)
        self.link = self.start()

    def start(self):
        link = twitch.Twitch(self.e, "public"); self.e.sources = {"twitch": link}; self.addCleanup(link.stop); link.start(); return link

    def sign_in(self):
        self.link.connect(); self.assertEqual(self.link.state()["code"]["code"], "ABCD-EFGH"); self.t.approved = True
        self.assertTrue(until(lambda: self.e.links.get("twitch")))

    def alive(self): self.t.feed.send(dict(metadata=dict(message_type="session_keepalive"), payload={}))

    def test_sign_in_listen_and_disconnect(self):
        self.sign_in(); self.assertEqual(self.link.state()["login"], "nova_live"); self.assertEqual({a["type"] for a in self.t.asked}, set(twitch.LISTEN))
        self.assertEqual(next(a for a in self.t.asked if a["type"] == "channel.follow"), dict(type="channel.follow", version="2", condition=dict(broadcaster_user_id="42", moderator_user_id="42"), transport=dict(method="websocket", session_id="s1")))
        who = dict(user_id="7", user_name="Ann", user_login="ann"); chat = lambda text, **more: self.t.event("channel.chat.message", chatter_user_id="7", chatter_user_name="Ann", chatter_user_login="ann", message=dict(text=text), **more)
        self.t.event("stream.online"); chat("hi"); self.t.event("channel.follow", key="same", **who); self.t.event("channel.follow", key="same", **who)
        self.t.event("channel.subscribe", tier="1000", is_gift=False, **who); self.t.event("channel.subscribe", tier="1000", is_gift=True, **who); self.t.event("channel.subscription.gift", total=5, tier="1000", user_id=None, user_name=None, user_login=None, is_anonymous=True)
        self.t.event("channel.subscription.message", tier="1000", cumulative_months=6, message=dict(text="love it"), **who); self.t.event("channel.cheer", bits=100, message="Cheer100", **who)
        self.t.event("channel.bits.use", bits=100, type="cheer", **who); self.t.event("channel.bits.use", bits=30, type="power_up", **who); self.t.event("channel.raid", from_broadcaster_user_id="5", from_broadcaster_user_name="Bo", from_broadcaster_user_login="bo", viewers=12)
        self.t.event("channel.channel_points_custom_reward_redemption.add", user_input="", reward=dict(title="Hydrate"), **who)
        self.assertTrue(until(lambda: len(self.said()) == 9))
        self.assertEqual([t for _, t in self.said()], ["hi", "followed", "subscribed", "gifted 5 subs", "subscribed for 6 months: love it", "cheered 100 Bits", "cheered 30 Bits", "raided with 12 viewers", "used Hydrate"])
        self.assertEqual((self.said()[3][0], self.e.session["subs"], self.e.session["bits"], self.e.live), ("Anonymous", 7, 130, True))
        self.t.stream = dict(viewer_count=33); self.alive(); self.assertTrue(until(lambda: self.e.session["viewers"] == 33)); self.assertFalse([h for h in self.t.feed.heard if h[0] != 10])  # Twitch hangs up on anything but a pong
        self.t.event("stream.offline"); self.assertTrue(until(lambda: self.e.live is False)); self.alive(); time.sleep(.3); self.assertFalse(self.e.live)  # the list still has it
        text = json.dumps([self.e.state(), self.e.overlay_state(), self.link.state()]); self.assertNotIn(self.t.access + '"', text); self.assertNotIn(b"refresh", packages.make(self.e)[1])
        self.link.disconnect(); self.assertEqual(self.t.revoked, [self.t.access]); self.assertFalse((self.folder / "twitch.json").exists()); self.assertTrue(until(lambda: not self.e.links["twitch"])); self.assertFalse(self.link.state()["signed_in"])

    def test_viewer_list_lags_behind_the_start_and_end(self):
        self.sign_in(); self.t.event("stream.online"); self.assertTrue(until(lambda: self.e.live)); self.alive(); self.alive(); time.sleep(.3); self.assertTrue(self.e.live)
        self.link.online_at -= 400; self.alive(); self.assertTrue(until(lambda: self.link.empty == 1)); self.assertTrue(self.e.live); self.alive(); self.assertTrue(until(lambda: self.e.live is False))

    def test_pass_is_renewed_without_losing_the_connection(self):
        self.sign_in(); self.t.access = "other"; self.t.stream = dict(viewer_count=4); self.alive(); self.assertTrue(until(lambda: self.e.session["viewers"] == 4)); self.assertEqual(len(self.t.feed.clients), 1)
        self.assertEqual(json.loads((self.folder / "twitch.json").read_text())["refresh"], self.t.refresh_code); self.alive(); time.sleep(.2); self.assertTrue(self.e.links["twitch"])

    def test_moves_to_a_new_address_and_keeps_what_came_last(self):
        self.sign_in(); first = len(self.t.asked); address = twitch.EVENTS
        self.t.feed.send(dict(metadata=dict(message_type="session_reconnect"), payload=dict(session=dict(reconnect_url=address + "?next=1"))))
        self.t.feed.clients[0].sendall(fakes.frame(json.dumps(dict(metadata=dict(message_type="notification", message_id="late"), payload=dict(subscription=dict(type="channel.follow"), event=dict(user_id="1", user_name="Late"))))))
        self.assertTrue(until(lambda: len(self.t.feed.clients) == 2 and self.said() == [("Late", "followed")])); time.sleep(1.2)
        self.t.event("channel.follow", user_id="2", user_name="Next"); self.assertTrue(until(lambda: len(self.said()) == 2)); self.assertEqual(len(self.t.asked), first); self.assertTrue(self.e.links["twitch"])

    def test_comes_back_after_a_drop_and_a_restart(self):
        self.sign_in(); self.t.feed.clients[0].shutdown(2); self.assertTrue(until(lambda: len(self.t.feed.clients) == 2 and self.e.links["twitch"], 12))
        self.link.stop(); self.e.stopping.set(); self.link.join(8); self.e = engine.Engine(self.folder); self.addCleanup(self.e.stopping.set); self.use("twitch"); self.start(); self.assertTrue(until(lambda: self.e.links.get("twitch")))

    def test_not_an_affiliate(self):
        self.t.refused = ("channel.channel_points_custom_reward_redemption.add",); self.sign_in(); self.assertEqual(self.link.state()["missing"], list(self.t.refused))

    def test_approval_taken_back(self):
        self.sign_in(); self.t.feed.send(dict(metadata=dict(message_type="revocation"), payload=dict(subscription=dict(type="channel.follow", status="authorization_revoked"))))
        self.assertTrue(until(lambda: "approval again" in self.link.state()["text"])); self.assertFalse(self.link.state()["signed_in"])

    def test_only_goes_to_twitch(self):
        with self.assertRaises(OSError): self.link.open("ws://evil.example/ws")
        with mock.patch.object(twitch, "EVENTS", "wss://eventsub.wss.twitch.tv/ws"):
            for bad in ("ws://eventsub.wss.twitch.tv/ws", "wss://twitch.tv.evil.example/ws"):
                with self.assertRaises(OSError): self.link.open(bad)
        other = twitch.Twitch(self.e, "")
        with self.assertRaises(ValueError): other.connect()


class YouTubeLink(Base):
    on = ("youtube",)

    def begin(self, password="", lock=None, known=True, signed_in=True):
        def answer(m):
            if m["request"] == "Authenticate": return dict(id=m["id"], status="ok" if m["authentication"] == lock else "error")
            if m["request"] == "Subscribe": return dict(id=m["id"], status="ok" if known or "JewelsGifted" not in m["events"]["YouTube"] else "error")
            return dict(id=m["id"], status="ok", connected=["twitch"] + ["youtube"] * signed_in)
        self.bot = fakes.Talker(lambda: dict(request="Hello", **({"authentication": dict(salt="s", challenge="c")} if lock else {})), answer); self.addCleanup(self.bot.server_close); self.addCleanup(self.bot.shutdown)
        self.e.update_settings({"youtube": {"port": self.bot.server_address[1], "password": password}})
        self.link = youtube.YouTube(self.e, retry=.2); self.e.sources = {"youtube": self.link}; self.link.start(); self.addCleanup(self.link.stop)

    def event(self, kind, **data): self.bot.send(dict(event=dict(source="YouTube", type=kind), data=data))

    def test_events(self):
        self.begin(known=False); self.assertTrue(until(lambda: self.e.links.get("youtube"))); user = dict(id="u", name="@ann", login=None); show = dict(id="b", status="live")
        self.event("BroadcastStarted", broadcast=show); self.event("StatisticsUpdated", broadcast=show, concurrentViewers=8, likeCount=3); self.event("Message", user=user, message="hey", eventId="1"); self.event("Message", user=user, message="hey", eventId="1")
        self.event("SuperChat", user=user, amount="$5.00", tier=3, message="gg", eventId="2"); self.event("NewSponsor", user=user, eventId="3"); self.event("MembershipGift", user=user, count=5, eventId="4"); self.event("NewSubscriber", user=user); self.event("JewelsGifted", user=user, jewelsAmount=50, eventId="5"); self.event("Message", user=None, message=None)
        self.assertTrue(until(lambda: len(self.said()) == 6)); self.assertEqual([t for _, t in self.said()], ["hey", "sent $5.00: gg", "is a member", "gifted 5 memberships", "subscribed", "sent a gift worth 50 Jewels"])
        self.assertEqual((self.e.session["viewers"], self.e.likes(), self.e.session["subs"], self.e.live), (8, 3, 6, True)); self.event("BroadcastEnded", broadcast=show); self.assertTrue(until(lambda: self.e.live is False))

    def test_password(self):
        code = lambda t: base64.b64encode(hashlib.sha256(t.encode()).digest()).decode(); self.begin(lock=code(code("pw" + "s") + "c"))
        self.assertTrue(until(lambda: "asks for a password" in self.link.text)); self.e.update_settings({"youtube": {"password": "no"}}); self.link.stop(); self.assertTrue(until(lambda: "didn't accept the password" in self.link.text))
        self.e.update_settings({"youtube": {"password": "pw"}}); self.link.stop(); self.assertTrue(until(lambda: self.e.links.get("youtube")))

    def test_not_signed_in(self):
        self.begin(signed_in=False); self.assertTrue(until(lambda: "not signed in" in self.link.text)); self.assertEqual(self.e.link_list()[0]["text"], "YouTube needs you, see Setup")


if __name__ == "__main__":
    unittest.main()
