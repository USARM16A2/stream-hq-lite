"""Newer versions of add-ons, files that went missing, removing, and the part in the game's folder."""
import hashlib, io, json, os, shutil, sys, tempfile, threading, time, types, unittest, zipfile
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_lite import Base, addons, engine, fakes, packages, store, until
import addoncare, gamemods, main, panels

CODE = '''
import helper
class Link:
    def __init__(self, folder): self.folder = folder
    def status(self): return "Playing " + helper.WORD
    def deliver(self, action, amount, sender):
        with (self.folder.parents[1] / "given.txt").open("a") as f: f.write(helper.WORD * amount)
'''
PANEL = '''
class Panel:
    said = {"status": "ready", "text": "open"}
    def __init__(self, folder): self.folder = folder
    def state(self): return dict(self.said)
    def press(self, button, checked): type(self).said = {"status": "waiting", "text": "Getting it."}
    def close(self): (self.folder.parents[1] / "closed.txt").write_text("closed")
'''


def zipped(version="1.0.0", word="a", code=CODE, identity="toy", mod=None, extra=None, **more):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("addon.json", json.dumps({"id": identity, "name": "Toy", "version": version, "rewards": [{"id": "ball", "label": "Balls", "max": 9}], **more}))
        z.writestr("addon.py", code); z.writestr("helper.py", f"WORD = {word!r}")
        for name, text in {**({"ToyMod/mod.dll": mod} if mod else {}), **(extra or {})}.items(): z.writestr(name, text)
    return out.getvalue()


