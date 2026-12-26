import json
import sys
import types

import pytest

from houndmind.chassis import Rover
from houndmind.config import load


class Port:
    def __init__(self):
        self.lines = []

    def write(self, data):
        self.lines.append(json.loads(data))


def test_rover_limits_speed_and_ends_stopped():
    port = Port()
    Rover(port).drive(5, -5, 0.25)
    assert port.lines[0] == {"T": 136, "cmd": 500}
    assert {"T": 1, "L": 0.2, "R": -0.2} in port.lines
    assert port.lines[-1] == {"T": 1, "L": 0, "R": 0}


def test_rover_stops_when_interrupted(monkeypatch):
    port = Port()
    rover = Rover(port)

    def interrupt(_):
        raise KeyboardInterrupt

    monkeypatch.setattr("houndmind.chassis.time.sleep", interrupt)
    with pytest.raises(KeyboardInterrupt):
        rover.drive(0.1, 0.1, 5)
    assert port.lines[-1] == {"T": 1, "L": 0, "R": 0}


def test_pitch_shortens_by_the_same_factor(monkeypatch):
    np = pytest.importorskip("numpy")
    for module in ("faster_whisper", "piper_tts", "webrtcvad"):
        pytest.importorskip(module)
    # No sound card is needed for this, and the real module fails to import without the sound library.
    monkeypatch.setitem(sys.modules, "sounddevice", types.ModuleType("sounddevice"))
    from houndmind import voice

    out = voice.raise_pitch(np.zeros(1120, np.float32), 1.12)
    assert abs(len(out) - 1000) <= 1


def test_silly_pitch_is_refused(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("[voice]\npitch = 9\n")
    with pytest.raises(ValueError):
        load(path)
