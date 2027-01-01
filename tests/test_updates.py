"""Runs the real app through updating, a broken update, going back and bad files."""
import functools, hashlib, http.server, io, json, os, shutil, subprocess, sys, tempfile, threading, time, unittest, urllib.error, urllib.request, zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
PORT = 18991


def bundle(version, change=None, extra=None, label=None, address=""):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("update.json", json.dumps({"version": label or version, "notes": ["Better"]}))
        for path in (ROOT / "app/program").rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                name, data = path.relative_to(ROOT / "app/program").as_posix(), path.read_bytes()
                if name == "version.json":
                    data = json.dumps({"version": version, "notes": [], "address": address}).encode()
                z.writestr("program/" + name, (change or {}).get(name, data))
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return out.getvalue()


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.web = self.tmp / "web"; self.web.mkdir()
        shutil.copytree(ROOT / "app", self.tmp / "app dir")
        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a): pass
        self.host = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(self.web)))
        threading.Thread(target=self.host.serve_forever, daemon=True).start()
        self.address = f"http://127.0.0.1:{self.host.server_port}/latest.json"  # never the real one
        (self.tmp / "app dir/program/version.json").write_text(json.dumps(
            json.loads((ROOT / "app/program/version.json").read_text()) | {"address": self.address}))
        self.built = json.loads((ROOT / "app/program/version.json").read_text())["version"]
        (self.tmp / "data").mkdir()  # someone who already has the 7 Days to Die profile
        (self.tmp / "data/settings.json").write_text(json.dumps({"profiles": [{"id": "general", "name": "General", "kind": "general"}, {"id": "seven", "name": "7 Days to Die", "kind": "seven"}]}))
        self.start()

    def bundle(self, version, *rest, **more): return bundle(version, *rest, address=self.address, **more)

    def tearDown(self):
        try: self.post("quit")
        except OSError: pass
        self.host.shutdown(); self.host.server_close(); time.sleep(1); shutil.rmtree(self.tmp, ignore_errors=True)

    def start(self):
        env = {**os.environ, "STREAMHQ_LITE_DATA": str(self.tmp / "data"), "STREAMHQ_LITE_PORT": str(PORT), "STREAMHQ_LITE_NO_WINDOW": "1"}
        self.process = subprocess.Popen([sys.executable, "-I", "-B", str(self.tmp / "app dir/launch.py")], env=env)
        self.addCleanup(self.process.wait)
        self.wait(None)

    def ask(self, path, data=None):
        return urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/{path}", data, {"X-Stream-HQ": "1"}), timeout=25).read()

    def post(self, name, data=b"{}"): return self.ask("api/" + name, data)
    def state(self): return json.loads(self.ask("api/state"))

    def wait(self, version, seconds=20):
        end = time.time() + seconds
        while time.time() < end:
            try:
                if version in (None, self.state()["updates"]["version"]): return
            except OSError: pass
            time.sleep(.2)
        self.fail(f"never reached {version}; log: " + (self.tmp / "data/log.txt").read_text()[-1500:])

    def made(self):
        """What the user made, as the app shows it in their own profile."""
        own = next(p["id"] for p in self.state()["settings"]["profiles"] if p["name"] == "Mine")
        self.post("settings", json.dumps({"profile": own}).encode()); s = self.state(); k = s["settings"]
        self.assertIn(b"MY DESIGN", self.ask("overlay")); self.assertEqual(k["socials"]["list"][0]["name"], "@me")
        return s["rules"], s["commands"], s["look"]["designs"], k["looks"], k["overlay"], k["prompts"], k["profiles"], self.ask("icon.png")

    def refused(self, name, data=b"{}"):
        with self.assertRaises(urllib.error.HTTPError) as caught: self.post(name, data)
        return json.loads(caught.exception.read())["error"]

    def publish(self, version, data, sha=None):
        (self.web / "u.zip").write_bytes(data)
        (self.web / "latest.json").write_text(json.dumps(dict(version=version, file="u.zip", sha256=sha or hashlib.sha256(data).hexdigest(), notes=["Fixes gifts"])))
        self.post("update/check")

    def test_update_break_and_go_back(self):
        self.assertIsNone(self.state()["updates"]["offer"])
        self.post("settings", json.dumps({"stream_name": "Kept", "profile": "seven"}).encode())
        self.publish("9.1", self.bundle("9.1"), sha="0" * 64)
        self.assertEqual(self.state()["updates"]["offer"]["notes"], ["Fixes gifts"])
        self.assertIn("damaged", self.refused("update/install"))
        # Everything a person can make themselves.
        for name, body in dict(look=dict(do="try", code="<html>MY DESIGN /overlay/state</html>"), profile_add=dict(name="Mine", kind="general"),
                               rules=dict(rows=[dict(enabled=True, trigger="follow", value="", action="@message", text="welcome")]),
                               commands=dict(rows=[dict(enabled=True, command="!mine", action="@message", text="hi")])).items():
            self.post(name, json.dumps(body).encode())
        self.post("look", b'{"do": "use", "name": "My design"}')
        self.post("settings", b'{"socials": {"list": [{"site": "X", "name": "@me"}]}, "prompts": [{"id": "p", "title": "T", "text": "MY PROMPT"}], "overlay": {"general": {"likes": false}}}')
        icon = b"\x89PNG\r\n\x1a\nMY ICON"; self.post("icon", icon)
        (self.tmp / "data/addons/mine").mkdir(parents=True); (self.tmp / "data/addons/mine/addon.py").write_text("MY ADDON")
        self.post("gifts/add?name=Rose.png", b"\x89PNG\r\n\x1a\nROSE")
        made = self.made()
        self.post("settings", b'{"profile": "seven"}')
        self.publish("9.1", self.bundle("9.1"))
        self.post("rewards", b'{"on": true}'); self.assertIn("rewards are on", json.loads(self.post("update/install"))["ask"]); self.assertEqual(self.state()["updates"]["version"], self.built)
        self.post("update/install?now=1"); self.wait("9.1"); self.assertEqual(self.state()["settings"]["stream_name"], "Kept")
        self.assertEqual(self.made(), made); self.assertEqual((self.tmp / "data/addons/mine/addon.py").read_text(), "MY ADDON")
        self.assertIn(b"ROSE", self.ask("gift-icon?id=Rose.png")); self.assertIn(b"attachShadow", self.ask("gifts")); self.assertIn(b"attachShadow", self.ask("overlay"))
        backup, = (self.tmp / "data/backups").iterdir(); self.assertEqual((backup / "icon.png").read_bytes(), icon); self.assertEqual(len(list((backup / "designs").glob("*.html"))), 1)
        time.sleep(3.5)
        # An update that crashes as it starts: the app comes back on 9.1 by itself and doesn't offer it again.
        self.publish("9.2", self.bundle("9.2", {"engine.py": b"raise RuntimeError('broken')"}))
        self.post("update/install"); time.sleep(2); self.wait("9.1")
        time.sleep(1); updates = self.state()["updates"]; self.assertEqual((updates["failed"], updates["offer"]), ("9.2", None))
        report = self.ask("api/report").decode(); self.assertRegex(self.state()["updates"]["support"], r"^(https://(?!.*webhook).+)?$")
        self.assertIn("broken", report); self.assertNotIn(self.state()["settings"]["game"]["token"], report)
        self.post("update/back"); self.wait(self.built); self.assertFalse(self.state()["updates"]["back"])

    def test_newer_download_takes_over(self):
        """Someone who can't update starts a newer download while the old one runs, and later uses the old shortcut."""
        self.post("settings", b'{"stream_name": "Kept"}')
        new = self.tmp / "new dir"; shutil.copytree(self.tmp / "app dir", new); shutil.rmtree(new / "program")
        with zipfile.ZipFile(io.BytesIO(self.bundle("9.5"))) as z: z.extractall(new)
        old, older = self.process, self.tmp / "app dir"
        env = {**os.environ, "STREAMHQ_LITE_DATA": str(self.tmp / "data"), "STREAMHQ_LITE_PORT": str(PORT), "STREAMHQ_LITE_NO_WINDOW": "1"}
        go = lambda folder: subprocess.Popen([sys.executable, "-I", "-B", str(folder / "launch.py")], env=env)
        first = go(new); self.addCleanup(first.wait); self.wait("9.5"); old.wait(15)
        self.assertEqual(self.state()["settings"]["stream_name"], "Kept"); self.assertFalse(self.state()["updates"]["back"])
        self.assertEqual(go(older).wait(15), 0); self.assertEqual(self.state()["updates"]["version"], "9.5")  # an old copy never closes a newer one
        time.sleep(3.5); self.post("quit"); first.wait(15)
        again = go(older); self.addCleanup(again.wait); self.wait("9.5"); self.assertTrue(self.state()["updates"]["back"])

    def test_live_studio_link(self):
        """LIVE Studio requests the page, from a page of its own, before it accepts the link."""
        reply = urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/overlay?layout=portrait&x=a.html", headers={"Origin": "null"}), timeout=9)
        self.assertEqual(reply.status, 200)

    def test_files(self):
        for data in (b"hello", self.bundle("9.1", label="9.3"), self.bundle("9.1", extra={"program/../../evil.py": b""}),
                     self.bundle("9.1", {"game7d.py": b"def ("}), self.bundle("0.9")):
            self.refused("update/file", data)
        self.assertFalse((self.tmp / "data/evil.py").exists()); self.assertEqual(self.state()["updates"]["version"], self.built)
        self.post("update/file", self.bundle("9.4")); self.wait("9.4")


if __name__ == "__main__":
    unittest.main()