class Care(Base):
    def setUp(self):
        super().setUp(); sys.modules.pop("helper", None)  # from another test's folder
        self.e.updates = types.SimpleNamespace(address="https://example.invalid/updates/latest.json", version="1.10")
        self.e.panels = panels.Panels(self.e); self.web = {}
        def get(url, limit):
            if url not in self.web: raise OSError("not there")
            return self.web[url]
        for name in ("download",): p = mock.patch.object(addoncare, name, get); p.start(); self.addCleanup(p.stop)

    def care(self, data=None, profile=True):
        if data:
            addons.install(self.folder, data)
            if profile: packages.bring_in(self.e, "toy")
        self.c = self.e.care = addoncare.AddonCare(self.e); return self.c

    def publish(self, data, version, sha=None, **more):
        self.web["https://example.invalid/updates/addons/toy.zip"] = data
        self.web["https://example.invalid/updates/addons.json"] = json.dumps({"addons": [{"id": "broken"}, {"id": "other", "name": "Other", "version": "3.0", "file": "x.zip", "sha256": "0" * 64},
            {"id": "toy", "name": "Toy", "version": version, "file": "addons/toy.zip", "sha256": sha or hashlib.sha256(data).hexdigest(), "notes": ["New"], "date": "2027-01-02", **more}]}).encode()
        self.c.check()

    def row(self): return next(r for r in self.c.state()["rows"] if r["id"] == "toy")
    def given(self): return (self.folder / "given.txt").read_text() if (self.folder / "given.txt").exists() else ""

    def test_update_while_rewards_are_on_loses_nothing(self):
        self.care(zipped()); (self.folder / "addons/toy/settings.json").write_text("MINE")
        self.e.act("rules", dict(rows=[store.rule("gift", "Rose", "ball", 1)])); rules = self.e.rules()
        threading.Thread(target=self.e.run_game, daemon=True).start(); self.e.act("rewards", dict(on=True))
        self.e.act("send", dict(action="ball", amount=1)); self.assertTrue(until(lambda: self.given() == "a"))
        self.assertIsNone(self.row()["offer"]); self.assertFalse(self.row()["newest"]); new = zipped("1.1.0", "b", extra={"settings.json": "THEIRS"})
        self.publish(new, "1.1.0"); self.assertEqual(self.row()["offer"], dict(version="1.1.0", date="2027-01-02", notes=["New"])); self.assertEqual(len(self.c.state()["rows"]), 1)  # only what is installed
        stop = threading.Event(); sent = []
        def keep_sending():
            while not stop.wait(.01): self.e.on_event("gift", dict(userId="v", nickname="V", giftName="Rose", repeatCount=1, repeatEnd=True, giftType=2, diamondCount=1, msgId=f"m{len(sent)}")); sent.append(1)
        t = threading.Thread(target=keep_sending); t.start(); time.sleep(.1)
        told = self.c.update(); time.sleep(.1); stop.set(); t.join()
        self.assertEqual(told, "Toy 1.1.0 is ready."); self.assertTrue(self.e.rewards_on)
        self.assertTrue(until(lambda: len(self.given()) == len(sent) + 1, 40), (len(self.given()), len(sent), self.e.game_status)); self.assertEqual(self.given()[-1], "b", self.given())  # its other files are new too
        self.assertFalse([e["text"] for e in self.e.events if "skipped" in e["text"]])
        self.assertEqual((self.folder / "addons/toy/settings.json").read_text(), "MINE"); self.assertEqual(self.e.rules(), rules)
        self.assertEqual([self.row()[k] for k in ("version", "offer", "newest", "date")], ["1.1.0", None, True, "2027-01-02"])

    def test_bad_updates_change_nothing(self):
        self.care(zipped()); before = (self.folder / "addons/toy/addon.json").read_bytes()
        for data, sha, word in ((zipped("1.1.0"), "0" * 64, "damaged"), (zipped("1.1.0", code="1/0"), None, "mistake"), (zipped("1.2.0"), None, "different"), (zipped("1.1.0", identity="evil"), None, "different"), (b"no", None, "isn't")):
            self.publish(data, "1.1.0", sha)
            with self.assertRaisesRegex(ValueError, word): self.c.update("toy")
            self.assertEqual((self.folder / "addons/toy/addon.json").read_bytes(), before); self.assertEqual([p.name for p in (self.folder / "addons").iterdir()], ["toy"])
        del self.web["https://example.invalid/updates/addons/toy.zip"]
        with self.assertRaisesRegex(ValueError, "couldn't be downloaded"): self.c.update("toy")
        self.publish(zipped("1.1.0"), "1.1.0", needs="1.11"); self.assertEqual((self.row()["offer"], self.row()["needs"]), (None, "1.1.0"))
        self.publish(zipped("0.9"), "0.9"); self.assertIsNone(self.row()["offer"])
        self.web.clear(); self.c.check(by_hand=True); self.assertIn("Couldn't check", self.c.state()["message"])
        addons.install(self.folder, zipped("")); self.publish(zipped("5.0"), "5.0"); self.assertIsNone(self.row()["offer"])  # someone's own

    def test_a_failed_swap_puts_the_old_one_back(self):
        self.care(zipped()); self.publish(zipped("1.1.0"), "1.1.0"); real = os.replace
        def replace(a, b):
            if "New-" in str(a): raise PermissionError("open")
            return real(a, b)
        with mock.patch.object(addons.os, "replace", replace), self.assertRaises(ValueError): self.c.update()
        self.assertEqual(self.row()["version"], "1.0.0")

    def test_deleted_files_come_back(self):
        self.care(zipped()); (self.folder / "addons/toy/settings.json").write_text("MINE"); self.c.refresh()
        self.e.act("rules", dict(rows=[store.rule("gift", "Rose", "ball", 1)])); rules = self.e.rules()
        shutil.rmtree(self.folder / "addons"); self.assertEqual(self.c.state()["missing"], [dict(id="toy", name="Toy", removed=False, can=True)])
        self.care(); self.assertTrue(self.c.state()["missing"][0]["can"])  # also after a restart
        self.assertEqual(self.c.restore("toy"), "Toy is back."); self.assertEqual(self.c.state()["missing"], []); self.assertEqual(self.e.rules(), rules)
        self.assertEqual((self.folder / "addons/toy/settings.json").read_text(), "MINE"); self.assertIsNotNone(self.e.kind())
        (self.folder / "addons/toy/addon.py").unlink(); self.assertEqual(len(self.c.state()["missing"]), 1); self.assertEqual(self.c.state()["rows"], []); self.c.restore("toy")
        # Deleted before the app kept copies: only the profile tells, and the published one helps.
        shutil.rmtree(self.folder / "addons"); shutil.rmtree(self.folder / "add-on copies"); self.care(); self.assertFalse(self.c.state()["missing"][0]["can"])
        with self.assertRaisesRegex(ValueError, "Download it again"): self.c.restore("toy")
        self.publish(zipped("1.1.0"), "1.1.0"); self.c.restore("toy"); self.assertEqual(self.row()["version"], "1.1.0")

    def test_remove_keeps_what_people_made(self):
        self.care(zipped(panel=True, code=CODE + PANEL)); self.e.act("rules", dict(rows=[store.rule("gift", "Rose", "ball", 1)])); profile = self.e.settings["profile"]; rules = self.e.rules()
        (self.folder / "Toy world").mkdir(); self.e.act("rewards", dict(on=True))
        with self.assertRaisesRegex(ValueError, "rewards off"): self.c.remove("toy")
        self.e.act("rewards", dict(on=False)); self.e.panels.state(); self.e.panels.press("x", True)
        with self.assertRaisesRegex(ValueError, "still busy: Getting it"): self.c.remove("toy")
        self.publish(zipped("1.1.0"), "1.1.0")
        with self.assertRaisesRegex(ValueError, "still busy"): self.c.update()
        self.e.panels.all.clear(); self.assertEqual(self.c.remove("toy"), "Toy was removed."); self.assertEqual((self.folder / "closed.txt").read_text(), "closed")
        self.assertEqual(self.e.settings["profile"], "general"); self.assertTrue((self.folder / "Toy world").is_dir()); self.assertEqual(len(list((self.folder / "removed add-ons").iterdir())), 1)
        self.assertEqual([(r["id"], r["removed"]) for r in self.c.state()["missing"]], [("toy", True)])  # its profile is still there
        addons.install(self.folder, zipped()); self.c.look_again(); self.assertEqual(self.c.state()["missing"], []); self.e.update_settings({"profile": profile}); self.assertEqual(self.e.rules(), rules)
        self.c.remove("toy"); self.e.act("profile_remove", dict(id=profile)); self.assertEqual(self.c.state()["missing"], [])
        for bad in ("../x", "", None):
            with self.assertRaises(ValueError): self.c.remove(bad)

    def test_the_part_in_the_game(self):
        steam = self.folder / "Steam"; game = steam / "steamapps/common/The Toy"; (game / "Toy_Data").mkdir(parents=True); (game / "Mods/Other").mkdir(parents=True)
        spec = {"folder": "ToyMod", "steam": "The Toy", "has": "Toy_Data", "programs": ["Toy.exe"], "user_mods": "Toy/Mods"}; installed = game / "Mods/ToyMod/mod.dll"
        with mock.patch.object(gamemods, "steam_folders", lambda: [steam]), mock.patch.object(gamemods, "running", lambda p: self.open), mock.patch.dict(os.environ, {"APPDATA": str(self.folder / "roaming")}):
            self.open = False; self.care(zipped(mod="one", game_mod=spec)); self.assertEqual((self.row()["mod"], self.row()["game"]), ("missing", "The Toy"))
            self.publish(zipped("1.1.0", mod="two", game_mod=spec), "1.1.0"); self.c.update(); self.assertEqual(self.row()["mod"], "missing")  # never put there unasked
            self.c.game_part("toy"); self.assertEqual((installed.read_text(), self.row()["mod"]), ("two", "same"))
            self.publish(zipped("1.2.0", mod="three", game_mod=spec), "1.2.0"); self.assertIn("is updated too", self.c.update()); self.assertEqual(installed.read_text(), "three")
            self.open = True; self.publish(zipped("1.3.0", mod="four", game_mod=spec), "1.3.0"); self.assertIn("The Toy is open", self.c.update()); self.assertEqual((installed.read_text(), self.row()["mod"], self.row()["version"]), ("three", "old", "1.3.0"))
            with self.assertRaisesRegex(ValueError, "is open"): self.c.remove("toy")
            self.open = False; self.c.game_part("toy"); self.assertEqual(installed.read_text(), "four"); self.assertEqual(sorted(p.name for p in game.iterdir()), ["Mods", "Toy_Data"])
            self.assertEqual(len(list((self.folder / "game mod backups").iterdir())), 2)
            own = self.folder / "roaming/Toy/Mods"; own.mkdir(parents=True); shutil.move(installed.parent, own / "ToyMod"); (own / "ToyMod/mod.dll").write_text("x"); self.c.refresh(); self.assertEqual(self.row()["mod"], "old")
            self.c.game_part("toy"); self.assertFalse(installed.exists()); self.assertEqual((own / "ToyMod/mod.dll").read_text(), "four")
            self.c.remove("toy"); self.assertEqual([p.name for p in own.iterdir()], []); self.assertEqual([p.name for p in (game / "Mods").iterdir()], ["Other"])
        addons.install(self.folder, zipped(mod="one", game_mod=spec)); self.care(); self.assertEqual(self.row()["mod"], "lost")
        with self.assertRaisesRegex(ValueError, "isn't the game's folder"): self.c.game_part("toy", str(self.folder))
        self.c.game_part("toy", f'"{game}"'); self.assertEqual((installed.read_text(), self.row()["mod"]), ("one", "same")); self.care(); self.assertEqual(self.row()["mod"], "same")
        for bad in ({**spec, "folder": "../x"}, {**spec, "into": ".."}, {**spec, "user_mods": "../x"}, {**spec, "programs": []}):
            with self.assertRaises(ValueError): gamemods.spec(bad)

    def test_finds_steam_libraries(self):
        steam, other = self.folder / "Steam", self.folder / "Other drive"; (other / "steamapps/common/G/D").mkdir(parents=True); (steam / "steamapps").mkdir(parents=True)
        (steam / "steamapps/libraryfolders.vdf").write_text('"0" { "path" "Q:\\\\\\\\gone" } "1" {\n "path"\t\t"%s" }' % other)
        with mock.patch.object(gamemods, "steam_folders", lambda: [steam]): self.assertEqual(gamemods.find({"has": "D", "steam": "G"}), other / "steamapps/common/G")


class Published(unittest.TestCase):
    def test_the_list_matches_the_add_ons(self):
        """Someone changed an add-on and forgot make_addons.py or its version."""
        root = Path(__file__).resolve().parent.parent
        if not (root / "updates/addons.json").exists(): self.skipTest("nothing published yet")
        sys.path.insert(0, str(root)); import make_addons
        rows = json.loads((root / "updates/addons.json").read_text())["addons"]
        self.assertEqual([r["id"] for r in rows], sorted(p.parent.name for p in (root / "addons").glob("*/addon.json")))
        for row in rows:
            data = (root / "updates" / row["file"]).read_bytes(); self.assertEqual(hashlib.sha256(data).hexdigest(), row["sha256"]); self.assertEqual(make_addons.contents(data), make_addons.contents(make_addons.pack(root / "addons" / row["id"])))
        self.assertFalse((root / "app/program/test-addons").exists())


if __name__ == "__main__":
    unittest.main()
