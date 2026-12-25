"""Runs the real Agent SDK and its bundled program against the fake API."""

from pathlib import Path

import pytest
from conftest import until
from fake_models import call, text

from houndmind import projects
from houndmind.projects import ProjectManager, outside


@pytest.fixture
def manager(config, claude, monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", claude.url)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "1")
    monkeypatch.setattr(projects, "shell_allowed", lambda: False)  # As on Windows.
    news = []
    manager = ProjectManager(config.projects, config.claude.project_model, config.data_dir, lambda t, a: news.append(t))
    manager.news = news
    return manager


async def test_writes_inside_its_folder_and_nowhere_else(manager, claude, tmp_path):
    secret, escape = tmp_path / "secret.txt", tmp_path / "escape.txt"
    secret.write_text("private words")
    inside = Path(manager.settings.path) / "p-bird-list" / "birds.txt"
    claude.script = [
        [call("Write", "toolu_1", file_path=str(escape), content="out")],
        [call("Read", "toolu_2", file_path=str(secret))],
        [call("Glob", "toolu_3", pattern="../*")],
        [call("Bash", "toolu_4", command=f"touch {escape}", description="x")],
        [call("Write", "toolu_5", file_path=str(inside), content="robin")],
        [text("I made a bird list. Open birds.txt.")],
    ]
    project = manager.start("Bird list", "List a bird.")
    await until(lambda: project.status != "running", 90)
    assert (project.status, project.report) == ("finished", "I made a bird list. Open birds.txt.")
    assert inside.read_text() == "robin"
    assert not escape.exists()
    assert "private words" not in str(claude.requests)
    assert "outside the project folder" in str(claude.requests)
    offered = {t["name"] for t in claude.requests[0]["tools"]} - {"DeferredToolPlaceholder"}
    assert offered <= set(projects.FILE_TOOLS)  # In particular, no way to run commands.
    assert "Bird list" in manager.news[0] and project.session

    claude.script = [[text("Added a wren.")]]
    manager.continue_(project.id, "Add a wren.")
    await until(lambda: project.status != "running", 90)
    assert project.report == "Added a wren."
    assert "List a bird." in str(claude.requests[-1]["messages"])  # It remembers the earlier work.


async def test_cancel_and_limits(manager, claude, config):
    claude.hold.clear()
    first = manager.start("One", "x")
    second = manager.start("Two", "x")
    with pytest.raises(ValueError, match="maximum"):
        manager.start("Three", "x")
    await until(lambda: claude.requests, 60)
    manager.cancel(first.id)
    assert first.status == "cancelled"
    await manager.close()
    assert second.status == "interrupted"
    again = ProjectManager(config.projects, "m", config.data_dir, print)
    assert [p.status for p in again.projects.values()] == ["cancelled", "interrupted"]


def test_path_guard(tmp_path):
    assert outside(tmp_path, "Write", {"file_path": "notes/a.txt"}) is None
    assert outside(tmp_path, "Grep", {"pattern": "/etc", "path": str(tmp_path)}) is None
    assert outside(tmp_path, "Write", {"file_path": "../a.txt"})
    assert outside(tmp_path, "Read", {"file_path": "~/.ssh/id"})
    assert outside(tmp_path, "Read", {"file_path": str(tmp_path) + "-other/a"})
    for pattern in ("C:\\Users\\*", "\\\\server\\share\\*", "/etc/*", "a/../../*", "a\\..\\..\\*"):
        assert outside(tmp_path, "Glob", {"pattern": pattern}), pattern
    (tmp_path / "link").symlink_to("/etc")
    assert outside(tmp_path, "Read", {"file_path": "link/passwd"})
