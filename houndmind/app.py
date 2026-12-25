"""Puts the parts together and decides who gets each thing that is heard."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import sys
import threading
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Protocol

import anthropic

from .body import SimulatedBody
from .config import Config, load
from .memory import Memory
from .messaging import Messenger, Outbox, make_messenger
from .mind import Mind, MindError, deep_answer
from .phrases import answer, is_stop
from .projects import ProjectManager
from .tools import Toolbox


class Interface(Protocol):
    def start(self, heard: Callable[[str], None]) -> None:
        """Begin listening. Call heard() on the event loop with each thing that is said."""

    async def say(self, text: str) -> None: ...
    def hush(self) -> None:
        """Stop speaking immediately."""

    def show(self, text: str) -> None:
        """Print a line that is not spoken."""

    def close(self) -> None: ...


class Robot:
    def __init__(
        self,
        config: Config,
        interface: Interface,
        client: anthropic.AsyncAnthropic,
        messenger: Messenger | None = None,
    ) -> None:
        self.config = config
        self.interface = interface
        self.names = [config.robot.name, *config.robot.name_aliases]
        self.body = SimulatedBody(config.body, self.event)
        self.outbox = Outbox(config, messenger or make_messenger(config))
        self.projects = ProjectManager(config.projects, config.models.project, config.data_dir, self.event)
        toolbox = Toolbox(
            self.body,
            Memory(config.data_dir / "memory.json"),
            self.outbox,
            self.projects,
            lambda question: deep_answer(client, config.models.deep, question),
        )
        self.mind = Mind(config, toolbox, client, lambda name, result: interface.show(f"[{name}] {result}"))
        self._heard: asyncio.Queue[tuple[float, str]] = asyncio.Queue()
        self._asked_at = 0.0
        self._events: asyncio.Queue[str] = asyncio.Queue()
        self._wake = asyncio.Event()
        self._turn: asyncio.Task[None] | None = None

    # Things that arrive

    def hear(self, words: str) -> None:
        """Everything said to him comes here first. Stop is handled on the spot, without Claude."""
        if not words.strip():
            return
        if is_stop(words, self.names):
            self.stop()
            return
        self._heard.put_nowait((time.monotonic(), words))
        self._wake.set()

    def event(self, text: str, aloud: bool) -> None:
        self.interface.show(f"[event] {text}")
        if aloud:
            self._events.put_nowait(text)
            self._wake.set()
        else:
            self.mind.note(text)

    def stop(self) -> None:
        self.body.stop()
        self.interface.hush()
        self.outbox.discard()
        while not self._heard.empty():
            self._heard.get_nowait()
        if self._turn and not self._turn.done():
            self._turn.cancel()
        self.interface.show("[stopped]")
        self.mind.note("Your owner said stop. You stopped moving and talking, and any unsent message was thrown away.")

    # What he does about them

    async def run(self) -> None:
        self.interface.start(self.hear)
        try:
            while True:
                await self._wake.wait()
                self._wake.clear()
                while (job := self._next()) is not None:
                    self._turn = asyncio.create_task(job)
                    try:
                        await self._turn
                    except asyncio.CancelledError:
                        if asyncio.current_task().cancelling():  # The whole program is closing.
                            raise
                    except Exception as error:  # One bad turn must not end the program.
                        self.interface.show(f"[fault] {type(error).__name__}: {error}")
                        await self.interface.say("I had an internal fault. Please say that again.")
        finally:
            self.body.stop()
            await self.projects.close()
            self.interface.close()

    def _next(self):  # type: ignore[no-untyped-def]
        if not self._heard.empty():
            return self._respond(*self._heard.get_nowait())
        # News waits while a message is waiting for a yes, so that a yes can only mean one thing.
        if self.outbox.pending is None and not self._events.empty():
            return self._speak(self.mind.notice(self._events.get_nowait()))
        return None

    async def _respond(self, heard_at: float, words: str) -> None:
        draft = self.outbox.pending
        if draft is not None:
            verdict = answer(words, self.names)
            if verdict is True and heard_at < self._asked_at:
                await self._read_back()  # That yes came before the question ended, so ask again.
                return
            if verdict is True:
                await self._send(draft.person, draft.text)
                return
            self.outbox.discard()
            if verdict is False:
                self.mind.note(f"Your owner said no, so the message to {draft.person} was not sent.")
                await self.interface.say("Not sent.")
                self._wake.set()
                return
            self.mind.note(
                f"The draft to {draft.person}, {draft.text!r}, was not sent, because your owner said this instead of "
                "yes or no. If they are changing the message, draft it again with the change."
            )
        await self._speak(self.mind.hear(words))
        await self._read_back()

    async def _speak(self, sentences: AsyncIterator[str]) -> None:
        try:
            async with contextlib.aclosing(sentences):  # type: ignore[type-var]
                async for sentence in sentences:
                    await self.interface.say(sentence)
        except MindError as error:
            await self.interface.say(str(error))

    async def _read_back(self) -> None:
        draft = self.outbox.pending
        if draft is None:
            return
        await self.interface.say(draft.read_back())
        self.outbox.restart_clock()
        self._asked_at = time.monotonic()
        asyncio.get_running_loop().call_later(self.outbox.confirm_seconds + 0.1, self._wake.set)

    async def _send(self, person: str, text: str) -> None:
        try:
            outcome = await self.outbox.confirm()
        except Exception as error:  # Any failure must be reported as not sent.
            self.interface.show(f"[message failed] {error}")
            self.mind.note(f"Sending the message to {person} failed: {error}")
            await self.interface.say(f"The message to {person} may not have gone. Sending failed.")
        else:
            self.mind.note(f"Your owner said yes. Message to {person}, {text!r}: {outcome}.")
            await self.interface.say(f"Message to {person}: {outcome}.")
        self._wake.set()


class TextInterface:
    """Typing instead of talking."""

    def __init__(self, name: str) -> None:
        self.name = name

    def start(self, heard: Callable[[str], None]) -> None:
        loop = asyncio.get_running_loop()
        main = asyncio.current_task()

        def read() -> None:
            for line in sys.stdin:
                if line.strip().casefold() in ("quit", "exit"):
                    break
                loop.call_soon_threadsafe(heard, line.strip())
            with contextlib.suppress(RuntimeError):  # The loop may already be closed.
                loop.call_soon_threadsafe(main.cancel)

        threading.Thread(target=read, daemon=True).start()

    async def say(self, text: str) -> None:
        print(f"{self.name}: {text}", flush=True)

    def hush(self) -> None:
        pass

    def show(self, text: str) -> None:
        print(f"   {text}", flush=True)

    def close(self) -> None:
        pass


async def check_sign_in(client: anthropic.AsyncAnthropic, model: str) -> None:
    """Find a missing or wrong key now, not in the first conversation. This request is free."""
    try:
        await client.models.retrieve(model)
    except (TypeError, anthropic.AuthenticationError):  # TypeError is what the library raises for no key at all.
        sys.exit("No working Claude API key. Set ANTHROPIC_API_KEY (see README.md) and start again.")
    except anthropic.APIConnectionError:
        print("Warning: Claude cannot be reached right now. Check the network.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="houndmind", description="Talk to the robot dog.")
    parser.add_argument("--voice", action="store_true", help="use the microphone and speakers instead of typing")
    parser.add_argument("--config", type=Path, default=Path("config.toml"))
    options = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        config = load(options.config)
    except (ValueError, TypeError) as error:
        sys.exit(f"Problem in the settings: {error}")

    interface: Interface
    if options.voice:
        try:
            from .voice import VoiceInterface
        except ImportError as error:
            sys.exit(f"Voice parts are missing ({error}). Run: pip install -e .[voice]")
        except OSError as error:
            sys.exit(f"The sound library could not start: {error}. On Linux: sudo apt install libportaudio2")
        interface = VoiceInterface(config)
        print(f"Listening. Say '{config.robot.name}' first. Press Ctrl+C to close.")
    else:
        interface = TextInterface(config.robot.name)
        print("Type to talk. 'stop' halts him at once. 'quit' closes.")

    async def go() -> None:
        async with anthropic.AsyncAnthropic(timeout=60.0) as client:
            await check_sign_in(client, config.models.chat)
            await Robot(config, interface, client).run()

    try:
        asyncio.run(go())
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("Goodbye.")


if __name__ == "__main__":
    main()
