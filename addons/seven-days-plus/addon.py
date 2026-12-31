"""7 Days to Die Plus: the built-in 7 Days to Die link, plus what its small game mod can do.

The mod adds one console command, hqplus, to the game. It is sent the same way as every other command, through the game's
own web service. source/Command.cs lists what it understands. Without the mod, the built-in rewards work as before.
"""
import base64
import json
import time

from addons import Failed, Hold, Uncertain
from game7d import Game

EFFECT_SECONDS = 30
PATIENCE = 60  # seconds to keep trying an event the game is busy with, because everything behind it waits too
NO_MOD = ("The game mod isn't installed yet. In Setup, press Open the add-ons folder, open seven-days-plus, "
          "run Install the game mod, and restart the game.")


class NamedSpawns:
    """The game link, except that the game's own spawn command becomes the mod's, which adds the viewer's name."""

    def __init__(self, link, plus):
        self.link, self.plus, self.dedicated = link, plus, link.dedicated

    def command(self, text):
        words = text.split(" ")
        if words[0] == "spawnentity" and len(words) == 4 and self.plus.mod:
            text = f"hqplus spawn {words[2]} {self.plus.viewer}"
        return self.link.command(text)

    def close(self):
        self.link.close()


class Link(Game):
    def __init__(self, folder, config=None):
        if config is None:  # as its own profile, in Stream HQ Lite 1.7
            config = json.loads((folder.parents[1] / "settings.json").read_text(encoding="utf-8"))["game"]
        super().__init__(config)
        self.link = NamedSpawns(self.link, self)
        self.mod, self.viewer, self.busy = "", "-", None

    def status(self):
        name = self.player()["name"]
        self.mod = ""
        if self.link.dedicated:
            return f"Connected. Playing as {name}. Names and effects only work in a world you host yourself."
        if "Command(s): hqplus" not in self.ask("help hqplus"):
            return f"Connected. Playing as {name}. {NO_MOD}"
        self.mod = self.ask("hqplus hello").strip().removeprefix("OK ")[:20] or "?"
        return f"Connected. Playing as {name}. Game mod {self.mod}."

    def deliver(self, action, amount, sender=""):
        self.viewer = base64.urlsafe_b64encode(str(sender)[:60].encode()).decode().rstrip("=") or "-"
        what, _, key = action.partition(":")
        if action == "clear" and self.mod:
            what = "clear"
        elif what not in ("effect", "event", "heal", "ground", "ground_undo"):
            return super().deliver(action, amount, sender)
        if not self.mod:
            raise Failed("This one only works in a world you host yourself." if self.link.dedicated else NO_MOD)
        if self.player()["health"] <= 0:
            raise Hold("Waiting for you to respawn.")
        if what == "effect":
            self.plus(f"effect {key} {min(300, amount * EFFECT_SECONDS)}")
        elif what in ("event", "heal"):
            self.all_of([lambda: self.plus(f"{what} {key}")] * amount)
        else:
            self.plus(what)
        return amount

    def plus(self, request):
        answer = self.link.command(f"hqplus {request}" + ("" if request == "ground_undo" else f" {self.viewer}")).strip()
        word, _, text = answer.partition(" ")
        if word == "WAIT":
            now = time.monotonic()
            if not self.busy or self.busy[0] != request or now - self.busy[2] > 20:
                self.busy = [request, now, now]
            self.busy[2] = now
            if now - self.busy[1] > PATIENCE:
                self.busy = None
                raise Failed(text)
            raise Hold(text)
        self.busy = None
        if word == "NO":
            raise Failed(text)
        if word != "OK":
            raise Uncertain(text or "The game mod gave no clear answer.")
