"""Public resource adapters and a portable, user-owned character collection.

Sources live in a registry.  Which ones a theme offers is declared by the
theme itself (``pack.json`` → ``sources``); the three common sources (Pixiv,
B 站, 本地文件) are available everywhere.  Everything a user collects is
written into the storage of the pack that was active at the time.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import quote, urlsplit

import requests
from PIL import Image, ImageOps

from . import styles
from .media_import import BILI_HEADERS, BVID_RE, UA, bilibili_search, clean_html
from .theme_library import DEFAULT, index_path, voice_dir
from .voices import AUDIO_SUFFIXES

log = logging.getLogger(__name__)
CSV_ROOT = "https://raw.githubusercontent.com/CSUSTers/mys-voice-genshin/main/res/csv/"
PIXIV = "https://www.pixiv.net/ajax/"
COMMON_SOURCES = ("pixiv", "bilibili", "local")


@dataclass(frozen=True)
class SourceSpec:
    """One place material can come from.

    ``search`` lists candidates for the manual flow, ``catalog`` + ``collect``
    implement the one-click automatic flow of a theme.
    """

    id: str
    label: str
    kinds: tuple[str, ...]
    placeholder: str
    search: Callable[[str, str, str], list] | None = field(default=None, repr=False)
    catalog: Callable[[str], dict] | None = field(default=None, repr=False)
    collect: Callable[[dict, str], tuple] | None = field(default=None, repr=False)


_REGISTRY: dict[str, SourceSpec] = {}
_loaded = False


def register_source(spec: SourceSpec) -> None:
    _REGISTRY[spec.id] = spec


def _ensure_registered() -> None:
    """Import the modules that register theme-specific adapters (once)."""
    global _loaded
    if _loaded:
        return
    _loaded = True
    try:
        from . import auto_resources, pack_sources  # noqa: F401
    except Exception as exc:  # a broken adapter must not take the dialog down
        log.warning("部分素材来源不可用：%s", exc)


def registered_sources() -> dict[str, SourceSpec]:
    _ensure_registered()
    return dict(_REGISTRY)


def _manual_ids(key: str) -> list[str]:
    declared = styles.manual_sources(key)
    known = registered_sources()
    for sid in declared:
        if sid not in known:
            log.warning("风格包 %s 声明了未注册的来源 %s，已忽略", key, sid)
    extra = [sid for sid in declared if sid in known and sid not in COMMON_SOURCES]
    return list(dict.fromkeys(extra + list(COMMON_SOURCES)))


def manual_sources(key: str) -> list[SourceSpec]:
    """Sources shown in the manual dropdown: the pack's own, then the common ones."""
    known = registered_sources()
    return [known[sid] for sid in _manual_ids(key) if sid in known]


def auto_sources(key: str) -> list[SourceSpec]:
    """Automatic adapters this pack declares, in declaration order."""
    known = registered_sources()
    out = []
    for sid in styles.auto_sources(key):
        spec = known.get(sid)
        if spec is None:
            log.warning("风格包 %s 声明了未注册的自动来源 %s，已忽略", key, sid)
        elif spec.collect is not None:
            out.append(spec)
    return out


def auto_source(key: str) -> SourceSpec | None:
    """First automatic adapter of the pack (``None`` when none is declared)."""
    sources = auto_sources(key)
    return sources[0] if sources else None


@dataclass
class Resource:
    title: str
    source: str
    media: str | Path = ""
    text: str = ""
    preview: str = ""


def fetch(url: str, **params) -> bytes:
    if url.startswith("//"):
        url = "https:" + url
    host = urlsplit(url).hostname or ""
    headers = {"User-Agent": UA}
    if host.endswith(".mihoyo.com"):
        headers.update({"Referer": "https://baike.mihoyo.com/", "Accept-Encoding": "identity"})
    if host.endswith(".biligame.com"):
        headers["Referer"] = "https://wiki.biligame.com/"
    if host == "bbs-api.miyoushe.com":
        headers["Referer"] = "https://www.miyoushe.com/"
    if host.endswith((".pixiv.net", ".pximg.net")):
        headers["Referer"] = "https://www.pixiv.net/"
    if host.endswith((".bilibili.com", ".hdslb.com")):
        headers.update(BILI_HEADERS)
    with requests.get(url, params=params, headers=headers, timeout=(5, 15), stream=True) as response:
        response.raise_for_status()
        buf = bytearray()
        for part in response.iter_content(65536):
            buf.extend(part)
            if len(buf) > 24 * 1024**2:
                raise ValueError("单份资源不能超过 24 MB")
        return bytes(buf)


