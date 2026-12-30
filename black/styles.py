"""Local, data-only style packs. Paths in a pack stay inside its directory."""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from .paths import ASSETS, USER_PACKS

log = logging.getLogger(__name__)

DEFAULT = "default"
_KEY = re.compile(r"[a-z0-9_-]{1,48}")
# Fallback for packs written before ``sources`` existed; the default pack keeps
# the five v1.9.6 sources in their original order.
LEGACY_SOURCES = {
    "auto": ["genshin"],
    "manual": ["mys", "voice_csv", "pixiv", "bilibili", "local"],
}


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
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ValueError(value)


def _str_list(value, name) -> list[str]:
    ok = isinstance(value, list) and all(isinstance(x, str) and x.strip() for x in value)
    if not ok:
        raise ValueError(name)
    return list(value)


def _sources(pack, key) -> None:
    """Validate the optional ``sources`` declaration (structure only)."""
    sources = pack.get("sources")
    if sources is None:
        return
    if not isinstance(sources, dict):
        raise ValueError("sources")
    for field in ("auto", "manual"):
        if field in sources:
            _str_list(sources[field], f"sources.{field}")
    tags = sources.get("tags", {})
    if not isinstance(tags, dict) or not all(
        isinstance(v, list) and all(isinstance(t, str) for t in v) for v in tags.values()
    ):
        raise ValueError("sources.tags")
    pack["sources"] = sources


def _fonts(pack, root: Path) -> None:
    """Validate the optional ``fonts.display`` declaration."""
    fonts = pack.get("fonts")
    if fonts is None:
        return
    if not isinstance(fonts, dict):
        raise ValueError("fonts")
    display = fonts.get("display")
    if display is not None:
        if not isinstance(display, dict) or not isinstance(display.get("family"), str):
            raise ValueError("fonts.display")
        try:
            display["file"] = str(_asset(root, display["file"]))
        except (KeyError, ValueError) as exc:
            log.warning("风格包 %s 的字体文件缺失，已回退默认字体：%s", pack.get("name"), exc)
            fonts.pop("display", None)
    if not fonts:
        pack.pop("fonts", None)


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
    _sources(pack, key)
    _fonts(pack, root)
    pack.update(key=key, root=root, dialogues=dialogue)
    return pack


base = _load(ASSETS, DEFAULT)
current = base
packs = {DEFAULT: base}
invalid = []
_user_keys: set[str] = set()
_LOAD_ERRORS = (ValueError, TypeError, KeyError, AttributeError, OSError, RuntimeError)


def _scan(folder: Path) -> None:
    if not folder.is_dir():
        return
    for path in sorted(folder.glob("*/pack.json")):
        key = path.parent.name
        try:
            if key in packs:
                raise ValueError("与已有风格包同名")
            if not _KEY.fullmatch(key):
                raise ValueError("目录名只能使用小写字母、数字、短横线")
            packs[key] = _load(path.parent, key)
            _user_keys.add(key)
        except _LOAD_ERRORS as exc:
            invalid.append(key)
            log.warning("风格包 %s 未载入：%s", key, exc)


def discover_builtin() -> None:
    """Load the packs shipped with the app (bad ones are a release error)."""
    for path in sorted((ASSETS / "styles").glob("*/pack.json")):
        key = path.parent.name
        if key in packs:
            continue
        packs[key] = _load(path.parent, key)


def discover_user() -> None:
    """Rescan ``data/styles``; packs removed on disk disappear from the list."""
    for key in list(_user_keys):
        packs.pop(key, None)
        _user_keys.discard(key)
    # Built-in packs raise on a broken manifest, so every ``invalid`` entry
    # came from the user folder and must be rebuilt from scratch.
    invalid.clear()
    _scan(USER_PACKS)


def discover() -> None:
    """Full reload: built-in packs first, then the user's folder."""
    invalid.clear()
    packs.clear()
    _user_keys.clear()
    packs[DEFAULT] = base
    discover_builtin()
    discover_user()


def rebind_current() -> None:
    """Point ``current`` at the freshly loaded copy; keep the old one if gone."""
    global current
    key = current["key"]
    fresh = packs.get(key)
    if fresh is not None:
        current = fresh
    else:
        log.warning("当前风格包 %s 的目录已不存在，本次运行继续使用已载入的内容", key)


def declared_sources(key: str, field: str) -> list[str]:
    pack = packs.get(key) or {}
    sources = pack.get("sources") or {}
    value = sources.get(field) or []
    return [x for x in value if isinstance(x, str)]


def auto_sources(key: str) -> list[str]:
    return declared_sources(key, "auto")


def manual_sources(key: str) -> list[str]:
    return declared_sources(key, "manual")


def source_tags(key: str, source: str) -> list[str]:
    pack = packs.get(key) or {}
    tags = (pack.get("sources") or {}).get("tags") or {}
    value = tags.get(source) or []
    return [x for x in value if isinstance(x, str) and x.strip()]


def activate(key):
    global current
    current = packs[key]
    from . import characters, whispers
    characters.refresh_gallery()
    whispers.refresh_collection()


discover_builtin()



def emblem(element, variant):
    if not current.get("emblems"):
        return None
    for name in (f"{element}_{variant}.svg", f"{element}.svg"):
        try:
            return _asset(current["root"], str(Path(current["emblems"]) / name))
        except ValueError:
            continue
    return None
