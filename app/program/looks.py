"""Overlay designs. Built-in ones, and the user's own, which live in the settings folder where updates never touch them."""
import logging
import re
import shutil
import uuid
from pathlib import Path

import store

WEB = Path(__file__).resolve().parent / "web"
BUILT_IN = {"": "Original", "@clean": "Clean", "@corner": "Corner stack"}


def tidy(code):
    """The page out of an AI assistant's answer, or a sentence about what is wrong with it."""
    code = str(code)
    start, end = re.search(r"<!doctype html|<html", code, re.I), code.lower().rfind("</html>")
    if not start or end < start.start():
        raise ValueError("Paste the whole page, from <!doctype html> to </html>. Ask your AI assistant for the complete file.")
    code = code[start.start():end + 7]
    if "/overlay/state" not in code:
        raise ValueError("That page doesn't read your stream's numbers. Ask your AI assistant to keep the /overlay/state part.")
    if len(code) > 400_000:
        raise ValueError("That page is too big.")
    return code


class Look:
    def __init__(self, engine):
        self.engine, self.folder = engine, engine.folder / "designs"
        self.draft = engine.folder / "overlay-draft.html"
        self.stamp = self.preview = uuid.uuid4().hex[:8]
        self.bring_over()

    def bring_over(self):
        """Before 1.5 there was one changed look for every profile. It becomes the first design. The old file stays."""
        s, old = self.engine.settings, self.engine.folder / "overlay-custom.html"
        if s["designs_moved"]:
            return
        try:
            if old.exists():
                identity = self.add("My look", old.read_text(encoding="utf-8"))
                s["looks"] = {row["id"]: identity for row in s["profiles"]}
            s["designs_moved"] = True
        except OSError:
            logging.exception("Moving the old overlay look")

    def file(self, identity):
        return self.folder / f"{identity}.html"

    def current(self, profile=None):
        s = self.engine.settings
        identity = s["looks"].get(profile or s["profile"], "")
        return identity if identity in BUILT_IN or identity in s["designs"] and self.file(identity).exists() else ""

    def code(self, identity):
        if identity in BUILT_IN:
            page = (WEB / "overlay.html").read_text(encoding="utf-8")
            style = (WEB / f"design-{identity[1:]}.css").read_text(encoding="utf-8") if identity else ""
            return page.replace("</style>", style + "</style>", 1)
        return self.file(identity).read_text(encoding="utf-8")

    def page(self, draft=False):
        if draft and self.draft.exists():
            return self.draft.read_text(encoding="utf-8")
        return self.code(self.current())

    @property
    def revision(self):
        """Overlays on stream reload when this changes."""
        return f"{self.stamp}{self.current()}{store.picture_stamp(self.engine.folder)}"

    def state(self):
        s, current = self.engine.settings, self.current()
        own = current not in BUILT_IN
        return dict(current=current, own=own, draft=self.draft.exists(), preview=self.preview + self.revision,
                    old=own and "socials" not in self.code(current),
                    designs=[dict(id=k, name=v, own=False) for k, v in BUILT_IN.items()] +
                            [dict(id=k, name=v, own=True) for k, v in s["designs"].items() if self.file(k).exists()])

    def add(self, name, code):
        designs = self.engine.settings["designs"]
        if len(designs) >= 50:
            raise ValueError("50 designs is the most. Remove one first.")
        name = " ".join(str(name or "").split())[:40] or f"My look {len(designs) + 1}"
        taken, base, n = {v.casefold() for v in [*BUILT_IN.values(), *designs.values()]}, name, 2
        while name.casefold() in taken:
            name, n = f"{base} {n}", n + 1
        identity = "d" + uuid.uuid4().hex[:8]
        self.folder.mkdir(parents=True, exist_ok=True)
        self.file(identity).write_text(code, encoding="utf-8")
        designs[identity] = name
        return identity

    def choose(self, identity, everywhere=False):
        s = self.engine.settings
        if identity not in BUILT_IN and identity not in s["designs"]:
            raise ValueError("Choose a design from the list.")
        for name in [row["id"] for row in s["profiles"]] if everywhere else [s["profile"]]:
            s["looks"][name] = identity

    def act(self, do, body):
        s, identity = self.engine.settings, str(body.get("id", ""))
        if do == "try":
            self.draft.write_text(tidy(body.get("code", "")), encoding="utf-8")
        elif do == "use":
            if not self.draft.exists():
                raise ValueError("Try a new look first.")
            self.choose(self.add(body.get("name"), self.draft.read_text(encoding="utf-8")), bool(body.get("everywhere")))
            self.draft.unlink()
        elif do == "drop":
            self.draft.unlink(missing_ok=True)
        elif do == "choose":
            self.choose(identity, bool(body.get("everywhere")))
        elif do == "rename" and identity in s["designs"]:
            s["designs"][identity] = " ".join(str(body.get("name", "")).split())[:40] or s["designs"][identity]
        elif do == "remove" and identity in s["designs"]:
            del s["designs"][identity]
            s["looks"] = {k: v for k, v in s["looks"].items() if v != identity}
            removed = self.folder / "removed"
            removed.mkdir(exist_ok=True)
            if self.file(identity).exists():
                shutil.move(self.file(identity), removed / f"{identity}.html")
        else:
            raise ValueError("Unknown button.")
        self.preview = uuid.uuid4().hex[:8]
        self.engine.save_settings()
