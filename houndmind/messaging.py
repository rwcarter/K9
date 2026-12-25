"""Messages to people. Nothing is sent until the owner has heard it and said yes."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .config import Config


class Messenger(Protocol):
    async def send(self, address: str, text: str) -> str:
        """Send, and return a short factual description of what happened. Raise if it failed."""
        ...


class DryRunMessenger:
    """Practice mode. Writes the message to a file instead of sending it."""

    def __init__(self, path: Path) -> None:
        self.path = path

    async def send(self, address: str, text: str) -> str:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        record = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "to": address, "text": text}
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
        return "practice mode, so it was saved to the outbox file and not really sent"


def make_messenger(config: Config) -> Messenger:
    if config.messages.service == "dry-run":
        return DryRunMessenger(config.data_dir / "outbox.jsonl")
    raise ValueError(f"Unknown message service {config.messages.service!r}. Available: dry-run")


@dataclass(frozen=True)
class Draft:
    person: str
    address: str
    text: str
    expires: float

    def read_back(self) -> str:
        return f"Message to {self.person}: {self.text.rstrip('.!?')}. Shall I send it?"


class Outbox:
    """Holds at most one draft. The model can fill it; only confirm() can send it."""

    def __init__(self, config: Config, messenger: Messenger) -> None:
        self.contacts = config.contacts
        self.confirm_seconds = config.messages.confirm_seconds
        self.messenger = messenger
        self._draft: Draft | None = None

    def draft(self, person: str, text: str) -> Draft:
        text = " ".join(text.split())
        if not text:
            raise ValueError("The message is empty.")
        matches = [name for name in self.contacts if name.casefold() == person.strip().casefold()]
        if not matches:
            known = ", ".join(sorted(self.contacts)) or "nobody yet"
            raise ValueError(f"No contact called {person!r}. Known contacts: {known}. Add people in config.toml.")
        name = matches[0]
        self._draft = Draft(name, self.contacts[name], text, time.monotonic() + self.confirm_seconds)
        return self._draft

    @property
    def pending(self) -> Draft | None:
        if self._draft and time.monotonic() > self._draft.expires:
            self._draft = None
        return self._draft

    def restart_clock(self) -> None:
        """Count the time to answer from the end of the read-back, not from the drafting."""
        if self._draft:
            d = self._draft
            self._draft = Draft(d.person, d.address, d.text, time.monotonic() + self.confirm_seconds)

    def discard(self) -> None:
        self._draft = None

    async def confirm(self) -> str:
        """Send the draft that was read out. It is cleared first, so one yes can never send twice."""
        draft = self.pending
        if draft is None:
            raise ValueError("There is no message waiting.")
        self._draft = None
        return await self.messenger.send(draft.address, draft.text)
