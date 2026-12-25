"""Background projects, each run by a Claude agent working inside its own folder."""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKError,
    HookMatcher,
    ResultError,
    ResultMessage,
    SystemMessage,
    query,
)

from .config import Projects
from .memory import write_json

Notify = Callable[[str, bool], None]

FILE_TOOLS = ["Read", "Write", "Edit", "Glob", "Grep", "WebSearch", "WebFetch"]
PATH_FIELDS = ("file_path", "path", "notebook_path")

BRIEFING = """\
You are the workshop of a home robot. Its owner asked for this project by voice and is not watching, so nobody can \
answer questions while you work. Where something is unclear, take the most sensible reading and say so at the end.
Work only inside the current folder. Finish the whole job, and check your work as far as your tools allow.
{shell}
Your final message is read aloud by the robot. Make it at most three short plain sentences with no formatting: what \
you made, the main file to open, and anything you could not do or check.
"""


def shell_allowed() -> bool:
    """Commands run only where the operating system can sandbox them. Native Windows cannot."""
    return sys.platform in ("linux", "darwin")


def outside(folder: Path, tool: str, tool_input: dict[str, Any]) -> str | None:
    """Return the first path in a tool call that leaves the project folder, or None."""
    root = folder.resolve()
    for name in PATH_FIELDS:
        value = tool_input.get(name)
        if value and not (root / os.path.expanduser(str(value))).resolve().is_relative_to(root):
            return str(value)
    if tool == "Glob":
        pattern = str(tool_input.get("pattern", ""))
        windows, posix = PureWindowsPath(pattern), PurePosixPath(pattern)
        if windows.drive or windows.root or posix.is_absolute() or ".." in windows.parts or pattern.startswith("~"):
            return pattern
    return None


def folder_guard(folder: Path) -> HookMatcher:
    async def check(event: Any, tool_use_id: str | None, context: Any) -> dict[str, Any]:
        bad = outside(folder, event["tool_name"], event["tool_input"])
        if bad is None:
            return {}
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": f"{bad} is outside the project folder. Work only inside it.",
            }
        }

    return HookMatcher(hooks=[check], on_failure="block")


def agent_options(settings: Projects, model: str, folder: Path, resume: str | None) -> ClaudeAgentOptions:
    shell = shell_allowed()
    tools = FILE_TOOLS + (["Bash"] if shell else [])
    note = (
        "You can run shell commands; they are sandboxed."
        if shell
        else "You cannot run commands on this machine, so say plainly that code has not been run."
    )
    return ClaudeAgentOptions(
        model=model,
        cwd=folder,
        system_prompt={"type": "preset", "preset": "claude_code", "append": BRIEFING.format(shell=note)},
        tools=tools,
        allowed_tools=tools,
        permission_mode="dontAsk",
        setting_sources=[],
        hooks={"PreToolUse": [folder_guard(folder)]},
        sandbox={
            "enabled": True,
            "failIfUnavailable": True,
            "autoAllowBashIfSandboxed": True,
            "allowUnsandboxedCommands": False,
        }
        if shell
        else None,
        # Only the work itself goes to Claude: no usage statistics, error reports or update checks.
        env={"CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"},
        max_turns=settings.max_turns,
        max_budget_usd=settings.max_budget_usd,
        resume=resume,
    )


@dataclass
class Project:
    id: str
    title: str
    folder: str
    status: str = "running"  # running, finished, failed, cancelled, interrupted
    report: str = ""
    session: str | None = None
    cost_usd: float = 0.0
    started: str = ""

    def describe(self) -> str:
        text = f"{self.title} (id {self.id}): {self.status}, about ${self.cost_usd:.2f} so far, folder {self.folder}"
        return text + (f". Report: {self.report}" if self.report else "")