def _api(url, **params):
    data = json.loads(fetch(url, **params))
    if data.get("error") or data.get("code") or data.get("retcode"):
        raise ValueError(data.get("message") or "来源暂时不可用")
    return data.get("body") or data.get("data") or {}


def lines(text, source):
    return [Resource(t[:35], source, text=t) for line in text.splitlines()
            if (t := line.strip()) and len(t) <= 500]


def _search_voice_csv(kind: str, query: str, key: str) -> list[Resource]:
    url = CSV_ROOT + quote(query, safe="") + ".csv"
    rows = csv.DictReader(io.StringIO(fetch(url).decode("utf-8-sig")))
    return [Resource(r["topic"], url, r["audio"] if kind == "语音" else "", r["text"].strip())
            for r in rows if r.get("text", "").strip() and
            (kind == "文本" or r.get("audio", "").startswith("https://"))]


def _search_pixiv(kind: str, query: str, key: str) -> list[Resource]:
    match = re.fullmatch(r"(?:https?://[^/]+/(?:\w+/)?artworks/)?(\d+)/?(?:\?.*)?", query)
    if match:
        iid = match[1]
        detail = _api(PIXIV + "illust/" + iid)
        if detail.get("xRestrict", 1):
            raise ValueError("仅支持公开的全年龄作品")
        pages = _api(PIXIV + f"illust/{iid}/pages")
        return [Resource(f"{detail['title']} · {i}", f"https://www.pixiv.net/artworks/{iid}",
                         page["urls"]["original"], preview=page["urls"]["small"])
                for i, page in enumerate(pages, 1)]
    result = _api(PIXIV + "search/artworks/" + quote(query, safe=""), word=query, mode="safe", p=1)
    return [Resource(f"{x['title']} · {x['userName']}", "https://www.pixiv.net/artworks/" + str(x["id"]),
                     "pixiv:" + str(x["id"]), preview=x["url"])
            for x in result.get("illustManga", {}).get("data", [])
            if x.get("id") and x.get("url") and x.get("xRestrict") == 0]


def _search_mys(kind: str, query: str, key: str) -> list[Resource]:
    match = re.search(r"(?:article/|^)(\d+)", query)
    if not match:
        raise ValueError("请粘贴米游社文章链接或帖子编号")
    post = _api("https://bbs-api.miyoushe.com/post/wapi/getPostFull", gids=2, post_id=match[1], read=1)["post"]["post"]
    url = "https://www.miyoushe.com/ys/article/" + match[1]
    if kind == "文本":
        return lines("\n".join(clean_html(p) for p in re.split(r"</p>|<br\s*/?>", post["content"])), url)
    return [Resource(f"{post['subject']} · {i}", url, link)
            for i, link in enumerate(post.get("images", []), 1)]


def _search_bilibili(kind: str, query: str, key: str) -> list[Resource]:
    match = BVID_RE.search(query)
    if match:
        data = _api("https://api.bilibili.com/x/web-interface/view", bvid=match[1])
        url = "https://www.bilibili.com/video/" + match[1]
        if kind == "文本":
            return lines(data.get("desc", ""), url)
        return [Resource(data["title"], url, data["pic"])] + [
            Resource(p["part"], url, p["first_frame"]) for p in data.get("pages", []) if p.get("first_frame")]
    if kind == "文本":
        raise ValueError("读取视频简介需要 BV 号或视频链接")
    return [Resource(x.title, x.url, x.pic) for x in bilibili_search(query) if x.pic]


def search(source: str, kind: str, query: str, key: str | None = None) -> list[Resource]:
    """List candidates from ``source`` for the pack ``key`` (default: current)."""
    spec = registered_sources().get(source)
    if spec is None or spec.search is None:
        return []
    return spec.search(kind, query, key or styles.current["key"])


def local_files(paths, kind):
    out = []
    for filename in paths:
        path = Path(filename)
        if kind == "文本":
            if path.stat().st_size > 1024**2:
                raise ValueError("文本文件请控制在 1 MB 以内")
            out.extend(lines(path.read_text("utf-8-sig"), path.name))
        else:
            out.append(Resource(path.stem, path.name, path, path.stem if kind == "语音" else ""))
    return out


def media_bytes(row: Resource, preview=False) -> bytes:
    if isinstance(row.media, Path):
        if row.media.stat().st_size > 24 * 1024**2:
            raise ValueError("单份资源不能超过 24 MB")
        return row.media.read_bytes()
    url = row.preview if preview and row.preview else row.media
    if url.startswith("pixiv:"):
        url = _api(PIXIV + "illust/" + url.split(":")[1])["urls"]["original"]
    return fetch(url)


