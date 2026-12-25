"""Lasting facts, in a JSON file you can read and edit."""

from __future__ import annotations

import json
import os
from pathlib import Path


def write_json(path: Path, value: object) -> None:
    """Write through a temporary file, so a crash cannot leave half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


class Memory:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.facts: dict[str, str] = {}
        if path.exists():
            self.facts = json.loads(path.read_text(encoding="utf-8"))

    def remember(self, subject: str, fact: str) -> str:
        self.facts[subject.strip().casefold()] = fact.strip()
        write_json(self.path, self.facts)
        return f"Remembered about {subject}: {fact}"

    def forget(self, subject: str) -> str:
        if self.facts.pop(subject.strip().casefold(), None) is None:
            raise ValueError(f"Nothing is remembered about {subject!r}.")
        write_json(self.path, self.facts)
        return f"Forgot {subject}."

    def summary(self) -> str:
        return "\n".join(f"- {subject}: {fact}" for subject, fact in sorted(self.facts.items())) or "- nothing yet"
