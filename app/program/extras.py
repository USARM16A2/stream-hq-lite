"""Add-ons for the stream itself instead of a game: "extends": "stream" in addon.json.

Their code runs the whole time the app is open, in every profile. Each one has a class Extra, see web/addon-guide.txt.
What people set up in them is in settings["extras"][add-on][profile], so it survives updates of the app and of the add-on.
A mistake in one is logged and never stops the stream, the counts or the rewards.
"""
import copy
import logging

import addons


def extra_action(action):
    """Rewards that only an add-on for the stream knows. Their names start like this, so they're known without it."""
    return action.startswith("mix:") or action == "safetime"


class Extras:
    def __init__(self, engine):
        self.engine, self.all, self.problems = engine, {}, {}
        self.load()

    def load(self):
        """Reads them again, after one was added or replaced."""
        with self.engine.lock:
            self.all, self.problems = {}, {}
            for row in addons.found(self.engine.folder):
                if row.get("extra") and not row["problem"]:
                    try:
                        addon = addons.load(self.engine.folder, row["id"])
                        self.all[row["id"]] = (addon, addon.module().Extra(self.engine, addon.folder, Store(self.engine, row["id"])))
                    except Exception as error:
                        logging.exception("Add-on %s", row["id"])
                        self.problems[row["id"]] = f"This add-on couldn't be started: {type(error).__name__}"

    def each(self, method, *values):
        """Asks every one that has this method. Returns the answers."""
        answers = []
        for identity, (_, extra) in self.all.items():
            if hasattr(extra, method):
                try:
                    answers.append(getattr(extra, method)(*values))
                except Exception:
                    logging.exception("Add-on %s", identity)
        return answers

    def wrap(self, kind, profile):
        for identity, (_, extra) in self.all.items():
            if hasattr(extra, "wrap"):
                try:
                    kind = extra.wrap(kind, profile)
                except Exception:
                    logging.exception("Add-on %s", identity)
        return kind

    def found(self):
        return [row | ({"problem": self.problems[row["id"]]} if row["id"] in self.problems else {}) for row in addons.found(self.engine.folder)]

    def state(self):
        rows = []
        for identity, (addon, extra) in self.all.items():
            try:
                rows.append(dict(id=identity, name=addon.name, stamp=str(addon.stamp()), **extra.state()))
            except FileNotFoundError:
                pass  # its files were deleted; addoncare.py offers to put them back
            except Exception:
                logging.exception("Add-on %s", identity)
        return rows

    def act(self, identity, body):
        if identity not in self.all:
            raise ValueError("That add-on isn't here any more.")
        return self.all[identity][1].act(body)

    def page(self, identity):
        """The add-on's own part of the app's page."""
        path = self.all[identity][0].folder / "page.js" if identity in self.all else None
        return path.read_bytes() if path and path.is_file() else None

    # ---------- profiles ----------
    def copy(self, old, new):
        for profiles in self.engine.settings["extras"].values():
            if old in profiles:
                profiles[new] = copy.deepcopy(profiles[old])

    def forget(self, profile):
        for profiles in self.engine.settings["extras"].values():
            profiles.pop(profile, None)

    def pack(self, profile):
        """What goes in a package of this profile."""
        names = {identity: addon.name for identity, (addon, _) in self.all.items()}
        return {identity: dict(name=names[identity], setup=profiles[profile])
                for identity, profiles in self.engine.settings["extras"].items() if identity in names and profiles.get(profile)}

    def unpack(self, packed, profile):
        for identity, row in packed.items() if isinstance(packed, dict) else ():
            if identity not in self.all:
                raise ValueError(f"That package needs the add-on {str(row.get('name'))[:40]}. Add that first. Nothing was changed.")
            setup = self.all[identity][1].tidy(row.get("setup"), profile)
            self.engine.settings["extras"].setdefault(identity, {})[profile] = setup


class Store:
    """An add-on's own place in the settings: one part for each profile, and "_all" for what counts everywhere."""
    def __init__(self, engine, identity):
        self.engine, self.identity = engine, identity

    def get(self, profile="_all"):
        return self.engine.settings["extras"].get(self.identity, {}).get(profile, {})

    def set(self, value, profile="_all"):
        self.engine.settings["extras"].setdefault(self.identity, {})[profile] = value
        self.engine.save_settings()
