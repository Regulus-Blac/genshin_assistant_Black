"""Public resource adapters and a portable, user-owned character collection."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlsplit

import requests
from PIL import Image, ImageOps

from .media_import import BILI_HEADERS, BVID_RE, UA, bilibili_search, clean_html
from .collection import INDEX, LIBRARY
from .voices import AUDIO_SUFFIXES, VOICE_DIR

SOURCES = {
    "角色语音库": ("语音", "文本"),
    "Pixiv": ("立绘",),
    "米游社": ("立绘", "文本"),
    "B 站": ("立绘", "文本"),
    "本地文件": ("立绘", "语音", "文本"),
}
CSV_ROOT = "https://raw.githubusercontent.com/CSUSTers/mys-voice-genshin/main/res/csv/"
PIXIV = "https://www.pixiv.net/ajax/"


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


def search(source: str, kind: str, query: str) -> list[Resource]:
    if source == "角色语音库":
        url = CSV_ROOT + quote(query, safe="") + ".csv"
        rows = csv.DictReader(io.StringIO(fetch(url).decode("utf-8-sig")))
        return [Resource(r["topic"], url, r["audio"] if kind == "语音" else "", r["text"].strip())
                for r in rows if r.get("text", "").strip() and
                (kind == "文本" or r.get("audio", "").startswith("https://"))]
    if source == "Pixiv":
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
    if source == "米游社":
        match = re.search(r"(?:article/|^)(\d+)", query)
        if not match:
            raise ValueError("请粘贴米游社文章链接或帖子编号")
        post = _api("https://bbs-api.miyoushe.com/post/wapi/getPostFull", gids=2, post_id=match[1], read=1)["post"]["post"]
        url = "https://www.miyoushe.com/ys/article/" + match[1]
        if kind == "文本":
            return lines("\n".join(clean_html(p) for p in re.split(r"</p>|<br\s*/?>", post["content"])), url)
        return [Resource(f"{post['subject']} · {i}", url, link)
                for i, link in enumerate(post.get("images", []), 1)]
    if source == "B 站":
        match = BVID_RE.search(query)
        if match:
            data = _api("https://api.bilibili.com/x/web-interface/view", bvid=match[1])
            url = "https://www.bilibili.com/video/" + match[1]
            if kind == "文本":
                return lines(data.get("desc", ""), url)
            return [Resource(data["title"], url, data["pic"])] + [
                Resource(p["part"], url, p["first_frame"]) for p in data.get("pages", []) if p.get("first_frame")]
        if kind == "文本":
            raise ValueError("读取视频简介需要 BV 号或完整链接")
        return [Resource(x.title, x.url, x.pic) for x in bilibili_search(query) if x.pic]
    return []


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


def save_batch(name, pronoun, kind, rows):
    if not re.fullmatch(r"[\w ·\-]{1,36}", name) or Path(name).is_reserved():
        raise ValueError("角色名请使用中英文、数字、空格、间隔号或短横线")
    LIBRARY.mkdir(parents=True, exist_ok=True)
    data = json.loads(INDEX.read_text("utf8")) if INDEX.exists() else {}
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
                ((LIBRARY / (key + ".png")).exists() if kind == "立绘"
                 else (VOICE_DIR / name / old["file"]).exists())
                for key, old in items.items()
            ):
                continue
            raw = media_bytes(row) if row.media else row.text.encode()
            key = hashlib.sha256(kind.encode() + raw).hexdigest()[:24]
            if key in items:
                continue
            item = dict(title=row.title, source=row.source, text=row.text, kind=kind)
            if isinstance(row.media, str) and row.media and "?" not in row.media:
                item["remote"] = row.media
            if kind == "立绘":
                image = picture(raw, 2560)
                item["orientation"] = "portrait" if image.width <= image.height else "landscape"
                image.save(LIBRARY / (key + ".png"))
                image.thumbnail((300, 400))
                image.save(LIBRARY / (key + "-small.png"))
            elif kind == "语音":
                suffix = Path(str(row.media).split("?")[0]).suffix.lower()
                if suffix not in AUDIO_SUFFIXES or not raw or raw.lstrip().startswith(b"<"):
                    raise ValueError("未取得有效语音")
                if suffix == ".mp3":
                    raw = voice_bytes(raw)
                folder = VOICE_DIR / name
                folder.mkdir(parents=True, exist_ok=True)
                item["file"] = key + suffix
                (folder / item["file"]).write_bytes(raw)
            items[key] = item
            added += 1
        except Exception as exc:
            errors.append(f"{row.title} · {exc}")
    if added:
        tmp = INDEX.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf8")
        tmp.replace(INDEX)
    return added, errors
