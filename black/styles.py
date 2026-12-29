"""Local, data-only style packs. Paths in a pack stay inside its directory."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .paths import ASSETS, DATA_DIR

DEFAULT = "default"
USER_PACKS = DATA_DIR / "styles"


def _read(root: Path, filename: str) -> dict:
    return json.loads(_asset(root, filename).read_text("utf-8-sig"))


def _asset(root: Path, name: str) -> Path:
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(name)
    return path


def _required(mapping, *keys):
    for key in keys:
        if not isinstance(mapping[key], str) or not mapping[key].strip():
            raise ValueError(key)


def _color(value):
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ValueError(value)


def _load(root: Path, key: str) -> dict:
    pack = _read(root, "pack.json")
    _required(pack, "name", "title", "caption", "user", "badge", "milestones", "location", "whisper", "default")
    _required(pack, "pet", "pet_icon", "study", "chat", "welcome", "joined")
    if "emblems" in pack:
        _required(pack, "emblems")
    for name in ("icon", "brand_day", "brand_night"):
        pack[name] = str(_asset(root, pack[name]))
    for mode in ("dark", "light"):
        palette = pack[mode]
        if key != DEFAULT and palette.keys() != base[mode].keys():
            raise ValueError(mode)
        for value in palette.values():
            _color(value)
    if "default" not in pack["elements"]:
        raise ValueError("elements")
    for entry in pack["elements"].values():
        _required(entry, "label")
        _color(entry["color"])
        _color(entry["dark"])
    if not isinstance(pack["greetings"], list) or len(pack["greetings"]) != 6 or not all(isinstance(x, str) for x in pack["greetings"]):
        raise ValueError("greetings")
    pack["characters"] = _read(root, pack["gallery"])["characters"]
    names = set()
    ids = set()
    for person in pack["characters"]:
        _required(person, "id", "name", "title")
        if re.search(r'[\\/:*?"<>|]', person["name"]) or person["name"] in (".", ".."):
            raise ValueError("name")
        _color(person["color"])
        if not person["looks"] or person["id"] in ids or person["name"] in names:
            raise ValueError("gallery")
        ids.add(person["id"])
        names.add(person["name"])
        for look in person["looks"]:
            _required(look, "id", "label", "art")
            if key != DEFAULT:
                for field in ("art", "thumb"):
                    look[field] = str(_asset(root, look.get(field) or look["art"]))
                if look.get("orientation", "portrait") not in ("portrait", "landscape"):
                    raise ValueError("orientation")
    if pack["default"] not in ids:
        raise ValueError("default")
    dialogue = _read(root, "dialogues.json")
    for name, speaker in dialogue["speakers"].items():
        _required(speaker, "title")
        _color(speaker["color"])
        speaker["avatar"] = str(_asset(root, speaker["avatar"]))
    for aliases in dialogue.get("aliases", {}).values():
        if not isinstance(aliases, list) or not all(isinstance(alias, str) for alias in aliases):
            raise ValueError("aliases")
    for profile in dialogue["profiles"].values():
        if not all(isinstance(value, str) for value in profile.values()):
            raise ValueError("profile")
        _required(profile, "identity", "voice")
    for quote in dialogue["quotes"]:
        _required(quote, "speaker", "text")
        if not isinstance(quote["tags"], list) or not all(isinstance(t, str) for t in quote["tags"]):
            raise ValueError("tags")
    if not any("default" in q["tags"] for q in dialogue["quotes"]):
        raise ValueError("quotes")
    if key != DEFAULT:
        if not names <= dialogue["speakers"].keys() or not names <= dialogue["profiles"].keys():
            raise ValueError("speakers")
        if {q["speaker"] for q in dialogue["quotes"]} != names:
            raise ValueError("quotes")
    if not isinstance(pack.get("order", []), list) or not all(isinstance(x, str) for x in pack.get("order", [])):
        raise ValueError("order")
    pack.update(key=key, root=root, dialogues=dialogue)
    return pack


base = _load(ASSETS, DEFAULT)
current = base
packs = {DEFAULT: base}
invalid = []


def discover():
    invalid.clear()
    packs.clear()
    packs[DEFAULT] = base
    for folder in (ASSETS / "styles", USER_PACKS):
        for path in sorted(folder.glob("*/pack.json")):
            key = path.parent.name
            try:
                if key in packs or not re.fullmatch(r"[a-z0-9_-]{1,48}", key):
                    raise ValueError(key)
                packs[key] = _load(path.parent, key)
            except (ValueError, TypeError, KeyError, AttributeError, OSError, RuntimeError):
                invalid.append(key)


def activate(key):
    global current
    current = packs[key]
    from . import characters, whispers
    characters.refresh_gallery()
    whispers.refresh_collection()


discover()


def emblem(element, variant):
    if not current.get("emblems"):
        return None
    for name in (f"{element}_{variant}.svg", f"{element}.svg"):
        try:
            return _asset(current["root"], str(Path(current["emblems"]) / name))
        except ValueError:
            continue
    return None
