"""A game's own controls on the Live tab, for add-ons that run something themselves, such as Minecraft's private world.

"panel": true in addon.json, and a class Panel in addon.py, see web/addon-guide.txt. Unlike Link it also works while rewards are off.
"""
import logging
import threading

import addons


def line(value, limit=300):
    return " ".join(str(value or "").split())[:limit]


class Panels:
    def __init__(self, engine):
        self.engine, self.lock, self.all = engine, threading.Lock(), {}

    def current(self):
        """The panel of the profile that is open, or nothing. Read again when the add-on was replaced."""
        kind = self.engine.row()["kind"]
        if not kind.startswith("addon:"):
            return None
        with self.lock:
            try:
                addon = addons.load(self.engine.folder, kind[6:])
                stamp = addon.stamp()
            except (OSError, ValueError, KeyError, TypeError):
                return None  # Setup says what is wrong with it
            if not addon.panel:
                return None
            if addon.id not in self.all or self.all[addon.id][0] != stamp:
                self.all[addon.id] = (stamp, addon.module().Panel(addon.folder))
            return self.all[addon.id][1]

    def check_free(self, identity, name):
        """Its files can't be changed while it is in the middle of something, such as getting a game's server."""
        known = self.all.get(identity)
        try:
            told = known[1].state() if known else {}
        except Exception:
            return
        if told.get("status") == "waiting":
            raise ValueError(f"{name} is still busy: {line(told.get('text'))} Try again when that is done.")

    def let_go(self, identity):
        """The add-on is being removed, so what it runs is closed first."""
        addon = addons.load(self.engine.folder, identity)
        if addon.panel:
            with self.lock:
                known = self.all.pop(identity, None)
            try:
                (known[1] if known else addon.module().Panel(addon.folder)).close()
            except Exception:
                logging.exception("Closing an add-on's panel")

    def state(self):
        try:
            panel = self.current()
            if not panel:
                return None
            told = panel.state()
            return dict(title=line(told.get("title"), 60), text=line(told.get("text")), status=told.get("status") if told.get("status") in ("ready", "waiting", "problem") else "",
                        notes=[line(n) for n in told.get("notes", [])][:8], copy=line(told.get("copy"), 200), check=line(told.get("check")),
                        link=[line(x, 300) for x in told["link"]][:2] if told.get("link") else None,
                        buttons=[dict(id=str(b["id"])[:40], label=line(b["label"], 60), main=bool(b.get("main")), checked=bool(b.get("checked")), off=bool(b.get("off"))) for b in told.get("buttons", [])][:6])
        except Exception:
            logging.exception("An add-on's panel")
            return dict(title="", text="This add-on's controls have a problem. Send a problem report from Setup.", status="problem", notes=[], copy="", check="", link=None, buttons=[])

    def press(self, button, checked):
        panel = self.current()
        if not panel:
            raise ValueError("Open the game's profile first.")
        try:
            panel.press(str(button), checked is True)
        except (addons.Hold, addons.Failed, addons.Uncertain) as error:
            raise ValueError(str(error)) from None

    def close(self):
        """The app is closing."""
        for _, panel in self.all.values():
            try:
                panel.close()
            except Exception:
                logging.exception("Closing an add-on's panel")
