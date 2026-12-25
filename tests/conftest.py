import asyncio
import contextlib

import pytest
from fake_models import FakeClaude, FakeOllama

from houndmind.app import Robot
from houndmind.config import Config


class Recorder:
    """An interface that remembers what was said."""

    def __init__(self):
        self.said, self.shown, self.hushed = [], [], 0

    def start(self, heard):
        self.heard = heard

    async def say(self, text):
        self.said.append(text)

    def hush(self):
        self.hushed += 1

    def show(self, text):
        self.shown.append(text)

    def close(self):
        pass


class RecordingMessenger:
    def __init__(self):
        self.sent, self.fail = [], False

    async def send(self, address, text):
        if self.fail:
            raise ConnectionError("no route")
        self.sent.append((address, text))
        return "sent"


async def until(condition, seconds=10):
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.01)


@pytest.fixture
def claude():
    fake = FakeClaude()
    yield fake
    fake.close()


@pytest.fixture
def config(tmp_path):
    config = Config(data_dir=tmp_path / "data", contacts={"Sam": "sam@example.com"})
    config.projects.root = str(tmp_path / "projects")
    config.body.seconds_per_room = 0.02
    return config


@pytest.fixture
def ollama(config):
    fake = FakeOllama()
    config.local.url = fake.url
    yield fake
    fake.close()


@pytest.fixture
async def robot(ollama, claude, config, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", claude.url)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    robot = Robot(config, Recorder(), messenger=RecordingMessenger())
    robot.sent = robot.mind.toolbox.messenger.sent
    task = asyncio.create_task(robot.run())
    await asyncio.sleep(0)
    yield robot
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
