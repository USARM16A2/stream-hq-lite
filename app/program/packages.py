"""Packages: a profile with its rewards, commands, overlay choices and design in one zip that others can add.

Nothing private goes in: no game key, server, password, player name, phone link, viewers or points.
"""
import io
import json
import re
import zipfile

import addons
import game7d
import looks
import platforms
from extras import extra_action

LIMIT = addons.LIMIT
WRONG = "That isn't a Stream HQ Lite package or add-on. Nothing was changed."


def make(engine):
    with engine.lock:
        s, row, look = engine.settings, engine.row(), engine.look.current()
        own_commands = [{k: v for k, v in c.items() if k not in ("id", "profile", "viewer")}
                        for c in engine.commands() if not c["viewer"]]
        info = dict(format=1, name=row["name"], kind=row["kind"], overlay=s["overlay"][row["id"]],
                    rules=[], platform_rules=[], commands=own_commands,
                    design=s["designs"].get(look, look))
        for r in engine.shown_rules():  # apart, so that versions before 1.9 can still add the package
            info["rules" if r["trigger"] in platforms.FIRST else "platform_rules"].append({k: v for k, v in r.items() if k != "id"})
        used = [r["action"] for r in info["rules"] + info["platform_rules"] + info["commands"] if r["action"] != "@message"]
        extras = engine.extras.pack(row["id"])
        used = [a for a in used if not extra_action(a)] + [a for actions in engine.extras.each("uses", row["id"]) for a in actions]
        if row["kind"] == "seven" and not all(map(game7d.valid_action, used)):
            extra = addons.extending(engine.folder, "seven")
            info["needs"] = extra.name if extra else "an add-on for 7 Days to Die"
        if extras:
            info["extras"] = extras
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as bundle:
            if look not in looks.BUILT_IN:
                info["design_file"] = True
                bundle.writestr("design.html", engine.look.code(look))
            if row["kind"].startswith("addon:"):
                # Only what the add-on came with. settings.json and logs may hold private things.
                folder = engine.folder / "addons" / row["kind"][6:]
                for path in sorted(folder.rglob("*")):
                    name = path.relative_to(folder).as_posix()
                    if path.is_file() and "__pycache__" not in name and path.name != "settings.json" and path.suffix not in (".log", ".bak", ".pyc"):
                        bundle.write(path, "addon/" + name)
            bundle.writestr("package.json", json.dumps(info, ensure_ascii=False, indent=1))
        return re.sub(r"[^A-Za-z0-9 _-]", "", row["name"]).strip() or "Profile", out.getvalue()


