"""Simple commands, understood at once without the model.

Only a sentence that matches from start to end counts. Anything longer or unusual goes to the model.
"""

from __future__ import annotations

import re

from .body import Body
from .phrases import normalise, strip_name

GO = re.compile(r"(?:(?:can|could) you )?(?:go|move|walk|drive|head|come) (?:over )?(?:to|into) (?:the |my )?(.+)")
FOLLOW = {"follow me", "come with me", "come on follow me"}
STATE = {"where are you", "status", "status report", "how is your battery", "hows your battery", "battery",
         "battery level", "what is your battery level", "whats your battery level", "how much battery do you have"}
GESTURES = {"wag your tail": "wag_tail", "nod": "nod", "nod your head": "nod", "tilt your head": "head_tilt",
            "ears up": "ears_up"}


def respond(words: str, names: list[str], owner: str, rooms: list[str], body: Body) -> str | None:
    """Do a simple command and return what to say, or None if this is not one."""
    text = normalise(strip_name(words, names)[1])
    for name in names:
        text = text.removesuffix(" " + normalise(name))
    text = text.removeprefix("please ").removesuffix(" please")
    if match := GO.fullmatch(text):
        room = next((r for r in rooms if normalise(r) == match[1]), None)
        if room is None:
            return None
        body.go_to(room)
        return f"Moving to the {room}." if body.moving else f"I am already in the {room}."
    if text in FOLLOW:
        body.follow(owner)
        return "Following you."
    if text in STATE:
        return f"I am {body.state()}."
    if text in GESTURES:
        body.gesture(GESTURES[text])
        return "Done."
    return None
