"""Makes the two files of an update: python make_update.py OUTPUT_FOLDER
Set the version and notes in app/program/version.json first. Publish both files side by side."""
import hashlib, json, re, sys, zipfile
from pathlib import Path

root, out = Path(__file__).resolve().parent, Path(sys.argv[1])
info = json.loads((root / "app/program/version.json").read_text(encoding="utf-8"))
assert re.fullmatch(r"\d+\.\d+(\.\d+)?", info["version"]) and info["notes"]
out.mkdir(parents=True, exist_ok=True)
name = f"Stream-HQ-Lite-update-{info['version']}.zip"
with zipfile.ZipFile(out / name, "w", zipfile.ZIP_DEFLATED) as bundle:
    bundle.writestr("update.json", json.dumps({"version": info["version"], "notes": info["notes"]}))
    for path in sorted((root / "app/program").rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            bundle.write(path, "program/" + path.relative_to(root / "app/program").as_posix())
digest = hashlib.sha256((out / name).read_bytes()).hexdigest()
(out / "latest.json").write_text(json.dumps(dict(version=info["version"], file=name, sha256=digest, notes=info["notes"]), indent=1), encoding="utf-8")
print(name, digest)
