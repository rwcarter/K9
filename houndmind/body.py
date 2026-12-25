"""The body. The mind only ever sees this interface, so a real chassis can replace the simulation."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Protocol

from .config import BodySettings

Notify = Callable[[str, bool], None]
"""Called with (what happened, whether he should mention it aloud)."""


class Body(Protocol):
    @property
    def moving(self) -> bool: ...
    def state(self) -> str: ...
    def go_to(self, room: str) -> str: ...
    def follow(self, person: str) -> str: ...
    def gesture(self, name: str) -> str: ...
    def look(self) -> str: ...
    def stop(self) -> None: ...


GESTURES = ("wag_tail", "ears_up", "nod", "head_tilt")


class SimulatedBody:
    """Moves between rooms along a line, uses battery, and never touches hardware."""

    def __init__(self, settings: BodySettings, notify: Notify) -> None:
        self.rooms = settings.rooms
        self.room = settings.start_room
        self.seconds_per_room = settings.seconds_per_room
        self.battery = 100.0
        self.activity = "standing still"
        self._notify = notify
        self._motion: asyncio.Task[None] | None = None
        self._warned = False

    @property
    def moving(self) -> bool:
        return self._motion is not None and not self._motion.done()

    def state(self) -> str:
        return f"in the {self.room}, {self.activity}, battery {self.battery:.0f} percent"

    def go_to(self, room: str) -> str:
        match = next((r for r in self.rooms if r.casefold() == room.strip().casefold()), None)
        if match is None:
            raise ValueError(f"No room called {room!r}. Known rooms: {', '.join(self.rooms)}")
        self.stop()
        if match == self.room:
            return f"Already in the {match}."
        self.activity = f"moving to the {match}"
        self._motion = asyncio.create_task(self._walk(match))
        return f"Started moving to the {match}. Not there yet."

    async def _walk(self, target: str) -> None:
        step = 1 if self.rooms.index(target) > self.rooms.index(self.room) else -1
        while self.room != target:
            await asyncio.sleep(self.seconds_per_room)
            self.room = self.rooms[self.rooms.index(self.room) + step]
            self._drain(2)
        self.activity = "standing still"
        self._notify(f"Arrived in the {target}.", False)

    def follow(self, person: str) -> str:
        self.stop()
        self.activity = f"following {person}"
        return f"Now following {person}."

    def gesture(self, name: str) -> str:
        if name not in GESTURES:
            raise ValueError(f"Unknown gesture. Known: {', '.join(GESTURES)}")
        self._drain(0.2)
        return f"Did {name}."

    def look(self) -> str:
        return (
            f"Simulated camera: the {self.room}. There is no real camera yet, so no objects or people can be seen."
        )

    def stop(self) -> None:
        """Halt at once. Never waits on the network or on Claude."""
        if self._motion and not self._motion.done():
            self._motion.cancel()
        self._motion = None
        self.activity = "standing still"

    def _drain(self, amount: float) -> None:
        self.battery = max(0.0, self.battery - amount)
        if self.battery <= 20 and not self._warned:
            self._warned = True
            self._notify(f"Battery is low, at {self.battery:.0f} percent.", True)