def picture(raw: bytes, size: int) -> Image.Image:
    with Image.open(io.BytesIO(raw)) as img:
        if img.width * img.height > 40000000:
            raise ValueError("图片过大，请先缩小到 4000 万像素以内")
        img.thumbnail((size, size), Image.Resampling.LANCZOS)
        return ImageOps.exif_transpose(img).convert("RGBA")


def voice_bytes(raw):
    """Some public voice clips use Ogg inside a file named .mp3."""
    if not raw.startswith(b"OggS"):
        return raw
    from .media_import import ffmpeg_executable
    executable = ffmpeg_executable()
    if not executable:
        raise ValueError("转换语音需要 FFmpeg")
    result = subprocess.run(
        [executable, "-v", "error", "-f", "ogg", "-i", "pipe:0", "-vn",
         "-codec:a", "libmp3lame", "-b:a", "128k", "-f", "mp3", "pipe:1"],
        input=raw, capture_output=True, timeout=25, check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return result.stdout


def save_batch(key: str, name: str, pronoun: str, kind: str, rows) -> tuple[int, list[str]]:
    """Store ``rows`` under ``name`` inside the library of pack ``key``."""
    if not re.fullmatch(r"[\w ·\-]{1,36}", name) or Path(name).is_reserved():
        raise ValueError("角色名请使用中英文、数字、空格、间隔号或短横线")
    index = index_path(key)
    library = index.parent
    voices = voice_dir(key)
    library.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(index.read_text("utf8")) if index.exists() else {}
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except (ValueError, OSError):
        data = {}
    person = data.setdefault(name, {"pronoun": pronoun, "items": {}})
    if pronoun:
        person["pronoun"] = pronoun
    items = person["items"]
    errors = []
    added = 0
    for row in rows:
        try:
            if isinstance(row.media, str) and row.media and any(
                old.get("remote") == row.media and old.get("kind") == kind and
                ((library / (item + ".png")).exists() if kind == "立绘"
                 else (voices / name / old["file"]).exists())
                for item, old in items.items()
            ):
                continue
            raw = media_bytes(row) if row.media else row.text.encode()
            item = hashlib.sha256(kind.encode() + raw).hexdigest()[:24]
            if item in items:
                continue
            entry = dict(title=row.title, source=row.source, text=row.text, kind=kind, pack=key)
            if isinstance(row.media, str) and row.media and "?" not in row.media:
                entry["remote"] = row.media
            if kind == "立绘":
                image = picture(raw, 2560)
                entry["orientation"] = "portrait" if image.width <= image.height else "landscape"
                image.save(library / (item + ".png"))
                image.thumbnail((300, 400))
                image.save(library / (item + "-small.png"))
            elif kind == "语音":
                suffix = Path(str(row.media).split("?")[0]).suffix.lower()
                if suffix not in AUDIO_SUFFIXES or not raw or raw.lstrip().startswith(b"<"):
                    raise ValueError("未取得有效语音")
                if suffix == ".mp3":
                    raw = voice_bytes(raw)
                folder = voices / name
                folder.mkdir(parents=True, exist_ok=True)
                entry["file"] = item + suffix
                (folder / entry["file"]).write_bytes(raw)
            items[item] = entry
            added += 1
        except Exception as exc:
            errors.append(f"{row.title} · {exc}")
    if added:
        tmp = index.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf8")
            tmp.replace(index)
        except OSError:
            # The index on disk is untouched; the orphan picture is harmless.
            log.warning("风格包 %s 的收藏索引写入失败", key, exc_info=True)
            raise
    return added, errors


register_source(SourceSpec("voice_csv", "角色语音库", ("语音", "文本"),
                          "角色中文名，留空使用上方角色名", _search_voice_csv))
register_source(SourceSpec("pixiv", "Pixiv", ("立绘",),
                          "关键词、作品链接或编号，输入编号可展开多图", _search_pixiv))
register_source(SourceSpec("mys", "米游社", ("立绘", "文本"),
                          "粘贴文章链接或帖子编号", _search_mys))
register_source(SourceSpec("bilibili", "B 站", ("立绘", "文本"),
                          "关键词、BV 号或视频链接，可取封面与简介", _search_bilibili))
register_source(SourceSpec("local", "本地文件", ("立绘", "语音", "文本"),
                          "支持多选，UTF-8 文本每行一条，单行最多 500 字"))

__all__ = ["DEFAULT", "Resource", "SourceSpec", "register_source", "manual_sources", "auto_sources",
           "auto_source", "search", "local_files", "media_bytes", "picture", "voice_bytes",
           "save_batch", "fetch", "lines"]
