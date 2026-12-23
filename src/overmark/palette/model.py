"""What the action palette lists and how typing narrows it. Pure Python, no Qt."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from overmark.settings.keymap import combo_label

NOT_BOUND = "not bound"


@dataclass(frozen=True)
class Entry:
    """One action: its hotkey id, name, saved combo and why it cannot run now (empty if it
    can). ``registered`` is false for a saved combo that Windows or the keyboard refused."""

    hotkey_id: int
    name: str
    combo: str = ""
    registered: bool = False
    unavailable: str = ""

    @property
    def key_text(self) -> str:
        if self.unavailable:
            return "unavailable"
        if not self.combo:
            return NOT_BOUND
        label = combo_label(self.combo)
        return label if self.registered else f"{label} (not registered)"


def build_entries(
    names: Mapping[int, str],
    wanted: Mapping[int, str],
    registered: Mapping[int, str],
    unavailable: Mapping[int, str],
) -> list[Entry]:
    """One entry per id in ``names``, in that order: ``wanted`` is the combo the settings give
    each id, ``registered`` the combo Windows holds for it, ``unavailable`` the reasons."""
    return [
        Entry(
            hotkey_id,
            name,
            wanted.get(hotkey_id, ""),
            hotkey_id in registered and registered[hotkey_id] == wanted.get(hotkey_id),
            unavailable.get(hotkey_id, ""),
        )
        for hotkey_id, name in names.items()
    ]


def score(query: str, name: str) -> int | None:
    """How well the typed letters fit ``name`` (higher is better), or None when they do not:
    every letter must appear in order; a run of letters and a letter starting a word count
    for more, so "sl" finds "Snap left" before a name that merely holds both letters."""
    letters = "".join(query.casefold().split())
    text = name.casefold()
    if not letters:
        return 0

    def starts_word(at: int) -> bool:
        return at == 0 or not text[at - 1].isalnum()

    found = text.find(query.casefold().strip())
    if found >= 0:  # typed as it reads: ahead of any scattered match
        return 1000 + (100 if starts_word(found) else 0) - found
    total, previous = 0, -1
    for letter in letters:
        at = text.find(letter, previous + 1)
        if at < 0:
            return None
        if at != previous + 1 and not starts_word(at):
            # A later word starting with this letter reads better than the middle of this one.
            later = next(
                (i for i in range(at + 1, len(text)) if text[i] == letter and starts_word(i)),
                None,
            )
            at = at if later is None else later
        total += 10 if starts_word(at) else 5 if at == previous + 1 else 1
        previous = at
    return total


def search(entries: list[Entry], query: str) -> list[Entry]:
    """The entries ``query`` fits, best first; equal fits keep their listed order."""
    scored = [(score(query, entry.name), entry) for entry in entries]
    fits = [(value, entry) for value, entry in scored if value is not None]
    return [entry for _value, entry in sorted(fits, key=lambda pair: -pair[0])]
