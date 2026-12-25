from pathlib import Path

import pytest

from houndmind.config import Robot, load
from houndmind.phrases import answer, is_stop, strip_name

NAMES = ["K9", *Robot().name_aliases]


@pytest.mark.parametrize("words", ["Stop!", "K9, stop.", "stop stop stop", "Stop, K9", "Hey K-9, halt", "Stop, K 9.", "canine stop"])
def test_stop(words):
    assert is_stop(words, NAMES)


@pytest.mark.parametrize("words", ["stop the bird project", "when does the bus stop", "K9", ""])
def test_not_stop(words):
    assert not is_stop(words, NAMES)


@pytest.mark.parametrize(
    ("words", "expected"),
    [("Yes.", True), ("K9, yes send it", True), ("Don't send it.", False), ("No", False), ("yes but later", None),
     ("okay", None), ("thank you", None), ("yes no", None), ("", None)],
)
def test_answer(words, expected):
    assert answer(words, NAMES) is expected


def test_name():
    assert strip_name("Hey K9, where are you?", NAMES) == (True, "where are you?")
    assert strip_name("K99 is a number", NAMES)[0] is False


def test_example_settings_match_the_code():
    assert load(Path(__file__).parent.parent / "config.example.toml").robot.name == "K9"


def test_typo_in_settings_is_reported(tmp_path):
    (tmp_path / "config.toml").write_text("[robot]\nnmae = 'x'\n")
    with pytest.raises(ValueError, match="nmae"):
        load(tmp_path / "config.toml")


@pytest.mark.parametrize("heard", ["K9, sit", "K-9 sit", "Hey K 9, sit", "K nine, sit", "Canine, sit"])
def test_ways_his_name_may_be_written(heard):
    assert strip_name(heard, NAMES) == (True, "sit")
