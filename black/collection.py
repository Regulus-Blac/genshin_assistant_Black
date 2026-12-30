"""Read the local resource index without loading network or image libraries.

Every pack owns its own index: the default pack keeps the v1.9.6 location
(``data/collection``), other packs live under ``data/library/<pack>/``.
"""
import hashlib
import json

from .theme_library import DEFAULT, index_path
from .aliases import nickname

# Default-pack locations, kept for the v1.9.6 layout and older callers.
INDEX = index_path(DEFAULT)
LIBRARY = INDEX.parent


def library(key: str = DEFAULT) -> dict:
    path = index_path(key)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text("utf8"))
    except (ValueError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def add_looks(characters: list[dict], key: str = DEFAULT) -> None:
    """Merge the pack's collected portraits into ``characters``.

    A name collected in two packs gets two different custom ids, so the two
    entries never share looks, voices or chat history.
    """
    known = {c["name"]: c for c in characters}
    root = index_path(key).parent
    for name, person in library(key).items():
        if not isinstance(person, dict) or not isinstance(person.get("items"), dict):
            continue
        looks = []
        for item_id, item in person["items"].items():
            if not isinstance(item, dict):
                continue
            art = root / (item_id + ".png")
            if item.get("kind") != "立绘" or not art.is_file():
                continue
            looks.append(dict(id=item_id, label=str(item.get("title", ""))[:10],
                              orientation=item.get("orientation", "portrait"),
                              art=str(art), thumb=str(root / (item_id + "-small.png")),
                              source=item.get("source", "")))
        if not looks:
            continue
        if name in known:
            known[name]["looks"].extend(looks)
        else:
            cid = "custom-" + hashlib.sha256((key + "/" + name).encode()).hexdigest()[:16]
            characters.append(dict(id=cid, name=name, pronoun=person.get("pronoun", ""),
                                   title=nickname(name, "新伙伴"), looks=looks,
                                   default_look=looks[0]["id"], element="default", color="#d9bc7d"))