class ProjectManager:
    def __init__(self, settings: Projects, model: str, data_dir: Path, notify: Notify) -> None:
        self.settings = settings
        self.model = model
        self.path = data_dir / "projects.json"
        self.notify = notify
        self.projects: dict[str, Project] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        if self.path.exists():
            for item in json.loads(self.path.read_text(encoding="utf-8")):
                project = Project(**item)
                if project.status == "running":  # The program closed while it was working.
                    project.status = "interrupted"
                self.projects[project.id] = project

    def _save(self) -> None:
        write_json(self.path, [asdict(p) for p in self.projects.values()])

    def _find(self, id: str) -> Project:
        if id not in self.projects:
            raise ValueError(f"No project with id {id!r}. Call project_status to see them.")
        return self.projects[id]

    def running(self) -> list[Project]:
        return [p for p in self.projects.values() if p.status == "running"]

    def check_room(self) -> None:
        if len(self.running()) >= self.settings.max_running:
            titles = ", ".join(p.title for p in self.running())
            raise ValueError(f"Already running the maximum of {self.settings.max_running} projects: {titles}.")

    def start(self, title: str, brief: str) -> Project:
        self.check_room()
        base = re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-")[:40] or "project"
        # The prefix also keeps clear of names Windows reserves, such as "con".
        base, number = f"p-{base}", 1
        id = base
        while id in self.projects or (self.settings.path / id).exists():
            number += 1
            id = f"{base}-{number}"
        folder = self.settings.path / id
        folder.mkdir(parents=True)
        project = Project(id, title, str(folder), started=time.strftime("%Y-%m-%d %H:%M"))
        self.projects[id] = project
        self._launch(project, brief)
        return project

    def ready_to_continue(self, id: str) -> Project:
        project = self._find(id)
        if project.status == "running":
            raise ValueError(f"{project.title} is still running. Wait for it to finish, or cancel it first.")
        self.check_room()
        return project

    def continue_(self, id: str, instruction: str) -> Project:
        project = self.ready_to_continue(id)
        project.status, project.report = "running", ""
        self._launch(project, instruction)
        return project

    def cancel(self, id: str) -> Project:
        project = self._find(id)
        task = self._tasks.get(id)
        if project.status != "running" or task is None:
            raise ValueError(f"{project.title} is not running.")
        project.status = "cancelled"
        self._save()
        task.cancel()
        return project

    def status(self) -> str:
        if not self.projects:
            return "There are no projects yet."
        recent = list(self.projects.values())[-10:]
        return "\n".join(p.describe() for p in recent)

    async def close(self) -> None:
        tasks = [t for t in self._tasks.values() if not t.done()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def _launch(self, project: Project, prompt: str) -> None:
        self._save()
        self._tasks[project.id] = asyncio.create_task(self._run(project, prompt))

    async def _run(self, project: Project, prompt: str) -> None:
        options = agent_options(self.settings, self.model, Path(project.folder), project.session)
        result: ResultMessage | None = None
        failure = ""
        try:
            async for message in query(prompt=prompt, options=options):
                if isinstance(message, SystemMessage) and message.subtype == "init":
                    project.session = message.data.get("session_id") or project.session
                    self._save()
                elif isinstance(message, ResultMessage):
                    result = message
        except asyncio.CancelledError:
            if project.status == "running":
                project.status = "interrupted"
            self._save()
            raise
        except ResultError as error:
            failure = {
                "error_max_budget_usd": "it reached its spending limit",
                "error_max_turns": "it reached its step limit",
            }.get(error.subtype or "", str(error))
        except (ClaudeSDKError, OSError) as error:
            failure = str(error)
        except Exception as error:  # A crash here must not vanish into a background task.
            failure = f"{type(error).__name__}: {error}"

        if result is not None:
            project.session = result.session_id or project.session
            project.cost_usd += result.total_cost_usd or 0.0
            if not failure and (result.is_error or result.subtype != "success"):
                failure = result.result or result.subtype
            if not failure and result.stop_reason == "refusal":
                failure = "Claude declined the request"
        elif not failure:
            failure = "the agent ended without a result"

        project.status = "failed" if failure else "finished"
        project.report = failure[:600] if failure else (result.result or "")[:2000] if result else ""
        self._save()
        self.notify(f"Project {project.title} has {project.status}. {project.report}", True)
