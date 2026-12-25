"""The only way out of the house.

A tool can propose something that sends information outside: an email, a question to Claude, or a project. The proposal
waits here. The program reads out exactly what would be sent, and it goes only after the owner's clear yes. The local
model can fill this slot but has no way to approve it.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Proposal:
    summary: str
    """Short, for notes and errors, such as "the email to Sam"."""
    question: str
    """Read aloud. Must contain everything that would leave the house."""
    act: Callable[[], Awaitable[str]]
    """Does it, and returns what to say afterwards."""
    before: str = ""
    """Said after the yes, if acting takes a while."""


class Gate:
    def __init__(self, confirm_seconds: float) -> None:
        self.confirm_seconds = confirm_seconds
        self._proposal: Proposal | None = None
        self._expires = 0.0

    def propose(self, proposal: Proposal) -> str:
        if self.pending is not None:
            raise ValueError("Something is already waiting for a yes. Only one thing can wait at a time.")
        self._proposal = proposal
        self.restart_clock()
        return (
            "Prepared. NOTHING has been sent or started. The program will now read it aloud and ask your owner for a "
            "yes. Say nothing more about it."
        )

    @property
    def pending(self) -> Proposal | None:
        if self._proposal and time.monotonic() > self._expires:
            self._proposal = None
        return self._proposal

    def restart_clock(self) -> None:
        """Count the time to answer from the end of the question."""
        self._expires = time.monotonic() + self.confirm_seconds

    def discard(self) -> None:
        self._proposal = None

    async def approve(self, proposal: Proposal) -> str:
        """Carry out this exact proposal. It is cleared first, so one yes can never act twice."""
        if self.pending is not proposal:
            raise ValueError("That is no longer waiting for an answer.")
        self._proposal = None
        return await proposal.act()
