"""Makes a download: python make_copy.py generic PYTHON_RUNTIME_FOLDER OUTPUT_FOLDER
For one person, with their name, color and icon already in it, use people/NAME instead of generic.
The folder holds person.json and a square icon picture. Needs Pillow."""
import json, re, shutil, sys, tempfile, zipfile
from pathlib import Path
from PIL import Image, ImageDraw

root = Path(__file__).resolve().parent
person, runtime, out = (Path(a) for a in sys.argv[1:4])
info = json.loads((person / "person.json").read_text(encoding="utf-8"))
assert re.fullmatch(r"#[0-9a-fA-F]{6}", info["accent"])
version = json.loads((root / "app/program/version.json").read_text(encoding="utf-8"))["version"]
about = (f"- My name is {info['person']}. My TikTok username is {info['handle']} and my brand is {info['stream_name']}. My color is {info['color']}.\n- {info['games']}"
         if info["person"] else "- Ask me my name, where I stream and my username there, my stream name, my color and which games I play.")
with tempfile.TemporaryDirectory() as work:
    top = Path(work) / "Stream HQ Lite"
    skip = shutil.ignore_patterns("__pycache__")
    shutil.copytree(root / "app", top / "app", ignore=skip)
    shutil.copytree(root / "tests", top / "tests", ignore=shutil.ignore_patterns("__pycache__", "test_seven_plus.py", "test_minecraft.py", "test_stream_events.py", "test_addon_care.py"))  # those need the add-ons' folders
    shutil.copytree(runtime, top / "runtime", ignore=skip)
    for path in (root / "package").iterdir():
        text = path.read_bytes().decode("utf-8")
        if path.name.startswith("Prompt"):
            text = text.replace("{about}", about)
        (top / path.name).write_bytes(text.encode("utf-8"))
    (top / "app/brand.json").write_text(json.dumps({k: info[k] for k in ("stream_name", "accent", "handle", "template") if k in info} | {"generic": not info["person"]}), encoding="utf-8")
    picture = Image.open(next(p for p in person.iterdir() if p.stem == "icon"))
    if picture.mode != "RGBA":  # a photo or logo with a background becomes round
        side = min(picture.size)
        mask = Image.new("L", (side * 2, side * 2), 0)
        ImageDraw.Draw(mask).ellipse((6, 6, side * 2 - 7, side * 2 - 7), fill=255)
        picture = picture.convert("RGB").crop((0, 0, side, side))
        picture.putalpha(mask.resize((side, side)))
    picture.resize((512, 512), Image.LANCZOS).save(top / "app/icon.png")
    picture.save(top / "app/icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    out.mkdir(parents=True, exist_ok=True)
    target = out / (f"Stream HQ Lite {version} for {info['person']}.zip" if info["person"] else "Stream-HQ-Lite.zip")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(top.rglob("*")):
            if path.is_file():
                bundle.write(path, path.relative_to(work).as_posix())
print(target)
