"""Fetch community artwork for the built-in theme packs.

Reads ``tools/pack_art_targets.json`` and tries each declared channel in order.
The first acceptable picture is normalised to PNG and written into the pack,
with its provenance recorded in ``credits.json`` (and ``CREDITS.md``).  When
every channel fails, a generated SVG placeholder is used and marked as such.

Usage (from the repository root):

    python tools/fetch_pack_art.py --dry-run
    python tools/fetch_pack_art.py --pack reef
    python tools/fetch_pack_art.py --pack pikachu --only art/pikachu-01.png
"""
from __future__ import annotations

import argparse
import io
import json
import logging
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from black import resources as res  # noqa: E402

log = logging.getLogger("fetch_pack_art")
TARGETS_FILE = ROOT / "tools" / "pack_art_targets.json"
MAX_PIXELS = 40_000_000


# --------------------------------------------------------------------- target
def load_targets() -> list[dict]:
    return json.loads(TARGETS_FILE.read_text("utf-8"))["packs"]


def candidates(channel: dict, pack: str) -> list:
    kind = channel.get("kind", "立绘")
    if channel["type"] == "bilibili_tag":
        return res.search("bilibili_tag", kind, channel["query"], pack)
    if channel["type"] == "pixiv_tag":
        return res.search("pixiv_tag", kind, channel["query"], pack)
    return res.search(channel["type"], kind, channel["query"], pack)


def download(row, min_long_edge: int) -> Image.Image:
    raw = res.media_bytes(row)
    with Image.open(io.BytesIO(raw)) as source:
        img = ImageOps.exif_transpose(source).convert("RGBA")
    if max(img.size) < min_long_edge:
        raise ValueError(f"尺寸不足：{img.width}x{img.height}")
    if img.width * img.height > MAX_PIXELS:
        img.thumbnail((8000, 8000), Image.Resampling.LANCZOS)
    return img


