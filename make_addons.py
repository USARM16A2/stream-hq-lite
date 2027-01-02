"""Makes the files people download and the list that tells the app about newer add-ons: python make_addons.py [ROOT_FOLDER_FOR_OUTPUT]
Raise "version" in an add-on's addon.json after every change to it. Other files in `updates` are made by make_update.py."""
import hashlib, io, json, re, sys, zipfile
from datetime import date
from pathlib import Path

root = Path(__file__).resolve().parent


def pack(folder):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(folder.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                info = zipfile.ZipInfo(path.relative_to(folder).as_posix(), (2026, 1, 1, 0, 0, 0))  # the same files make the same zip
                info.compress_type = zipfile.ZIP_DEFLATED
                bundle.writestr(info, path.read_bytes())
    return out.getvalue()


def contents(data):
    with zipfile.ZipFile(io.BytesIO(data)) as bundle:
        return {name: bundle.read(name) for name in bundle.namelist()}


def make(out, source=root / "addons"):
    rows, place = [], out / "updates" / "addons"
    place.mkdir(parents=True, exist_ok=True)
    (out / "download").mkdir(exist_ok=True)
    for folder in sorted(p for p in source.iterdir() if (p / "addon.json").is_file()):
        info = json.loads((folder / "addon.json").read_text(encoding="utf-8"))
        assert info["id"] == folder.name and re.fullmatch(r"\d+\.\d+(\.\d+)?", info["version"]), folder
        assert info.get("notes") and info.get("needs"), f"{folder.name}: addon.json needs notes (what is new) and needs (the oldest Stream HQ Lite it works with)"
        assert re.fullmatch(r"\d{4}-\d\d-\d\d", info.get("date", "")), f"{folder.name}: addon.json needs date, the day this version goes out, such as 2027-01-31"
        data, target = pack(folder), place / f"{info['id']}-{info['version']}.zip"  # a new name for each version, because GitHub hands out old copies for a few minutes
        if target.exists():
            assert contents(target.read_bytes()) == contents(data), f"{folder.name} changed. Raise its version."
            data = target.read_bytes()
        target.write_bytes(data)
        (out / "download" / (info["name"].replace(" ", "-") + ".zip")).write_bytes(data)
        rows.append(dict(id=info["id"], name=info["name"], version=info["version"], date=info["date"], needs=info["needs"], file=f"addons/{target.name}", sha256=hashlib.sha256(data).hexdigest(), notes=info["notes"]))
        print(info["id"], info["version"], len(data))
    (out / "updates" / "addons.json").write_text(json.dumps(dict(addons=rows), indent=1), encoding="utf-8")
    page = source / "README.md"  # the public page shows the same versions and dates
    if page.exists():
        text = page.read_text(encoding="utf-8")
        for row in rows:
            text, found = re.subn(rf"(?m)^(\| \[[^\]]+\]\({row['id']}\) \|)[^|]*\|[^|]*\|", lambda m: f"{m[1]} {row['version']} | {date.fromisoformat(row['date']):%B} {date.fromisoformat(row['date']).day}, {row['date'][:4]} |", text)
            assert found == 1, f"{row['id']} needs its own line in addons/README.md"
        page.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    make(Path(sys.argv[1]) if len(sys.argv) > 1 else root)
