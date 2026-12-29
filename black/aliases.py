"""Common Chinese names. First choice for display, remaining names for search.
Checked against the nickname sections at https://wiki.biligame.com/ys/ .
Use a familiar role or short name when the alternatives are obscure jokes.
"""

from . import styles

ALIASES = styles.base["dialogues"]["aliases"]


def nickname(name, fallback=""):
    return ALIASES.get(name, (fallback,))[0]
