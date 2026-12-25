"""The complete list of things the mind can do. Anything not here, he cannot do.

Tools marked OUTSIDE only make a proposal. See gate.py for how it gets approved.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .body import Body
from .gate import Gate, Proposal
from .memory import Memory
from .messaging import Messenger
from .projects import ProjectManager


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoInput(Input):
    pass


class GoTo(Input):
    room: str


class Follow(Input):
    person: str


class Gesture(Input):
    name: Literal["wag_tail", "ears_up", "nod", "head_tilt"]


class SendMessage(Input):
    person: str = Field(description="The contact's name, exactly as listed.")
    text: str = Field(description="The finished wording, sent exactly as written.", min_length=1, max_length=1000)


class StartProject(Input):
    title: str = Field(description="Two to five words.", min_length=1, max_length=60)
    brief: str = Field(
        description="What to make, with every detail the owner gave and nothing else.", min_length=1, max_length=2000
    )


class ContinueProject(Input):
    id: str
    instruction: str = Field(min_length=1, max_length=2000)


class CancelProject(Input):
    id: str


class Remember(Input):
    subject: str = Field(description="A short label, such as 'Sam' or 'coffee'. Replaces what was stored under it.")
    fact: str


class Forget(Input):
    subject: str


class AskClaude(Input):
    question: str = Field(
        description="The question to send, with only the context it needs.", min_length=1, max_length=1000
    )


@dataclass
class Tool:
    name: str
    description: str
    schema: type[Input]
    run: Callable[[Any], str]
    asked_with: str = ""
    """If set, the owner's words must match this. Small models are otherwise too eager."""


@dataclass
class Toolbox:
    body: Body
    memory: Memory
    gate: Gate
    projects: ProjectManager
    messenger: Messenger
    contacts: dict[str, str]
    ask_claude: Callable[[str], Awaitable[str]]
    tools: dict[str, Tool] = field(init=False)

    def __post_init__(self) -> None:
        body, memory, projects = self.body, self.memory, self.projects
        listed = [
            Tool("go_to", "Start moving to a room. Returns at once, before arriving.", GoTo,
                 lambda i: body.go_to(i.room)),
            Tool("follow", "Start following a person.", Follow, lambda i: body.follow(i.person)),
            Tool("stop_moving", "Stop moving or following.", NoInput, lambda i: self._stop()),
            Tool("gesture", "Make a small expressive movement.", Gesture, lambda i: body.gesture(i.name)),
            Tool("look", "Look through the camera at what is in front of you.", NoInput, lambda i: body.look()),
            Tool("remember", "Store a lasting fact, only when your owner asks.", Remember, lambda i: memory.remember(i.subject, i.fact),
                 r"remember|forget|note|store|save|memor|keep in mind"),
            Tool("forget", "Delete a stored fact.", Forget, lambda i: memory.forget(i.subject)),
            Tool("project_status", "List recent projects, how they are going and what they reported.", NoInput,
                 lambda i: projects.status()),
            Tool("cancel_project", "Stop a running project. Its files are kept.", CancelProject,
                 lambda i: f"Cancelled {projects.cancel(i.id).title}. Its files are kept."),
            Tool("send_message", "OUTSIDE. Prepare a message to a contact.", SendMessage, self._message),
            Tool("ask_claude", "OUTSIDE. Prepare a question for Claude, who can search the web.", AskClaude, self._question),
            Tool("start_project", "OUTSIDE. Prepare a background project for a Claude agent, which makes files.", StartProject, self._project),
            Tool("continue_project", "OUTSIDE. Prepare more instructions for a project that has ended.",
                 ContinueProject, self._continue),
        ]
        self.tools = {tool.name: tool for tool in listed}

    def definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": _without_titles(t.schema.model_json_schema()),
                },
            }
            for t in self.tools.values()
        ]

    def run(self, name: str, raw: Any, words: str) -> str:
        """Run one tool and return its result, or a description of what went wrong."""
        tool = self.tools.get(name)
        if tool is None:
            return f"FAILED: there is no tool called {name}."
        if tool.asked_with and not re.search(tool.asked_with, words, re.IGNORECASE):
            return "Not done: your owner did not ask for that. Just answer them."
        try:
            return tool.run(tool.schema.model_validate(raw))
        except ValidationError as error:
            problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
            return f"FAILED: bad input. {problems}"
        except (ValueError, OSError) as error:
            return f"FAILED: {error}"

    def _stop(self) -> str:
        self.body.stop()
        return "Stopped."

    # Everything below ends at the gate.

    def _message(self, i: SendMessage) -> str:
        text = " ".join(i.text.split())
        name = next((n for n in self.contacts if n.casefold() == i.person.strip().casefold()), None)
        if name is None:
            known = ", ".join(sorted(self.contacts)) or "nobody yet"
            raise ValueError(f"no contact called {i.person!r}. Known contacts: {known}. People are added in config.toml.")

        async def act() -> str:
            return f"Message to {name}: {await self.messenger.send(self.contacts[name], text)}."

        return self.gate.propose(
            Proposal(f"the message to {name}", f"Message to {name}: {_end(text)} Shall I send it?", act)
        )

    def _question(self, i: AskClaude) -> str:
        question = " ".join(i.question.split())
        return self.gate.propose(
            Proposal(
                "the question to Claude",
                f"I would ask Claude: {_end(question)} Shall I?",
                lambda: self.ask_claude(question),
                before="Asking Claude.",
            )
        )

    def _project(self, i: StartProject) -> str:
        title, brief = " ".join(i.title.split()), " ".join(i.brief.split())
        self.projects.check_room()

        async def act() -> str:
            self.projects.start(title, brief)
            return "Project started. I will tell you when it is done."

        return self.gate.propose(
            Proposal(
                f"the project {title}",
                f"I would send Claude a project called {title}: {_end(brief)} Shall I start it?",
                act,
            )
        )

    def _continue(self, i: ContinueProject) -> str:
        project, instruction = self.projects.ready_to_continue(i.id), " ".join(i.instruction.split())

        async def act() -> str:
            self.projects.continue_(project.id, instruction)
            return f"{project.title} is running again."

        return self.gate.propose(
            Proposal(
                f"more work on {project.title}",
                f"I would send Claude this for the project {project.title}: {_end(instruction)} Shall I?",
                act,
            )
        )


def _without_titles(schema: Any) -> Any:
    """Drop the labels Pydantic adds, which only make the model read more. A property called "title" is kept."""
    if isinstance(schema, dict):
        return {k: _without_titles(v) for k, v in schema.items() if not (k == "title" and isinstance(v, str))}
    if isinstance(schema, list):
        return [_without_titles(v) for v in schema]
    return schema


def _end(text: str) -> str:
    return text if text.endswith((".", "!", "?")) else text + "."
