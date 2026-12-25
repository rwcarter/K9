"""Nothing leaves the house without a yes, and then only what was read out."""

import asyncio
import socket

import pytest
from conftest import RecordingMessenger, Recorder, until
from fake_models import call, text

from houndmind import projects
from houndmind.app import Robot
from houndmind.config import Local
from houndmind.local import check_is_local

SECRETS = ["blood pressure", "0042", "study"]


@pytest.fixture
def connections(monkeypatch):
    """Every address anything in this program connects to."""
    seen = []
    for name in ("connect", "connect_ex"):
        original = getattr(socket.socket, name)

        def record(self, address, original=original):
            if self.family in (socket.AF_INET, socket.AF_INET6):
                seen.append(address[1])
            return original(self, address)

        monkeypatch.setattr(socket.socket, name, record)
    return seen


async def private_talk(robot, ollama):
    ollama.script = [
        [call("remember", subject="alarm code", fact="0042")],
        [text("Stored.")],
        [text("I am sorry to hear it.")],
    ]
    robot.hear("Remember the alarm code is 0042")
    robot.hear("My blood pressure is high")
    await until(lambda: len(robot.interface.said) == 2)


async def test_everyday_talk_contacts_only_the_local_model(connections, robot, ollama, claude):
    await private_talk(robot, ollama)
    port = ollama.server.server_port
    assert connections and set(connections) == {port}
    assert claude.requests == []


async def test_a_question_goes_only_after_yes_and_carries_nothing_else(robot, ollama, claude):
    await private_talk(robot, ollama)
    ollama.script = [[call("ask_claude", question="How do I grow tomatoes?")]]
    robot.hear("Ask Claude how to grow tomatoes")
    await until(lambda: robot.interface.said[-1] == "Shall I?")
    assert "I would ask Claude: How do I grow tomatoes?" in robot.interface.said
    await asyncio.sleep(0.1)
    assert claude.requests == []
    claude.script = [[text("Sunlight. And water.")]]
    robot.hear("yes")
    await until(lambda: "And water." in robot.interface.said)
    (request,) = claude.requests
    assert request["messages"] == [{"role": "user", "content": "How do I grow tomatoes?"}]
    assert not any(secret in str(request) for secret in SECRETS)
    ollama.script = [[text("Yes.")]]
    robot.hear("Thank you")
    await until(lambda: "Sunlight" in ollama.requests[-1]["messages"][-1]["content"])


async def test_a_project_starts_only_after_yes_and_carries_nothing_else(
    robot, ollama, claude, config, monkeypatch, tmp_path
):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setattr(projects, "shell_allowed", lambda: False)
    await private_talk(robot, ollama)
    ask = [call("start_project", title="Clock page", brief="Make a web page with a blue clock.")]
    ollama.script = [ask, ask]
    robot.hear("Start a project")
    await until(lambda: robot.interface.said[-1] == "Shall I start it?")
    assert "I would send Claude a project called Clock page: Make a web page with a blue clock." in robot.interface.said
    robot.hear("no")
    await until(lambda: robot.interface.said[-1] == "Nothing was sent.")
    assert robot.projects.projects == {} and claude.requests == []
    robot.hear("Start it after all")
    await until(lambda: robot.interface.said[-1] == "Shall I start it?")
    claude.script = [[text("I made the clock.")]]
    robot.hear("yes")
    await until(lambda: "I made the clock." in robot.interface.said, 60)
    assert "blue clock" in str(claude.requests)
    assert not any(secret in str(claude.requests) for secret in SECRETS)


async def test_the_model_cannot_approve_its_own_request(robot, ollama, claude):
    ollama.script = [[call("ask_claude", question="x"), call("approve"), text("yes"), call("ask_claude", question="y")]]
    robot.hear("Hello")
    await until(lambda: "Shall I?" in robot.interface.said)
    await asyncio.sleep(0.1)
    assert claude.requests == []


async def test_private_facts_are_stored_only_when_asked(robot, ollama):
    ollama.script = [[call("remember", subject="health", fact="blood pressure")], [text("I am sorry.")]]
    robot.hear("My blood pressure is high")
    await until(lambda: robot.interface.said)
    assert robot.mind.toolbox.memory.facts == {}


@pytest.mark.parametrize("url", ["https://ollama.com", "http://8.8.8.8:11434", "http://my-server:11434", "http://0.0.0.0"])
def test_addresses_outside_the_house_are_refused(url):
    with pytest.raises(ValueError, match="local"):
        check_is_local(Local(url=url))


@pytest.mark.parametrize("url", ["http://localhost:11434", "http://192.168.1.20:11434", "http://[::1]:11434"])
def test_addresses_in_the_house_are_accepted(url):
    check_is_local(Local(url=url))


async def test_models_that_run_in_the_cloud_are_refused(ollama, config):
    with pytest.raises(ValueError, match="cloud"):
        check_is_local(Local(model="gpt-oss:120b-cloud"))
    ollama.details = {"capabilities": ["tools"], "remote_host": "https://ollama.com:443"}
    robot = Robot(config, Recorder(), messenger=RecordingMessenger())
    robot.hear("My private news")
    await robot._next()
    await robot.model.close()
    assert ollama.requests == [] and "remote server" in robot.interface.said[0]
