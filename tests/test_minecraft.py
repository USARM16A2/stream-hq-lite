"""The Minecraft add-on, against a pretend server that speaks the remote console's protocol."""
import json, re, socketserver, struct, sys, threading, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_lite import Base, addons, engine, packages, store, until

SOURCE = Path(__file__).resolve().parent.parent / "addons" / "minecraft"


def bundle():
    import io, zipfile
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for path in SOURCE.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts: z.write(path, path.relative_to(SOURCE).as_posix())
    return out.getvalue()


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True

    def __init__(self, password):
        self.password, self.log, self.online, self.health, self.mobs, self.open, self.peaceful, self.drop = password, [], ["Steve_1"], 20.0, 0, True, False, ""
        super().__init__(("127.0.0.1", 0), self.Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def run(self, text):
        self.log.append(text)
        if text == "list": return f"There are {len(self.online)} of a max of 5 players online: {', '.join(self.online)}"
        if text.startswith("data get"): return f"Steve_1 has the following entity data: {self.health}f"
        if text.startswith("execute if entity"): return f"Test passed. Count: {self.mobs}" if self.mobs else "Test failed"
        if "summon" in text:
            if "if block" in text and not self.open: return ""
            if self.peaceful: return ""  # what 26.4.1 really does inside execute
            self.mobs += 1; return "Summoned new Mob"
        if text.startswith("give"): return "Unknown item" if "nope" in text else "Gave 3 [Bread] to Steve_1"
        if text == "difficulty": return "The difficulty is Peaceful" if self.peaceful else "The difficulty is Easy"
        if text.startswith("weather"): return "Set the weather to rain"
        return ""

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            stream, known = self.request.makefile("rb"), False
            reply = lambda number, kind, text: self.request.sendall(struct.pack("<iii", len(text.encode()) + 10, number, kind) + text.encode() + b"\0\0")
            while head := stream.read(4):
                body = stream.read(struct.unpack("<i", head)[0]); number, kind = struct.unpack("<ii", body[:8]); text = body[8:-2].decode("ascii")
                if kind == 3:
                    known = text == self.server.password; reply(number if known else -1, 2, "")
                elif not known: reply(-1, 2, "")
                else:
                    answer = self.server.run(text)
                    if self.server.drop and self.server.drop in text: return
                    reply(number, 0, answer)


class Minecraft(Base):
    def setUp(self):
        super().setUp()
        self.mc = Server("pass=word"); self.addCleanup(self.mc.server_close); self.addCleanup(self.mc.shutdown)
        place = self.folder / "my server"; place.mkdir(); (self.folder / "Minecraft").mkdir()
        self.properties = place / "server.properties"; self.options = self.folder / "Minecraft/options.txt"
        self.properties.write_text(f"#Minecraft server properties\nenable-rcon=true\nrcon.password=pass\\=word\nrcon.port={self.mc.server_address[1]}\nserver-ip=\n")
        self.options.write_text(f"server_folder={place}\n")
        addons.install(self.folder, bundle())
        self.addon = addons.load(self.folder, "minecraft"); self.link = self.addon.module().Link(self.addon.folder); self.addCleanup(self.link.close)

    def summons(self):
        return [c for c in self.mc.log if "summon" in c]

    def test_gifts_reach_minecraft_and_nothing_else(self):
        self.e.act("profile_add", dict(name="Minecraft", kind="addon:minecraft"))
        self.e.act("rules", dict(rows=[store.rule("gift", "Rose", "spawn:zombie", 2), store.rule("follow", "", "item:bread", 3), store.rule("share", "", "weather:rain", 2)]))
        with self.assertRaises(ValueError): self.e.act("rules", dict(rows=[store.rule("gift", "Rose", "xp", 1)]))
        self.e.set_rewards(True); threading.Thread(target=self.e.run_game, daemon=True).start()
        self.gift(); self.e.on_event("follow", dict(userId="f", nickname="F")); self.e.on_event("share", dict(userId="f", nickname="F"))
        self.assertTrue(until(lambda: len(self.summons()) == 2 and not self.e.queue), (self.mc.log, self.e.game_status))
        self.assertIn("give Steve_1 minecraft:bread 3", self.mc.log); self.assertIn("weather rain 240s", self.mc.log)
        self.assertIn('CustomName:"Vi ewer"', self.summons()[0]); self.assertEqual(self.world.log, [])  # 7 Days to Die heard nothing
        self.assertIn("Playing as Steve_1", self.e.game_status["text"])
        self.gift(); self.e.update_settings({"profile": "seven"}); self.assertEqual(self.e.state()["queue"], [])

    def test_names_cannot_become_commands(self):
        self.assertEqual(self.link.deliver("spawn:zombie", 1, 'A"}\\ \n/op é 😀'), 1)
        self.assertTrue(self.summons()[0].endswith('CustomName:"A\\u0022}\\u005c /op \\u00e9 \\U0001f600",CustomNameVisible:1b}'), self.summons())
        self.link.say('x"},{"selector":"@a'); self.assertIn('{text:"x\\u0022},{\\u0022selector', self.mc.log[-1])

    def test_waits(self):
        def holds(words, action="spawn:zombie"):
            with self.assertRaisesRegex(addons.Hold, words): self.link.deliver(action, 1, "x")
        self.mc.health = 0.0; holds("respawn", "item:bread"); self.mc.health = 20.0
        self.mc.mobs = 25; holds("room"); self.mc.mobs = 24; self.assertEqual(self.link.deliver("spawn:zombie", 4, "x"), 1)
        self.mc.mobs, self.mc.peaceful = 0, True; holds("Peaceful"); self.mc.peaceful = False
        self.mc.online = []; holds("join"); self.mc.online = ["Steve_1", "Alex"]; holds("More than one")
        self.options.write_text(self.options.read_text() + "player=steve_1\n"); self.assertEqual(self.link.deliver("item:bread", 3, "x"), 3)

    def test_spawns_even_without_open_ground(self):
        self.mc.open = False; self.assertEqual(self.link.deliver("spawn:random", 3, "x"), 3); self.assertEqual(self.mc.mobs, 3)

    def test_a_lost_answer_is_never_repeated(self):
        self.mc.drop = "give"
        with self.assertRaises(addons.Uncertain): self.link.deliver("item:bread", 1, "x")
        self.mc.drop = "summon"; self.assertEqual(self.link.deliver("spawn:zombie", 3, "x"), 1)
        self.mc.drop = "list"
        with self.assertRaises(addons.Hold): self.link.deliver("item:bread", 1, "x")
        self.mc.drop = ""; self.assertEqual(self.link.deliver("item:bread", 1, "x"), 1)  # connects again by itself

    def test_says_what_is_missing(self):
        good = self.properties.read_text()
        for text, words in ((good.replace("=true", "=false"), "console is off"), (good.replace("=pass", "=other"), "refused the password"), (re.sub(r"port=\d+", "port=1", good), "Start it first")):
            self.properties.write_text(text); self.link.close()
            with self.assertRaisesRegex(addons.Hold, words): self.link.status()
        self.options.unlink()
        with self.assertRaisesRegex(addons.Hold, "Make a test world"): self.link.status()

    def test_shared_packages_keep_the_server_private(self):
        self.e.act("profile_add", dict(name="Minecraft", kind="addon:minecraft"))
        data = packages.make(self.e)[1]; self.assertNotIn(b"options.txt", data); self.assertNotIn(b"my server", data)

    def test_nothing_private_or_from_other_games(self):
        for path in [p for p in SOURCE.rglob("*") if p.is_file() and "__pycache__" not in p.parts]:
            for word in (b"a777", b"avarice", b"hollow", b"7 days", b"usarm"): self.assertNotIn(word, path.read_bytes().lower(), path)


del Base
if __name__ == "__main__":
    unittest.main()
