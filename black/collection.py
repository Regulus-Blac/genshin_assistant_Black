"""Read the local resource index without loading network or image libraries."""
import hashlib
import json

from .paths import DATA_DIR

LIBRARY = DATA_DIR / "collection"
INDEX = LIBRARY / "index.json"


TITLES = {
    "达妮卡": "冬宫侍影",
    "安娜丝塔夏": "霜冕昭苏",
    "兹白": "驹隙隐泉",
    "莉奈娅": "博闻异旅",
    "米提亚": "列律名虚",
    "瓦列里": "霆骇军垒",
    "薇斯纳": "雪宴之锋",
    "沃雅妮莎": "幽歌萦渊",
    "伊涅芙": "白铁锻身，赤心铸魂",
    "菲林斯": "诡灯陌影",
    "奥黛塔": "翾风回雪",
    "阿罗夏": "疾掠弋缇",
    "哥伦比娅": "空月归乡",
    "桑多涅": "镜水析谬",
    "菈乌玛": "永月的祀歌",
    "奈芙尔": "湮沙的秘闻",
    "雅珂达": "系风攘影",
    "爱诺": "妙械咣咣铛",
    "叶洛亚": "魇夜燃芯"
}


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
            characters.append(dict(id=cid, name=name, pronoun=person["pronoun"], title=TITLES.get(name, "旅途中的新朋友"),
                                   looks=looks, default_look=looks[0]["id"], element="default", color="#d9bc7d"))
