"""Deterministic character matches and short Chinese companion lines."""
import html
import json
import re
from urllib.parse import quote

from . import resources as res
from .theme_library import DEFAULT

CATALOG = "https://gi.yatta.moe/api/v2/chs/avatar"
WIKI = "https://wiki.biligame.com/ys/"


def catalog():
    items = json.loads(res.fetch(CATALOG))["data"]["items"]
    return {v["name"]: v for v in items.values()
            if v.get("region") != "MAINACTOR" and v.get("icon", "").startswith("UI_AvatarIcon_")}


def official_lines(name):
    root = "https://api-takumi-static.mihoyo.com/common/blackboard/ys_obc/v1/home/content/list"
    data = json.loads(res.fetch(root, app_sn="ys_obc", channel_id=25))["data"]
    cid = next(x["content_id"] for group in data["list"] for x in group["list"] if x["title"] == name)
    url = "https://act-api-takumi-static.mihoyo.com/hoyowiki/genshin/wapi/entry_page"
    page = json.loads(res.fetch(url, entry_page_id=cid))["data"]["page"]
    if page["name"] != name:
        raise ValueError("角色名不匹配")
    source = f"https://baike.mihoyo.com/ys/obc/content/{cid}/detail"
    for module in page["modules"]:
        for component in module["components"]:
            if component["component_id"] == "role_voice":
                for tab in json.loads(component["data"])["list"]:
                    if tab["tab_name"] == "汉语":
                        return {r["name"]: res.Resource(r["name"], source, r["audio_url"], r["content"])
                                for r in tab["table"] if r.get("audio_url", "").startswith("https://act-upload.mihoyo.com/")
                                and 6 <= len(r["content"]) <= 120}
    return {}


def spoken_lines(name):
    url = WIKI + quote(name + "语音")
    try:
        page = res.fetch(url).decode("utf8")
    except Exception:
        page = ""
    choices = {}
    for row in page.split("display: table;overflow: hidden;")[1:]:
        title = re.search(r"font-weight:bold[^>]*>([^<]+)", row)
        sound = re.search(r'data-src="([^"]+\.mp3)"', row)
        line = re.search(r'class="voice_text_chs vt_active">(.*?)</div>', row, re.S)
        if not (title and line):
            continue
        link = html.unescape(sound[1]) if sound else ""
        text = res.clean_html(line[1]).strip()
        if (link and not link.startswith("https://patchwiki.biligame.com/images/ys/")) or not 6 <= len(text) <= 120:
            continue
        topic = title[1].strip()
        choices.setdefault(topic, res.Resource(topic, url, link, text))
    if not any(r.media for r in choices.values()):
        try:
            choices = official_lines(name) or choices
        except Exception:
            if not choices:
                raise ValueError("中文语音图鉴暂不可用，请稍后重试")
    priority = ("早上好", "闲聊", "晚上好", "中午好", "晚安", "初次见面")
    selected = []
    for tag in priority:
        matches = [r for r in choices.values() if tag in r.title]
        if matches:
            selected.append(min(matches, key=lambda r: len(r.text)))
    return (selected + [r for r in choices.values() if r not in selected])[:3]


def collect(entry, key=DEFAULT):
    """Fetch the wish art, Chinese voice lines and quotes of one Genshin character."""
    name = entry["name"]
    pronoun = "他" if entry["bodyType"] in ("BOY", "MALE") else "她"
    added, errors = 0, []

    def save(kind, rows):
        nonlocal added
        count, failed = res.save_batch(key, name, pronoun, kind, rows)
        added += count
        errors.extend(failed)

    icon = entry["icon"].replace("UI_AvatarIcon_", "UI_Gacha_AvatarImg_")
    if not re.fullmatch(r"UI_Gacha_AvatarImg_\w+", icon):
        raise ValueError("角色图鉴编号异常")
    save("立绘", [res.Resource(name + " · 祈愿", CATALOG + "/" + str(entry["id"]),
                            "https://gi.yatta.moe/assets/UI/" + icon + ".png")])
    try:
        lines = spoken_lines(name)
        if not lines:
            raise ValueError("未找到配套中文台词")
        audio = [r for r in lines if r.media]
        if audio:
            save("语音", audio)
        else:
            errors.append("公开图鉴暂无中文音频，已保留台词")
        save("文本", [res.Resource(r.title, r.source, text=r.text) for r in lines])
    except Exception as exc:
        errors.append(str(exc))
    return added, errors

# The Genshin catalog is the default theme's one-click source.  Look the
# functions up at call time so tools can patch them.
res.register_source(res.SourceSpec("genshin", "原神图鉴", (), "", None,
                                   catalog=lambda key: catalog(), collect=lambda entry, key: collect(entry, key)))
