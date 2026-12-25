"""The complete list of things the mind can do. Anything not here, he cannot do."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .body import Body
from .memory import Memory
from .messaging import Outbox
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


class DraftMessage(Input):
    person: str = Field(description="The contact's name, exactly as listed.")
    text: str = Field(description="The finished wording. It is read aloud and sent exactly as written.")


class StartProject(Input):
    title: str = Field(description="Two to five words.", max_length=80)
    brief: str = Field(description="Complete instructions, including every detail the owner gave.")


class ContinueProject(Input):
    id: str
    instruction: str


class CancelProject(Input):
    id: str


class Remember(Input):
    subject: str = Field(description="A short label, such as 'Sam' or 'coffee'. Replaces what was stored under it.")
    fact: str


class Forget(Input):
    subject: str


class ThinkHard(Input):
    question: str = Field(description="A self-contained question, with any context needed to answer it.")


@dataclass
class Tool:
    name: str
    description: str
    schema: type[Input]
    run: Callable[[Any], Any | Awaitable[Any]]
    needs_owner: bool = False
    """Refused when he is reacting to an event, so text in a report can never set off a new action."""


@dataclass
class Toolbox:
    body: Body
    memory: Memory
    outbox: Outbox
    projects: ProjectManager
    think_hard: Callable[[str], Awaitable[str]]
    tools: dict[str, Tool] = field(init=False)

    def __post_init__(self) -> None:
        body, memory, projects = self.body, self.memory, self.projects
        listed = [
            Tool("go_to", "Start moving to a room. Returns at once, before arriving.", GoTo,
                 lambda i: body.go_to(i.room), True),
            Tool("follow", "Start following a person.", Follow, lambda i: body.follow(i.person), True),
            Tool("stop_moving", "Stop moving or following.", NoInput, lambda i: self._stop()),
            Tool("gesture", "Make a small expressive movement.", Gesture, lambda i: body.gesture(i.name)),
            Tool("look", "Look through the camera at what is in front of you.", NoInput, lambda i: body.look()),
            Tool("draft_message",
                 "Prepare a message to a contact. The program reads it aloud and asks the owner for a yes; "
                 "it is not sent before that. Drafting again replaces the earlier draft.",
                 DraftMessage, self._draft, True),
            Tool("start_project",
                 "Start a background job done by a Claude agent with its own folder on this computer. Use it to build, "
                 "write or research something. It spends money, so use it only when the owner asks for a piece of work.",
                 StartProject, lambda i: self._started(projects.start(i.title, i.brief)), True),
            Tool("project_status", "List recent projects, how they are going and what they reported.", NoInput,
                 lambda i: projects.status()),
            Tool("continue_project", "Give a finished, failed or interrupted project more instructions.",
                 ContinueProject, lambda i: self._started(projects.continue_(i.id, i.instruction)), True),
            Tool("cancel_project", "Stop a running project. Its files are kept.", CancelProject,
                 lambda i: f"Cancelled {projects.cancel(i.id).title}. Its files are kept.", True),
            Tool("remember", "Store a lasting fact.", Remember, lambda i: memory.remember(i.subject, i.fact), True),
            Tool("forget", "Delete a stored fact.", Forget, lambda i: memory.forget(i.subject), True),
            Tool("think_hard",
                 "Ask a slower, more capable Claude that can also search the web. It takes several seconds.",
                 ThinkHard, lambda i: self.think_hard(i.question)),
        ]
        self.tools = {tool.name: tool for tool in listed}

    def definitions(self) -> list[dict[str, Any]]:
        return [
            {"name": t.name, "description": t.description, "input_schema": t.schema.model_json_schema()}
            for t in self.tools.values()
        ]

    async def run(self, name: str, raw: Any, from_owner: bool) -> tuple[str, bool]:
        """Run one tool. Returns (result text, whether it was an error)."""
        tool = self.tools.get(name)
        if tool is None:
            return f"There is no tool called {name}.", True
        if tool.needs_owner and not from_owner:
            return "Not allowed now: this needs a request from your owner, and nobody has just spoken.", True
        try:
            result = tool.run(tool.schema.model_validate(raw))
            if isinstance(result, Awaitable):
                result = await result
            return str(result), False
        except ValidationError as error:
            return f"Bad input: {error.errors(include_url=False, include_context=False)}", True
        except (ValueError, OSError) as error:
            return str(error), True

    def _stop(self) -> str:
        self.body.stop()
        return "Stopped."

    def _draft(self, i: DraftMessage) -> str:
        self.outbox.draft(i.person, i.text)
        return "Drafted. NOT sent. The program will now read it aloud and ask for a yes. Say nothing more about it."

    @staticmethod
    def _started(project: Any) -> str:
        return f"Started {project.title!r} with id {project.id}. It is running in the background and has not finished."
