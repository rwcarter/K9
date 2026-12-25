"""Words that are understood on this machine, without asking Claude."""

from __future__ import annotations

import re

STOP = {"stop", "halt", "freeze", "stop now", "stop moving", "stop there", "emergency stop", "stop it", "please stop"}
YES = {
    "yes", "yes please", "yeah", "yep", "yup", "send it", "yes send it", "yes send", "please send it", "send",
    "confirm", "confirmed", "affirmative", "go ahead", "yes go ahead", "do it", "yes do it", "correct send it",
}
NO = {
    "no", "nope", "no thanks", "no thank you", "cancel", "cancel it", "cancel that", "dont send it", "dont send",
    "no dont", "dont", "no dont send it", "do not send it", "forget it", "never mind", "nevermind", "negative",
    "scrap that", "delete it",
}


def normalise(text: str) -> str:
    text = text.casefold().replace("'", "").replace("\u2019", "")
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def strip_name(text: str, names: list[str]) -> tuple[bool, str]:
    """Return (was he called by name at the start, the rest of the sentence)."""
    for name in names:
        match = re.match(rf"\s*(?:(?:hey|ok|okay|hi|hello)\b[\s,]*)?{re.escape(name)}\b[\s,.!?:;-]*", text, re.IGNORECASE)
        if match:
            return True, text[match.end():].strip()
    return False, text.strip()


def is_stop(text: str, names: list[str]) -> bool:
    words = normalise(strip_name(text, names)[1])
    for name in names:
        words = words.removesuffix(" " + normalise(name))
    return words in STOP or set(words.split()) == {"stop"}


def answer(text: str, names: list[str]) -> bool | None:
    """True for a clear yes, False for a clear no, None for anything else."""
    words = normalise(strip_name(text, names)[1])
    for name in names:
        words = words.removesuffix(" " + normalise(name))
    if words in YES or set(words.split()) == {"yes"}:
        return True
    if words in NO or set(words.split()) == {"no"}:
        return False
    return None
