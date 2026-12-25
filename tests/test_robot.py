import asyncio
import json

from conftest import until
from fake_models import call, text


def last_words(ollama):
    return ollama.requests[-1]["messages"][-1]["content"]


async def test_speaks_in_sentences(robot, ollama):
    ollama.script = [[text("I am here. Battery is full.")], [text("Yes.")]]
    robot.hear("Hello")
    await until(lambda: len(robot.interface.said) == 2)
    assert robot.interface.said == ["I am here.", "Battery is full."]
    robot.hear("Are you sure")
    await until(lambda: len(robot.interface.said) == 3)
    assert [m["role"] for m in ollama.requests[1]["messages"]] == ["system", "user", "assistant", "user"]


async def test_moves_and_learns_that_he_arrived(robot, ollama):
    ollama.script = [[text("Going."), call("go_to", room="Kitchen")], [text("On my way.")], [text("In the kitchen.")]]
    robot.hear("Go and see if the kitchen is empty")
    await until(lambda: robot.body.room == "kitchen" and len(robot.interface.said) == 2)
    robot.hear("Did you get there")
    await until(lambda: len(ollama.requests) == 3)
    assert "Arrived in the kitchen" in last_words(ollama)


async def test_stop_works_while_the_model_is_silent(robot, ollama):
    robot.body.seconds_per_room = 60
    robot.body.go_to("hall")
    ollama.hold.clear()
    robot.hear("Tell me a story")
    await until(lambda: ollama.requests)
    robot.hear("Stop!")
    assert robot.body.activity == "standing still"
    assert robot.interface.hushed == 1
    ollama.hold.set()
    ollama.script = [[text("Ready.")]]
    robot.hear("Are you there")
    await until(lambda: robot.interface.said == ["Ready."])
    assert "said stop" in last_words(ollama) and "cut off" in last_words(ollama)


async def draft(robot, ollama, words="Dinner is at seven."):
    count = len(robot.interface.said)
    ollama.script = [[call("send_message", person="sam", text=words)]]
    robot.hear("Tell Sam dinner is at seven")
    await until(lambda: "Shall I send it?" in robot.interface.said[count:])


async def test_message_needs_a_yes(robot, ollama):
    await draft(robot, ollama)
    assert robot.sent == []
    assert robot.interface.said == ["Message to Sam: Dinner is at seven.", "Shall I send it?"]
    robot.hear("Yes, send it.")
    await until(lambda: robot.sent)
    assert robot.sent == [("sam@example.com", "Dinner is at seven.")]
    robot.hear("yes")  # A second yes is ordinary talk, not a second send.
    await until(lambda: len(ollama.requests) == 2)
    assert len(robot.sent) == 1


async def test_no_and_changes_and_stop_do_not_send(robot, ollama):
    await draft(robot, ollama)
    robot.hear("no")
    await until(lambda: robot.interface.said[-1] == "Nothing was sent.")
    await draft(robot, ollama)
    robot.hear("Yes but make it eight")
    await until(lambda: len(ollama.requests) == 3)
    assert "nothing was sent" in last_words(ollama)
    await draft(robot, ollama)
    robot.hear("stop")
    robot.hear("yes")
    await asyncio.sleep(0.2)
    assert robot.sent == []


async def test_early_yes_does_not_count(robot, ollama):
    ollama.hold.clear()
    ollama.script = [[call("send_message", person="Sam", text="Hi.")]]
    robot.hear("Tell Sam hi")
    await until(lambda: ollama.requests)
    robot.hear("yes")
    ollama.hold.set()
    await until(lambda: robot.interface.said.count("Shall I send it?") == 2)
    assert robot.sent == []


async def test_expired_proposal_is_dropped(robot, ollama):
    robot.gate.confirm_seconds = 0.05
    await draft(robot, ollama)
    await asyncio.sleep(0.1)
    robot.hear("yes")
    await until(lambda: len(ollama.requests) == 2)
    assert robot.sent == []


async def test_failed_send_is_reported(robot, ollama):
    robot.mind.toolbox.messenger.fail = True
    await draft(robot, ollama)
    robot.hear("yes")
    await until(lambda: "That failed, for the message to Sam." in robot.interface.said)


async def test_unknown_contact_is_refused(robot, ollama):
    ollama.script = [[call("send_message", person="Alex", text="Hi")], [text("I do not know Alex.")]]
    robot.hear("Message Alex")
    await until(lambda: robot.interface.said)
    assert "FAILED: no contact" in last_words(ollama)


async def test_news_waits_for_the_answer(robot, ollama):
    await draft(robot, ollama)
    robot.event("Battery is low.", True)
    await asyncio.sleep(0.1)
    assert "Battery is low." not in robot.interface.said
    robot.hear("yes")
    await until(lambda: "Battery is low." in robot.interface.said)
    assert robot.sent


async def test_memory_survives_a_restart(robot, ollama, config):
    ollama.script = [[call("remember", subject="Sam", fact="likes tea")], [text("Stored.")]]
    robot.hear("Remember that Sam likes tea")
    await until(lambda: robot.interface.said)
    assert json.loads((config.data_dir / "memory.json").read_text()) == {"sam": "likes tea"}


async def test_unusable_model_is_explained(robot, ollama):
    ollama.details = {"capabilities": ["completion"]}
    robot.hear("Hello")
    await until(lambda: robot.interface.said)
    assert "cannot use tools" in robot.interface.said[0]
    assert ollama.requests == []


async def test_simple_commands_do_not_need_the_model(robot, ollama):
    robot.hear("K9, please go to the living room.")
    robot.hear("Where are you?")
    robot.hear("Follow me")
    await until(lambda: len(robot.interface.said) == 3)
    assert robot.interface.said[0] == "Moving to the living room."
    assert robot.interface.said[2] == "Following you."
    assert ollama.requests == []
    robot.hear("Go to the kitchen and tell me a joke")
    robot.hear("Go to the moon")
    await until(lambda: len(ollama.requests) == 2)
    assert "Following you" in ollama.requests[0]["messages"][-1]["content"]


async def test_a_simple_command_is_not_a_yes(robot, ollama):
    await draft(robot, ollama)
    robot.hear("Follow me")
    await until(lambda: robot.interface.said[-1] == "Following you.")
    robot.hear("yes")
    await until(lambda: len(ollama.requests) == 2)
    assert robot.sent == []
