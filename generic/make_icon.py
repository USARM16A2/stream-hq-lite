"""Draws icon.png, the neutral icon for people who download the shared version. Needs Pillow."""
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw

S = 2048
ramp = Image.linear_gradient("L").resize((S, S))
mix = ImageChops.add(ramp, ramp.transpose(Image.ROTATE_90), scale=2)
tile = Image.composite(Image.new("RGB", (S, S), "#7b2dff"), Image.new("RGB", (S, S), "#00c2ff"), mix)
mark = Image.new("L", (S, S), 0)
d = ImageDraw.Draw(mark)
c = S // 2
d.polygon([(c - 260, c - 420), (c - 260, c + 420), (c + 430, c)], fill=255)  # play
d.line([(c - 260, c - 420), (c - 260, c + 420), (c + 430, c), (c - 260, c - 420), (c - 260, c)], fill=255, width=110, joint="curve")
r = 860
for a in (-38, 142):  # live waves
    d.arc((c - r, c - r, c + r, c + r), a, a + 76, fill=255, width=170)
tile.paste("white", (0, 0), mark)
shape = Image.new("L", (S, S), 0)
ImageDraw.Draw(shape).rounded_rectangle((16, 16, S - 17, S - 17), 440, fill=255)
tile.putalpha(shape)
tile.resize((512, 512), Image.LANCZOS).save(Path(__file__).with_name("icon.png"))
