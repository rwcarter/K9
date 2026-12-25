"""Settings, read from config.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any


@dataclass
class Robot:
    name: str = "K9"
    owner: str = "boss"
    name_aliases: list[str] = field(default_factory=lambda: ["K-9", "K 9", "K nine", "K-nine", "canine"])


@dataclass
class Models:
    chat: str = "claude-haiku-5-5"
    deep: str = "claude-opus-5-6"
    project: str = "claude-opus-5-6"


@dataclass
class Projects:
    root: str = "~/robot-projects"
    max_budget_usd: float = 3.0
    max_turns: int = 80
    max_running: int = 2

    @property
    def path(self) -> Path:
        return Path(self.root).expanduser().resolve()


@dataclass
class BodySettings:
    rooms: list[str] = field(
        default_factory=lambda: ["study", "kitchen", "hall", "living room"]
    )
    start_room: str = "study"
    seconds_per_room: float = 4.0


@dataclass
class Messages:
    service: str = "dry-run"
    confirm_seconds: float = 60.0


@dataclass
class Voice:
    speech_model: str = "base.en"
    voice: str = "en_GB-alan-medium"
    robot_effect: float = 0.35
    follow_up_seconds: float = 8.0
    headphones: bool = False
    input_device: int | str | None = None
    output_device: int | str | None = None


@dataclass
class Config:
    robot: Robot = field(default_factory=Robot)
    models: Models = field(default_factory=Models)
    projects: Projects = field(default_factory=Projects)
    body: BodySettings = field(default_factory=BodySettings)
    messages: Messages = field(default_factory=Messages)
    voice: Voice = field(default_factory=Voice)
    contacts: dict[str, str] = field(default_factory=dict)
    data_dir: Path = Path("data")


SECTIONS = {
    "robot": Robot,
    "models": Models,
    "projects": Projects,
    "body": BodySettings,
    "messages": Messages,
    "voice": Voice,
}


def load(path: Path) -> Config:
    """Read a config file. Unknown keys are errors, so typos do not pass silently."""
    raw: dict[str, Any] = tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    config = Config(data_dir=path.resolve().parent / "data")
    for section, values in raw.items():
        if section == "contacts":
            config.contacts = {str(k): str(v) for k, v in values.items()}
            continue
        if section not in SECTIONS:
            raise ValueError(f"{path.name}: unknown section [{section}]")
        cls = SECTIONS[section]
        unknown = set(values) - {f.name for f in fields(cls)}
        if unknown:
            raise ValueError(f"{path.name}: unknown setting in [{section}]: {', '.join(sorted(unknown))}")
        setattr(config, section, cls(**values))
    if config.body.start_room not in config.body.rooms:
        raise ValueError(f"{path.name}: start_room must be one of rooms")
    return config
