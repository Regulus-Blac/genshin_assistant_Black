"""Avatar choices for the customised desktop whisper.

The library is built from the local character portraits plus the two supplied
brand illustrations.  Each entry owns a speaker, so the words in the popup
change with the selected face instead of always being Paimon's.
"""
from __future__ import annotations

import random
from pathlib import Path

from . import content, styles
from .paths import AVATARS, avatar_path


def _build() -> list[dict]:
    quote_speakers = {str(q.get("speaker", "")) for q in content.QUOTES}
    out: list[dict] = []
    seen: set[str] = set()
    order = styles.current.get('order', [])
    for speaker in order + sorted(quote_speakers - set(order)):
        if speaker in seen or speaker not in quote_speakers:
            continue
        meta = content.SPEAKERS.get(speaker, {})
        filename = str(meta.get("avatar", "black.png"))
        # Avatars of a non-default pack and of collected characters are
        # absolute paths; the bundled ones are looked up in assets/avatars.
        path = Path(filename) if Path(filename).is_absolute() else avatar_path(filename)
        if not path.exists():
            continue
        role = str(meta.get("title", "同行伙伴"))
        out.append(
            {
                "speaker": speaker,
                "name": speaker,
                "role": role,
                "color": str(meta.get("color", "#d9bc7d")),
                "avatar": filename,
                "path": path,
            }
        )
        seen.add(speaker)
    return out


WHISPER_AVATARS: list[dict] = _build()
_BY_SPEAKER = {item["speaker"]: item for item in WHISPER_AVATARS}


def refresh_collection():
    content.load_collection()
    WHISPER_AVATARS[:] = _build()
    _BY_SPEAKER.clear()
    _BY_SPEAKER.update((item["speaker"], item) for item in WHISPER_AVATARS)


def get_whisper_avatar(speaker: str | None) -> dict:
    if speaker and speaker in _BY_SPEAKER:
        return _BY_SPEAKER[speaker]
    if WHISPER_AVATARS:
        return WHISPER_AVATARS[0]
    return {
        "speaker": "Black",
        "name": "Black",
        "role": "你的书桌猫",
        "color": "#d9bc7d",
        "avatar": "black.png",
        "path": AVATARS / "black.png",
    }


RANDOM_CHOICE = "随机"


def choose_whisper_avatar(speaker: str | None) -> dict:
    """Resolve the configured persona; "随机" picks a different face each call."""
    if speaker == RANDOM_CHOICE and WHISPER_AVATARS:
        return random.choice(WHISPER_AVATARS)
    return get_whisper_avatar(speaker)
