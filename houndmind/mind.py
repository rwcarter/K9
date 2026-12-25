"""Everyday conversation, with the local model. Nothing in this file reaches the internet."""

from __future__ import annotations

import re
import time
from collections.abc import AsyncIterator, Callable
from typing import Any

from .config import Config
from .local import LocalModel, LocalModelError, Reply
from .persona import system_prompt
from .tools import Toolbox

MAX_STEPS = 6
FRESH_AFTER_SECONDS = 30 * 60
CHARACTERS_PER_TOKEN = 3  # A cautious guess: English is nearer four.
SENTENCE_END = re.compile(r"(?<=[.!?])[\"')\]]*\s+")


def sentences(text: str) -> list[str]:
    return [part.strip() for part in SENTENCE_END.split(text) if part.strip()]


class Mind:
    def __init__(
        self,
        config: Config,
        toolbox: Toolbox,
        model: LocalModel,
        on_tool: Callable[[str, str], None] = lambda name, result: None,
    ) -> None:
        self.config = config
        self.toolbox = toolbox
        self.model = model
        self.on_tool = on_tool
        self.system = {"role": "system", "content": system_prompt(config)}
        self.definitions = toolbox.definitions()
        self.messages: list[Any] = []
        self.notes: list[str] = []
        self._recap: list[str] = []
        self._last_used = time.monotonic()

    def note(self, text: str) -> None:
        """Something he should know next time he thinks, such as a message having been sent."""
        self.notes.append(text[:1500])

    def _with_state(self, words: str) -> str:
        lines = [f"[State note. {time.strftime('%A %d %B %Y, %H:%M')}. Body: {self.toolbox.body.state()}."]
        if not self.messages:
            lines.append("Facts you have stored:\n" + self.toolbox.memory.summary())
            if self._recap:
                lines.append("Earlier conversation:\n" + "\n".join(self._recap))
        running = self.toolbox.projects.running()
        if running:
            lines.append("Projects running: " + ", ".join(p.title for p in running) + ".")
        lines += self.notes
        return "\n".join(lines) + f"]\n\n{words}"

    def _maybe_start_fresh(self) -> None:
        """Ollama silently drops the oldest text when the context is full, so leave it before that happens."""
        used = (len(str(self.system)) + len(str(self.definitions)) + len(str(self.messages))) / CHARACTERS_PER_TOKEN
        idle = time.monotonic() - self._last_used
        if self.messages and (used > self.config.local.context_tokens * 0.65 or idle > FRESH_AFTER_SECONDS):
            self.messages = []

    async def hear(self, words: str) -> AsyncIterator[str]:
        """The owner said something. Yields sentences to speak."""
        self._maybe_start_fresh()
        start, used_notes = len(self.messages), len(self.notes)
        said: list[str] = []
        done: list[str] = []
        finished = False
        self.messages.append({"role": "user", "content": self._with_state(words)})
        try:
            for _ in range(MAX_STEPS):
                tail = ""
                reply = Reply()
                async for text in self.model.chat([self.system, *self.messages], self.definitions, reply):
                    *complete, tail = SENTENCE_END.split(tail + text)
                    for sentence in complete:
                        if sentence.strip():
                            said.append(sentence.strip())
                            yield sentence.strip()
                if tail.strip():
                    said.append(tail.strip())
                    yield tail.strip()
                message: dict[str, Any] = {"role": "assistant", "content": reply.text}
                if reply.raw_calls:
                    message["tool_calls"] = reply.raw_calls
                self.messages.append(message)
                if not reply.calls:
                    if not said:
                        raise LocalModelError("I have no answer to that. Please say it another way.")
                    finished = True
                    return
                for name, arguments in reply.calls:
                    result = self.toolbox.run(name, arguments, words)
                    done.append(f"{name}: {result}")
                    self.on_tool(name, result)
                    self.messages.append({"role": "tool", "tool_name": name, "content": result})
                if self.toolbox.gate.pending:  # The program asks the question now, so he need not say more.
                    self.messages.append({"role": "assistant", "content": "One moment."})
                    finished = True
                    return
            raise LocalModelError("That took too many steps, so I stopped.")
        finally:
            self._last_used = time.monotonic()
            if finished:
                del self.notes[:used_notes]
                self._recap = [*self._recap, f"Owner: {words[:300]}", f"You: {' '.join(said)[:300]}"][-8:]
            else:
                # Drop the half-finished exchange, but do not forget what was already done in it.
                del self.messages[start:]
                self.note(
                    f"Your last turn, answering {words!r}, was cut off. "
                    f"Tools already run in it: {'; '.join(done) or 'none'}."
                )
