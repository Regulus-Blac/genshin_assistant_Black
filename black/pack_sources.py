"""Theme-specific material sources without a character catalog.

Two kinds live here:

* tag sources – reuse the Pixiv / B 站 search already in ``resources`` and
  append the tags a theme declares (``pack.json`` → ``sources.tags``);
* MediaWiki sources – public encyclopaedias (Bulbapedia Archives, 神奇宝贝百科)
  queried through their public ``api.php``; plus the official Pokédex page.

Every adapter offers ``search`` (manual flow) and ``collect`` (one-click
automatic flow).  A failing adapter only reports itself; it never falls back
to a site the theme did not declare.
"""
from __future__ import annotations

import json
import logging
import re
from urllib.parse import quote

import requests

from . import resources as res
from . import styles

log = logging.getLogger(__name__)
MAX_LINE_GROUPS = 3
BULBA = "https://archives.bulbagarden.net"
BULBA_API = BULBA + "/api.php"
W52 = "https://wiki.52poke.com"
W52_API = W52 + "/api.php"
POKEMON = "https://www.pokemon.com/us/pokedex"


def tag_query(key: str, source_id: str, query: str) -> str:
    """``query`` plus the first tag the theme declared for ``source_id``."""
    tags = styles.source_tags(key, source_id)
    text = (query or "").strip()
    if not tags:
        return text
    return f"{text} {tags[0]}".strip()


def _reason(exc: Exception) -> str:
    if isinstance(exc, (OSError, requests.RequestException, ValueError)) and not str(exc):
        return "来源暂时不可用，请稍后重试"
    text = str(exc).strip()
    return text or "来源暂时不可用，请稍后重试"


def _collect(key: str, name: str, pronoun: str, search, *, want_art=True, want_text=True, text_followup=None):
    """Run one adapter's ``search`` and store art + up to three lines.

    ``text_followup`` derives lines from the artwork that was just found (a
    video description, an illustration description) before falling back to a
    plain text search.
    """
    added, errors = 0, []
    art = []

    def save(kind, rows):
        nonlocal added
        try:
            count, failed = res.save_batch(key, name, pronoun, kind, rows)
        except OSError as exc:
            errors.append(f"无法保存到本机，请检查磁盘空间或权限（{exc}）")
            return
        added += count
        errors.extend(failed)

    if want_art:
        try:
            art = search("立绘", name, key)
            if art:
                save("立绘", art[:1])
            elif not want_text:
                errors.append("未找到立绘")
        except Exception as exc:
            log.warning("风格包 %s 自动收录立绘失败：%s", key, exc)
            errors.append(_reason(exc))
    if want_text:
        try:
            texts = text_followup(key, name, art) if text_followup else []
            if not texts:
                texts = [r for r in search("文本", name, key) if r.text]
            if texts:
                save("文本", texts[:MAX_LINE_GROUPS])
            elif not errors:
                errors.append("未找到配套台词")
        except Exception as exc:
            log.warning("风格包 %s 自动收录台词失败：%s", key, exc)
            errors.append(_reason(exc))
    return added, errors


# ---------------------------------------------------------------- tag sources
def _search_bilibili_tag(kind: str, query: str, key: str):
    return res.search("bilibili", kind, tag_query(key, "bilibili_tag", query), key)


def _search_pixiv_tag(kind: str, query: str, key: str):
    return res.search("pixiv", kind, tag_query(key, "pixiv_tag", query), key)


def _bilibili_tag_text(key: str, name: str, art) -> list:
    """Description lines of the video whose cover was picked as artwork."""
    for row in art[:2]:
        match = res.BVID_RE.search(f"{row.source} {row.media}")
        if match:
            try:
                return res.search("bilibili", "文本", match[1], key)
            except Exception as exc:
                log.warning("风格包 %s 读取视频简介失败：%s", key, exc)
    return []


def _pixiv_tag_text(key: str, name: str, art) -> list:
    """Description of the illustration that was picked as artwork."""
    for row in art[:2]:
        match = re.fullmatch(r"pixiv:(\d+)", str(row.media))
        if not match:
            continue
        try:
            detail = res._api(res.PIXIV + "illust/" + match[1])
        except Exception as exc:
            log.warning("风格包 %s 读取作品描述失败：%s", key, exc)
            continue
        text = res.lines(res.clean_html(str(detail.get("description") or "")), row.source)
        if text:
            return text
    return []


def _collect_tag(search, text_followup, entry: dict, key: str):
    return _collect(key, entry["name"], entry.get("pronoun", ""), search, text_followup=text_followup)


