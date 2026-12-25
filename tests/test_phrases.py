from pathlib import Path

import pytest

from houndmind.config import load
from houndmind.phrases import answer, is_stop, strip_name

NAMES = ["Rivet", "rivit"]


@pytest.mark.parametrize("words", ["Stop!", "Rivet, stop.", "stop stop stop", "Stop, Rivet", "hey rivit halt"])
def test_stop(words):
    assert is_stop(words, NAMES)


@pytest.mark.parametrize("words", ["stop the bird project", "when does the bus stop", "Rivet", ""])
def test_not_stop(words):
    assert not is_stop(words, NAMES)


@pytest.mark.parametrize(
    ("words", "expected"),
    [("Yes.", True), ("Rivet, yes send it", True), ("Don't send it.", False), ("No", False), ("yes but later", None),
     ("okay", None), ("thank you", None), ("yes no", None), ("", None)],
)
def test_answer(words, expected):
    assert answer(words, NAMES) is expected


def test_name():
    assert strip_name("Hey Rivet, where are you?", NAMES) == (True, "where are you?")
    assert strip_name("Riveting film", NAMES)[0] is False


def test_example_settings_match_the_code():
    assert load(Path(__file__).parent.parent / "config.example.toml").robot.name == "Rivet"


def test_typo_in_settings_is_reported(tmp_path):
    (tmp_path / "config.toml").write_text("[robot]\nnmae = 'x'\n")
    with pytest.raises(ValueError, match="nmae"):
        load(tmp_path / "config.toml")
