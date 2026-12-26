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
class Local:
    model: str = "qwen3.5:4b"
    url: str = "http://localhost:11434"
    context_tokens: int = 8192
    keep_loaded: str = "30m"
    timeout_seconds: float = 120.0


@dataclass
class Claude:
    question_model: str = "claude-opus-5-6"
    project_model: str = "claude-opus-5-6"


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
class Email:
    server: str = ""
    port: int = 587
    address: str = ""
    username: str = ""
    sender_name: str = ""
    subject: str = ""


@dataclass
class Voice:
    speech_model: str = "base.en"
    voice: str = "en_GB-northern_english_male-medium"
    robot_effect: float = 0.1
    pitch: float = 1.3
    speed: float = 1.0
    follow_up_seconds: float = 8.0
    headphones: bool = False
    input_device: int | str | None = None
    output_device: int | str | None = None


@dataclass
class Config:
    robot: Robot = field(default_factory=Robot)
    local: Local = field(default_factory=Local)
    claude: Claude = field(default_factory=Claude)
    projects: Projects = field(default_factory=Projects)
    body: BodySettings = field(default_factory=BodySettings)
    messages: Messages = field(default_factory=Messages)
    email: Email = field(default_factory=Email)
    voice: Voice = field(default_factory=Voice)
    contacts: dict[str, str] = field(default_factory=dict)
    data_dir: Path = Path("data")


SECTIONS = {
    "robot": Robot,
    "local": Local,
    "claude": Claude,
    "projects": Projects,
    "body": BodySettings,
    "messages": Messages,
    "email": Email,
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
        if section == "models":
            raise ValueError(f"{path.name}: [models] was replaced by [local] and [claude]. See config.example.toml")
        if section not in SECTIONS:
            raise ValueError(f"{path.name}: unknown section [{section}]")
        cls = SECTIONS[section]
        unknown = set(values) - {f.name for f in fields(cls)}
        if unknown:
            raise ValueError(f"{path.name}: unknown setting in [{section}]: {', '.join(sorted(unknown))}")
        setattr(config, section, cls(**values))
    if config.body.start_room not in config.body.rooms:
        raise ValueError(f"{path.name}: start_room must be one of rooms")
    if not (0.5 <= config.voice.pitch <= 2.0 and 0.5 <= config.voice.speed <= 2.0):
        raise ValueError(f"{path.name}: [voice] pitch and speed must be between 0.5 and 2.0")
    return config