# ---------------------------------------------------------------- MediaWiki
def _mw(api: str, **params) -> dict:
    data = json.loads(res.fetch(api, format="json", **params))
    if data.get("error"):
        raise ValueError("来源暂时不可用，请稍后重试")
    return data.get("query") or {}


def _search_bulbagarden(kind: str, query: str, key: str):
    if kind != "立绘":
        return []
    query = tag_query(key, "bulbagarden", query) or "Pikachu"
    hits = _mw(BULBA_API, action="query", list="search", srnamespace=6, srlimit=20, srsearch=query).get("search", [])
    titles = [h["title"] for h in hits if str(h.get("title", "")).lower().endswith(".png")]
    if not titles:
        return []
    pages = _mw(BULBA_API, action="query", titles="|".join(titles[:20]), prop="imageinfo", iiprop="url").get("pages", {})
    out = []
    for page in pages.values():
        for info in page.get("imageinfo", []):
            if info.get("url"):
                out.append(res.Resource(page["title"].replace("File:", ""), BULBA + "/wiki/" + quote(page["title"]),
                                        info["url"]))
    return out


def _search_w52poke(kind: str, query: str, key: str):
    if kind != "文本":
        return []
    query = tag_query(key, "w52poke", query) or "皮卡丘"
    hits = _mw(W52_API, action="query", list="search", srlimit=3, srsearch=query).get("search", [])
    titles = [h["title"] for h in hits if h.get("title")]
    if not titles:
        return []
    pages = _mw(W52_API, action="query", titles="|".join(titles), prop="extracts", explaintext=1, exintro=1,
                exlimit=len(titles)).get("pages", {})
    out = []
    for page in pages.values():
        text = str(page.get("extract") or "").strip()
        if text:
            out.extend(res.lines(text, W52 + "/" + quote(page["title"])))
    return out


_SLUGS = {"皮卡丘": "pikachu", "比卡超": "pikachu", "pikachu": "pikachu"}


def _pokedex_page(key: str, query: str) -> tuple[str, str]:
    name = tag_query(key, "pokemon_official", query) or "Pikachu"
    slug = _SLUGS.get(name.lower()) or re.sub(r"[^a-z0-9-]", "", name.lower())
    if not slug:
        raise ValueError("请填写宝可梦的英文名或中文名")
    url = f"{POKEMON}/{slug}"
    return url, res.fetch(url).decode("utf-8", "ignore")


def _search_pokemon_official(kind: str, query: str, key: str):
    url, page = _pokedex_page(key, query)
    out = []
    image = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', page)
    if kind == "立绘" and image:
        out.append(res.Resource("官方图鉴立绘", url, image[1].replace("&amp;", "&")))
    if kind == "文本":
        text = re.search(r'<meta[^>]+name="description"[^>]+content="([^"]+)"', page)
        if text:
            out.extend(res.lines(res.clean_html(text[1]), url))
    return out


def _register() -> None:
    res.register_source(res.SourceSpec("bilibili_tag", "B 站 · 主题标签", ("立绘", "文本"),
                                       "角色名或关键词，自动附带本主题标签", _search_bilibili_tag,
                                       collect=lambda entry, key: _collect_tag(_search_bilibili_tag, _bilibili_tag_text,
                                                                               entry, key)))
    res.register_source(res.SourceSpec("pixiv_tag", "Pixiv · 主题标签", ("立绘", "文本"),
                                       "角色名或关键词，自动附带本主题标签", _search_pixiv_tag,
                                       collect=lambda entry, key: _collect_tag(_search_pixiv_tag, _pixiv_tag_text,
                                                                               entry, key)))
    res.register_source(res.SourceSpec("bulbagarden", "Bulbapedia 图库", ("立绘",),
                                       "宝可梦英文名，例如 Pikachu", _search_bulbagarden,
                                       collect=lambda entry, key: _collect(key, entry["name"], entry.get("pronoun", ""),
                                                                           _search_bulbagarden, want_text=False)))
    res.register_source(res.SourceSpec("w52poke", "神奇宝贝百科", ("文本",),
                                       "宝可梦中文名或页面名", _search_w52poke,
                                       collect=lambda entry, key: _collect(key, entry["name"], entry.get("pronoun", ""),
                                                                           _search_w52poke, want_art=False)))
    res.register_source(res.SourceSpec("pokemon_official", "宝可梦官方图鉴", ("立绘", "文本"),
                                       "宝可梦英文名或中文名", _search_pokemon_official,
                                       collect=lambda entry, key: _collect(key, entry["name"], entry.get("pronoun", ""),
                                                                           _search_pokemon_official)))


_register()