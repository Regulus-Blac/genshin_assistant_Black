"""Read the local resource index without loading network or image libraries."""
import hashlib
import json

from .paths import DATA_DIR
from .aliases import nickname

LIBRARY = DATA_DIR / "collection"
INDEX = LIBRARY / "index.json"


def library():
    if not INDEX.is_file():
        return {}
    try:
        return json.loads(INDEX.read_text("utf8"))
    except (ValueError, OSError):
        return {}


def add_looks(characters):
    known = {c["name"]: c for c in characters}
    for name, person in library().items():
        looks = []
        for key, item in person["items"].items():
            art = LIBRARY / (key + ".png")
            if item["kind"] != "立绘" or not art.is_file():
                continue
            looks.append(dict(id=key, label=item["title"][:10], orientation=item["orientation"],
                              art=str(art), thumb=str(LIBRARY / (key + "-small.png")), source=item["source"]))
        if not looks:
            continue
        if name in known:
            known[name]["looks"].extend(looks)
        else:
            cid = "custom-" + hashlib.sha256(name.encode()).hexdigest()[:16]
            characters.append(dict(id=cid, name=name, pronoun=person["pronoun"], title=nickname(name, "新伙伴"),
                                   looks=looks, default_look=looks[0]["id"], element="default", color="#d9bc7d"))