def read(data):
    """What is in a file: (package info, design, add-on zip). Info is None for a plain add-on."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as bundle:
            files = {f.filename: f for f in bundle.infolist() if not f.is_dir()}
            if "package.json" not in files:
                return None, None, data
            if sum(f.file_size for f in files.values()) > LIMIT * 2 or len(files) > 2000:
                raise ValueError("That package is too big. Nothing was changed.")
            info = json.loads(bundle.read("package.json"))
            if not isinstance(info, dict) or info.get("format") != 1:
                raise ValueError("That package needs a newer Stream HQ Lite. Update first." if isinstance(info, dict) else WRONG)
            design = looks.tidy(bundle.read("design.html").decode()) if "design.html" in files else None
            addon = None
            if "addon/addon.json" in files:
                out = io.BytesIO()
                with zipfile.ZipFile(out, "w") as inner:
                    for name in files:
                        if name.startswith("addon/"):
                            inner.writestr(name[6:], bundle.read(name))
                addon = out.getvalue()
            return info, design, addon
    except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError, KeyError, RuntimeError):
        raise ValueError(WRONG) from None


def add(engine, info, design=None, addon=None):
    """Make a new profile from a package. Nothing the user already has is changed. Undone completely if part of it is wrong."""
    with engine.lock:
        if engine.rewards_on:
            raise ValueError("Turn rewards off first.")
        kind = str(info.get("kind", "general"))
        if kind.startswith("addon:"):  # only ever the add-on inside the package
            if not addon:
                raise ValueError(WRONG)
            kind = "addon:" + addons.install(engine.folder, addon)
            if addons.load(engine.folder, kind[6:]).extends == "seven":
                kind = "seven"
        elif info.get("needs") and kind == "seven" and not addons.extending(engine.folder, "seven"):
            raise ValueError(f"That package needs the add-on {str(info['needs'])[:40]}. Add that first. Nothing was changed.")
        before, was = engine.settings["designs"].copy(), engine.settings["profile"]
        identity = None
        try:
            engine.add_profile(engine.free_name(info.get("name")), kind)
            identity = engine.settings["profile"]
            shown = info.get("overlay") if isinstance(info.get("overlay"), dict) else {}
            engine.settings["overlay"][identity].update({k: bool(v) for k, v in shown.items() if k in engine.settings["overlay"][identity]})
            engine.extras.forget(identity)  # a copy of what the first 7 Days to Die profile has
            engine.extras.unpack(info.get("extras"), identity)
            engine.set_rules(info.get("rules", []) + info.get("platform_rules", []), everything=True)
            engine.set_commands(info.get("commands", []), adding=True)
            look = str(info.get("design", ""))
            engine.look.choose(engine.look.add(look, design) if design else look if look in looks.BUILT_IN else "")
            engine.save_settings()
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            if identity:
                engine.remove_profile(identity)
                engine.settings["designs"] = before
                engine.update_settings({"profile": was})
            raise ValueError(str(error) if isinstance(error, ValueError) else WRONG) from None
        return engine.row()["name"]


def bring_in(engine, identity):
    """Open the profile an installed add-on works in, and make it if it isn't there. Returns its name."""
    addon = addons.load(engine.folder, identity)
    engine.extras.load()
    if addon.extends == "stream":  # works in every profile, so it has none of its own
        return addon.name
    with engine.lock:
        kind = "seven" if addon.extends == "seven" else "addon:" + identity
        known = next((p for p in engine.settings["profiles"] if p["kind"] == kind), None)
        if known:
            engine.update_settings({"profile": known["id"]})
        else:
            engine.add_profile(engine.free_name(addon.name), "addon:" + identity)
        return engine.row()["name"]


def check_folder(engine):
    """Add what someone put in the add-ons folder by hand, and bring back profiles of add-ons that have none."""
    if engine.rewards_on:
        raise ValueError("Turn rewards off first.")
    added, problems = [], []
    engine.extras.load()
    for path in addons.strays(engine.folder):
        name = path.name if path != engine.folder / "addons" else "The files there"
        try:
            data, parts = addons.zipped(engine.folder, path)
            info, design, addon = read(data)
            added.append(bring_in(engine, addons.install(engine.folder, addon)) if info is None else add(engine, info, design, addon))
        except (OSError, ValueError, KeyError, TypeError) as error:
            problems.append(f"{name}: {error}")
            continue
        try:
            addons.put_away(engine.folder, parts)
        except OSError as error:  # open in another program; it is added all the same
            problems.append(f"{name} was added, but couldn't be moved out of the folder: {error}")
    kinds = {p["kind"] for p in engine.settings["profiles"]}
    for row in addons.found(engine.folder):
        if not row["problem"] and not row.get("extra") and not {"addon:" + row["id"], "seven" if addons.load(engine.folder, row["id"]).extends == "seven" else ""} & kinds:
            added.append(bring_in(engine, row["id"]))
    there = [r["name"] for r in addons.found(engine.folder) if not r["problem"]]
    text = f"Added: {', '.join(dict.fromkeys(added))}." if added else "" if problems else f"Nothing new. You have: {', '.join(there)}." if there else "There is no add-on in the folder. Put its zip there, then press this again."
    return " ".join([text, *problems]).strip()
