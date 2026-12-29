"""Birthday and element from https://gi.yatta.moe/api/v2/chs/avatar.
The dialogue directions are authored here, separate from in-game quotations.
"""
from . import styles
from typing import NamedTuple


class Profile(NamedTuple):
    birthday: str
    element: str
    identity: str
    voice: str


PROFILES: dict[str, Profile] = {}

def refresh_profiles():
    PROFILES.clear()
    for name, entry in styles.current["dialogues"]["profiles"].items():
        PROFILES[name] = Profile(entry.get("birthday", ""), entry.get("element", ""),
                                 entry["identity"], entry["voice"])


refresh_profiles()
