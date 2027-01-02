"""The Minecraft add-on, against a pretend server that speaks the remote console's protocol."""
import json, os, re, shutil, socketserver, struct, sys, threading, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_lite import Base, addons, engine, packages, store, until
import panels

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


FAKE_SERVER = """
import os, socketserver, struct, threading
class H(socketserver.StreamRequestHandler):
    def handle(self):
        while head := self.rfile.read(4):
            body = self.rfile.read(struct.unpack("<i", head)[0]); number, kind = struct.unpack("<ii", body[:8])
            self.wfile.write(struct.pack("<iii", 10, number, 2 if kind == 3 else 0) + b"\\0\\0")
            if body[8:-2] == b"stop": self.wfile.flush(); os._exit(0)
socketserver.TCPServer.allow_reuse_address = True
s = socketserver.ThreadingTCPServer(("127.0.0.1", 25580), H)
print("RCON running on 127.0.0.1:25580", flush=True); s.serve_forever()
"""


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
        with self.assertRaisesRegex(addons.Hold, "Make my world"): self.link.status()

    # ---------- the world's own buttons ----------
    def panel(self):
        self.e.act("profile_add", dict(name="Minecraft", kind="addon:minecraft")); self.e.panels = panels.Panels(self.e)
        return self.e.panels

    def fake_mojang(self, world, version="26.4.1"):
        """Downloads without the internet, and a server that is a small Python program."""
        world.newest = lambda: dict(id=version, javaVersion=dict(component="java-x"), downloads=dict(server=dict(url="jar", sha1="")))
        world.fetch = lambda url, sha1="": FAKE_SERVER.encode()

        def get_java(component, place):
            (place / "bin").mkdir(parents=True, exist_ok=True); java = place / "bin/java"
            java.write_text(f"#!/bin/sh\nexec {sys.executable} server.jar\n"); java.chmod(0o755)
        world.get_java = get_java

    @unittest.skipIf(os.name == "nt", "the pretend Java is a shell script")
    def test_makes_starts_and_stops_its_world(self):
        self.options.unlink(); p = self.panel(); w = p.current().world; self.fake_mojang(type(p.current()).__init__.__globals__["world"])
        self.assertEqual([b["id"] for b in p.state()["buttons"]], ["make"]); self.assertIn("minecraft.net", p.state()["link"][1])
        with self.assertRaisesRegex(ValueError, "Tick the box"): p.press("make", False)
        self.assertFalse((self.folder / "Minecraft/world").exists())
        p.press("make", True); self.addCleanup(lambda: w.process and w.process.kill())
        self.assertTrue(until(lambda: p.state()["status"] == "ready"), p.state()); self.assertEqual(p.state()["copy"], "localhost:25570")
        home = self.folder / "Minecraft/world"; self.assertIn("eula=true", (home / "eula.txt").read_text()); self.assertIn("white-list=false", (home / "server.properties").read_text())
        with self.assertRaisesRegex(ValueError, "Stop the world"): p.press("start", False)
        p.press("stop", False); self.assertTrue(until(lambda: "closed" in p.state()["text"])); self.assertEqual(p.state()["status"], "")
        type(p.current()).__init__.__globals__["world"].newest = lambda: dict(id="26.5", javaVersion=dict(component="java-x"), downloads=dict(server=dict(url="jar", sha1="")))
        (home / "test-world").mkdir(); (home / "test-world/level.dat").write_text("mine")
        p.press("start", False); self.assertTrue(until(lambda: w.newer == "26.5" and p.state()["status"] == "ready")); p.close(); self.assertTrue(until(lambda: "update" in [b["id"] for b in p.state()["buttons"]]))
        p.press("update", False); self.assertTrue(until(lambda: "26.5" in p.state()["text"] and not w.busy)); self.assertEqual((home / "test-world before 26.5/level.dat").read_text(), "mine")
        (home / "server.jar").write_text("raise SystemExit('ERROR: no')"); p.press("start", False); self.assertTrue(until(lambda: "closed by itself" in p.state()["text"])); self.assertEqual(p.state()["buttons"][0]["id"], "start")

    @unittest.skipIf(os.name == "nt", "the pretend Java is a shell script")
    def test_one_press_brings_the_first_test_world_in(self):
        import subprocess
        for opened, known in ((False, True), (True, True), (False, False)):
            with self.subTest(opened=opened, known=known):
                old = self.folder / "old test"; old.mkdir(); (old / "Start test world.cmd").write_text("x"); (old / "test-world").mkdir(); (old / "test-world/level.dat").write_text("mine")
                (old / "server.properties").write_text("enable-rcon=true\nrcon.port=25580\nrcon.password=x\nwhite-list=true\n"); (old / "fake.py").write_text(FAKE_SERVER)
                shutil.rmtree(self.folder / "Minecraft/world", ignore_errors=True); self.options.unlink(missing_ok=True)
                if known: self.options.write_text(f"server_folder={old}\n")
                running = subprocess.Popen([sys.executable, "fake.py"], cwd=old, stdout=subprocess.DEVNULL) if opened else None
                if opened: self.addCleanup(running.kill); time.sleep(1)
                p = self.panel(); module = type(p.current()).__init__.__globals__["world"]; self.fake_mojang(module); module.OLD_PLACE = old; w = p.current().world
                self.assertEqual([b["id"] for b in p.state()["buttons"]], ["move"]); self.assertNotEqual(p.state()["status"], "ready")
                p.press("move", False); self.addCleanup(lambda w=w: w.process and w.process.kill())
                self.assertTrue(until(lambda: p.state()["status"] == "ready", 15), p.state()); self.assertFalse(old.exists())
                if opened: self.assertIsNotNone(running.wait(2))
                self.assertEqual((self.folder / "Minecraft/world/test-world/level.dat").read_text(), "mine"); self.assertEqual(p.current().link.choices()["server_folder"], "world")
                self.assertIn("white-list=false", (self.folder / "Minecraft/world/server.properties").read_text()); p.close(); self.assertTrue(until(lambda: not w.running()))
                self.e.update_settings({"profile": "general"}); self.e.act("profile_remove", dict(id=self.e.settings["profiles"][-1]["id"]))

    def test_a_folder_that_is_gone_or_half_made_means_a_fresh_start(self):
        self.options.write_text(f"server_folder={self.folder / 'deleted'}\n"); p = self.panel(); w = type(p.current()).__init__.__globals__["world"]
        w.OLD_PLACE = self.folder / "half"; w.OLD_PLACE.mkdir(); self.assertEqual([b["id"] for b in p.state()["buttons"]], ["make"])

    def test_leaves_the_users_own_server_alone(self):
        p = self.panel(); self.assertEqual(p.state()["buttons"], []); self.assertIn("your own server", p.state()["text"])
        for button in ("move", "start", "update"): p.press(button, True)
        self.assertTrue(until(lambda: not p.current().world.busy)); self.assertTrue(self.properties.exists()); self.assertIsNone(p.current().world.process)

    def test_a_failed_download_leaves_nothing_half_made(self):
        self.options.unlink(); p = self.panel()
        def broken(): raise OSError("no internet")
        type(p.current()).__init__.__globals__["world"].newest = broken; p.press("make", True)
        self.assertTrue(until(lambda: p.state()["status"] == "problem")); self.assertIn("no internet", p.state()["text"]); self.assertEqual(p.state()["buttons"][0]["id"], "make"); self.assertFalse((self.folder / "Minecraft/world").exists())

    def test_only_its_own_profile_has_the_buttons(self):
        p = self.panel(); self.assertTrue(p.state()); self.e.update_settings({"profile": "seven"}); self.assertIsNone(p.state())
        with self.assertRaises(ValueError): p.press("start", False)

    def test_shared_packages_keep_the_server_private(self):
        self.e.act("profile_add", dict(name="Minecraft", kind="addon:minecraft"))
        data = packages.make(self.e)[1]; self.assertNotIn(b"options.txt", data); self.assertNotIn(b"my server", data)

    def test_nothing_private_or_from_other_games(self):
        for path in [p for p in SOURCE.rglob("*") if p.is_file() and "__pycache__" not in p.parts]:
            for word in (b"a777", b"avarice", b"hollow", b"7 days", b"usarm"): self.assertNotIn(word, path.read_bytes().lower(), path)


del Base
if __name__ == "__main__":
    unittest.main()
