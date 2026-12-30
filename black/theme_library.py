"""Per-pack storage locations for collected material (art, lines, voices).

The default pack keeps the v1.9.6 locations (``data/collection``,
``data/voice``, ``data/art_extra``) so long-time users need no migration.
Every other pack lives under ``data/library/<pack>/`` which keeps material
from different themes apart and is ignored by git as a whole.
"""
from __future__ import annotations

import re

from .paths import DATA_DIR, LIBRARY_ROOT

DEFAULT = "default"
_KEY = re.compile(r"[a-z0-9_-]{1,48}")


def check_key(key: str) -> str:
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise ValueError(f"invalid pack key: {key!r}")
    return key


def library_root(key: str):
    """Folder holding every collected file of ``key`` (no side effects)."""
    check_key(key)
    return DATA_DIR if key == DEFAULT else LIBRARY_ROOT / key


def index_path(key: str):
    return library_root(key) / "collection" / "index.json"


def extra_dir(key: str):
    return library_root(key) / "art_extra"


def voice_dir(key: str):
    return library_root(key) / "voice"