def save_png(img: Image.Image, path: Path, max_bytes: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    quality = img
    for _ in range(5):
        quality.save(path, "PNG", optimize=True)
        if path.stat().st_size <= max_bytes:
            return
        quality = quality.copy()
        quality.thumbnail((int(quality.width * 0.85), int(quality.height * 0.85)), Image.Resampling.LANCZOS)
    raise ValueError("图片压缩后仍超过大小限制")


def avatar_from(img: Image.Image) -> Image.Image:
    """Square head-and-shoulders crop from the upper part of a standing picture."""
    side = min(img.width, img.height)
    left = max(0, (img.width - side) // 2)
    top = int(img.height * 0.05)
    if top + side > img.height:
        top = max(0, img.height - side)
    return img.crop((left, top, left + side, top + side)).resize((384, 384), Image.Resampling.LANCZOS)


def icon_from(img: Image.Image, background=(77, 107, 254, 255)) -> Image.Image:
    """Round app icon built from the small companion picture."""
    size = 256
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(canvas).ellipse((0, 0, size - 1, size - 1), fill=background)
    thumb = img.copy()
    thumb.thumbnail((size - 28, size - 28), Image.Resampling.LANCZOS)
    mask = Image.new("L", thumb.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, thumb.width - 1, thumb.height - 1), radius=16, fill=255)
    # Multiply with the existing alpha so transparent areas stay transparent
    # (putalpha alone would make the zero-alpha RGB black and opaque).
    thumb.putalpha(ImageChops.multiply(thumb.getchannel("A"), mask))
    canvas.alpha_composite(thumb, ((size - thumb.width) // 2, (size - thumb.height) // 2))
    return canvas


# ------------------------------------------------------------------ placeholders
WHALE_GIRL_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="900" height="1400" viewBox="0 0 900 1400">
<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="#9fc1ff"/><stop offset="1" stop-color="#1b2f6b"/></linearGradient></defs>
<rect width="900" height="1400" fill="#071426"/>
<circle cx="450" cy="330" r="150" fill="#cfe0ff"/>
<path d="M450 180c-120 0-210 90-210 210 0 120 80 200 210 200s210-80 210-200c0-120-90-210-210-210z" fill="url(#g)"/>
<path d="M330 250c-60-60-130-70-180-40 30 70 80 110 150 120z" fill="#4d6bfe"/>
<path d="M570 250c60-60 130-70 180-40-30 70-80 110-150 120z" fill="#4d6bfe"/>
<path d="M300 620c0 300 60 520 150 620 90-100 150-320 150-620z" fill="url(#g)"/>
<path d="M300 780c-120 90-180 200-170 300 90-20 180-80 260-180z" fill="#2f4bbf" opacity=".7"/>
<path d="M600 780c120 90 180 200 170 300-90-20-180-80-260-180z" fill="#2f4bbf" opacity=".7"/>
<circle cx="380" cy="330" r="16" fill="#0b1736"/><circle cx="520" cy="330" r="16" fill="#0b1736"/>
<path d="M410 390c26 20 54 20 80 0" stroke="#0b1736" stroke-width="10" fill="none" stroke-linecap="round"/>
<text x="450" y="1330" font-family="sans-serif" font-size="34" fill="#9fc1ff" text-anchor="middle">鲸鱼娘 · 占位图</text>
</svg>"""

WHALE_CALF_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="800" height="800" viewBox="0 0 800 800">
<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="#bfe0ff"/><stop offset="1" stop-color="#2f4bbf"/></linearGradient></defs>
<rect width="800" height="800" fill="#071426"/>
<ellipse cx="400" cy="470" rx="250" ry="180" fill="url(#g)"/>
<path d="M150 430c-70-70-130-90-180-70 20 80 60 140 140 180z" fill="#4d6bfe"/>
<circle cx="330" cy="420" r="18" fill="#0b1736"/><circle cx="470" cy="420" r="18" fill="#0b1736"/>
<path d="M360 480c22 18 58 18 80 0" stroke="#0b1736" stroke-width="9" fill="none" stroke-linecap="round"/>
<path d="M360 300c0-60 40-90 40-90s40 30 40 90" fill="#9fc1ff" opacity=".8"/>
<text x="400" y="740" font-family="sans-serif" font-size="30" fill="#9fc1ff" text-anchor="middle">欧鲸鲸 · 占位图</text>
</svg>"""

PIKACHU_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="900" height="1200" viewBox="0 0 900 1200">
<rect width="900" height="1200" fill="#fff6c9"/>
<ellipse cx="450" cy="760" rx="240" ry="260" fill="#ffd23f"/>
<path d="M330 520l-70-260 90 20 60 220z" fill="#ffd23f" stroke="#1a1a1a" stroke-width="8"/>
<path d="M300 340l-40-80 60 20 20 60z" fill="#1a1a1a"/>
<path d="M570 520l70-260-90 20-60 220z" fill="#ffd23f" stroke="#1a1a1a" stroke-width="8"/>
<path d="M600 340l40-80-60 20-20 60z" fill="#1a1a1a"/>
<circle cx="370" cy="650" r="34" fill="#e8413c"/><circle cx="530" cy="650" r="34" fill="#e8413c"/>
<circle cx="390" cy="640" r="12" fill="#1a1a1a"/><circle cx="510" cy="640" r="12" fill="#1a1a1a"/>
<path d="M420 710c20 16 40 16 60 0" stroke="#1a1a1a" stroke-width="8" fill="none" stroke-linecap="round"/>
<path d="M640 780l120 40-100 40 120 40-140 30 40 60-120-30" fill="#ffd23f" stroke="#1a1a1a" stroke-width="8" stroke-linejoin="round"/>
<path d="M300 900c-60 40-60 110 0 130M600 900c60 40 60 110 0 130" stroke="#1a1a1a" stroke-width="8" fill="none"/>
<text x="450" y="1140" font-family="sans-serif" font-size="34" fill="#7a5c00" text-anchor="middle">皮卡丘 · 占位图</text>
</svg>"""

PLACEHOLDERS = {"whale_girl": WHALE_GIRL_SVG, "whale_calf": WHALE_CALF_SVG, "pikachu": PIKACHU_SVG}


def placeholder_for(target: str) -> str:
    stem = Path(target).stem
    for key, svg in PLACEHOLDERS.items():
        if stem.startswith(key):
            return svg
    return WHALE_CALF_SVG


# --------------------------------------------------------------------- credits
def _credits_file(root: Path) -> tuple[Path, dict]:
    path = root / "credits.json"
    if path.is_file():
        data = json.loads(path.read_text("utf-8"))
    else:
        data = {}
    data.setdefault("pack", root.name)
    data.setdefault("items", [])
    data.setdefault("fonts", [])
    return path, data


def upsert_item(root: Path, entry: dict) -> None:
    path, data = _credits_file(root)
    data["items"] = [item for item in data["items"] if item.get("file") != entry["file"]] + [entry]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    write_credits_md(root, data)


def upsert_fonts(root: Path, fonts: list[dict]) -> None:
    path, data = _credits_file(root)
    known = {font.get("file") for font in data["fonts"]}
    data["fonts"] = list(data["fonts"]) + [font for font in fonts if font.get("file") not in known]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    write_credits_md(root, data)


def write_credits_md(root: Path, data: dict) -> None:
    lines = [f"# {data['pack']} 素材来源", "", "本主题包内置的素材与字体如下。", ""]
    if data["items"]:
        lines += ["## 图片", "", "| 文件 | 用途 | 来源 | 作者 | 许可 |", "|---|---|---|---|---|"]
        for item in data["items"]:
            lines.append(f"| {item.get('file')} | {item.get('role', '')} | {item.get('source', '')} | "
                         f"{item.get('author', '')} | {item.get('license', '')} |")
        lines.append("")
    if data["fonts"]:
        lines += ["## 字体", "", "| 文件 | 字体族 | 许可 | 来源 |", "|---|---|---|---|"]
        for font in data["fonts"]:
            lines.append(f"| {font.get('file')} | {font.get('family', '')} | {font.get('license', '')} | "
                         f"{font.get('source', '')} |")
        lines.append("")
    (root / "CREDITS.md").write_text("\n".join(lines), "utf-8")


# ------------------------------------------------------------------------ main
def process_target(pack: str, root: Path, target: dict, dry_run: bool) -> bool:
    destination = root / target["target"]
    if destination.exists() and not destination.name.endswith("-placeholder.svg"):
        print(f"[skip] {pack}: {target['target']} 已存在")
        return True
    if dry_run:
        channels = " → ".join(channel["type"] + ":" + channel["query"] for channel in target["channels"])
        print(f"[dry-run] {pack}: {target['target']}  role={target['role']}  channels={channels}")
        return True
    for channel in target["channels"]:
        try:
            rows = candidates({**channel, "pack": pack}, pack)
        except Exception as exc:
            print(f"[warn] {pack}/{target['target']} 渠道 {channel['type']} 不可用：{exc}")
            continue
        for row in rows:
            try:
                img = download(row, int(target.get("min_long_edge", 900)))
                save_png(img, destination, int(target.get("max_bytes", 2 * 1024 * 1024)))
                upsert_item(root, {
                    "file": str(destination.relative_to(root)).replace("\\", "/"),
                    "role": target["role"],
                    "source": row.source,
                    "author": getattr(row, "author", "") or "社区作者",
                    "license": target.get("license", "社区二创作品，版权归原作者"),
                })
                print(f"[ok] {pack}: {target['target']} <- {row.source}")
                return True
            except Exception as exc:
                print(f"[warn] {pack}/{target['target']} 候选不可用（{row.title[:30]}）：{exc}")
    stem = destination.with_suffix("")
    placeholder = stem.with_name(stem.name + "-placeholder.svg")
    placeholder.parent.mkdir(parents=True, exist_ok=True)
    placeholder.write_text(placeholder_for(target["target"]), "utf-8")
    upsert_item(root, {
        "file": str(placeholder.relative_to(root)).replace("\\", "/"),
        "role": target["role"],
        "source": "自制占位",
        "author": "自制占位",
        "license": "项目自制，可自由替换",
    })
    print(f"[placeholder] {pack}: {target['target']} 未取得社区素材，已生成 {placeholder.name}")
    return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pack", help="only this pack key")
    parser.add_argument("--only", help="only this target path")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ok = True
    for spec in load_targets():
        if args.pack and spec["pack"] != args.pack:
            continue
        root = ROOT / spec["root"]
        root.mkdir(parents=True, exist_ok=True)
        if spec.get("fonts") and not args.dry_run:
            upsert_fonts(root, spec["fonts"])
        for target in spec["targets"]:
            if args.only and target["target"] != args.only:
                continue
            ok = process_target(spec["pack"], root, target, args.dry_run) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())