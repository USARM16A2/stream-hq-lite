"""Color templates for the app and the overlay, and the shades worked out from the four colors a person picks."""
import re

FACE, TEXT = "#0b0e0c", "#ffffff"
# id, name, main color, second color, background, text
TEMPLATES = [dict(zip(("id", "name", "accent", "second", "face", "text"), row)) for row in (
    ("dark", "Dark mode", "#e4e7ec", "#7d8794", "#121417", "#ffffff"),
    ("light", "Light mode", "#2f5bd8", "#93a9e8", "#ffffff", "#14171c"),
    ("avarice777", "Avarice777", "#e6bd67", "#c8102e", "#0b0b0d", "#faf6ef"),
    ("jsantos", "J Santos", "#39ff14", "#ffc72c", FACE, TEXT),
    ("neon", "Neon green", "#39ff14", "#39ff14", FACE, TEXT),
    ("arcade", "Retro arcade", "#00f0ff", "#ff2bd6", "#170b2e", "#ffffff"),
    ("sea", "Deep sea", "#2fd0e6", "#1b6fd8", "#071a2b", "#eefaff"),
    ("moon", "Blood moon", "#ff5a4d", "#8a1216", "#160708", "#ffeceb"),
    ("zombie", "Zombie breath", "#a4d65e", "#8a63c9", "#1a1f17", "#f3f7ea"),
    ("gum", "Bubblegum", "#ff8acb", "#8ee3ff", "#3a1233", "#fff3fb"),
    ("toxic", "Radioactive", "#e9ff2e", "#ff8a00", "#15170a", "#fcffe6"),
    ("banana", "Banana split", "#9c4212", "#f2b705", "#fff3b0", "#3b2a12"),
)]


def is_color(value):
    return bool(re.fullmatch(r"#[0-9a-fA-F]{6}", str(value)))


def find(identity):
    return next((t for t in TEMPLATES if t["id"] == identity), None)


def rgb(color):
    return [int(color[i:i + 2], 16) for i in (1, 3, 5)]


def mix(one, two, share):
    return "#" + "".join(f"{round(a + (b - a) * share):02x}" for a, b in zip(rgb(one), rgb(two)))


def contrast(one, two):
    def light(color):
        r, g, b = ((c / 255 / 12.92) if c / 255 <= 0.03928 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in rgb(color))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    high, low = sorted((light(one), light(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def current(settings):
    """The four colors in use. An empty second color follows the main one."""
    c = settings["colors"]
    return dict(accent=settings["accent"], second=c["second"] or settings["accent"], face=c["face"], text=c["text"])


def template(settings):
    now = {k: v.lower() for k, v in current(settings).items()}
    return next((t["id"] for t in TEMPLATES if all(t[k] == v for k, v in now.items())), "")


def overlay(settings):
    """What overlay pages get. Small labels use the main color, or the text color where that would be hard to read."""
    c = current(settings)
    return dict(second=c["second"], face=c["face"], text=c["text"], label=c["accent"] if contrast(c["accent"], c["face"]) >= 4 else c["text"],
                light=contrast(c["face"], "#000000") > contrast(c["face"], "#ffffff"))


def page(settings):
    """The app's own pages, as CSS variables."""
    c, over = current(settings), overlay(settings)
    face, text, light = c["face"], c["text"], over["light"]
    if (face.lower(), text.lower()) == (FACE, TEXT):  # the look the app has always had
        shades = {"panel": "#141a16", "field": "#202922", "line": "#2f3b32", "text": "#eef5ef", "soft": "#a9b8ac"}
    else:
        shades = {"panel": mix(face, text, .05), "field": mix(face, text, .11), "line": mix(face, text, .2), "text": text, "soft": mix(text, face, .28)}
    if light:  # panels stay bright and the page behind them is a little darker
        shades["panel"], face = face, mix(face, text, .05)
    return {"accent": c["accent"], "second": c["second"], "label": over["label"], "ink": face, **shades, "warn": "#8a4b00" if light else "#ffc857",
            "on-accent": max(("#0b0e0c", "#ffffff"), key=lambda ink: contrast(ink, c["accent"])), "scheme": "light" if light else "dark"}
