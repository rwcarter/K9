# Houndmind

The mind of a home robot dog called K9. He talks, moves, remembers, sends email, and hands bigger jobs to a Claude agent
that works in the background. The body is simulated for now. His personality is an original one: edit it in
`houndmind/persona.py`, and his name in `config.toml`.

**He thinks inside your house.** Everyday conversation runs on a model on your own PC. Something leaves only when you
ask for it, and only after he has read out what would be sent and you have said yes.

## Set up (Windows, PowerShell)

1. Install Python 3.11 to 3.13, and [Ollama](https://ollama.com/download).
2. Turn off Ollama's cloud features, download a model, and quit and reopen Ollama:

   ```powershell
   setx OLLAMA_NO_CLOUD 1
   ollama pull qwen3.5:4b
   ```

**Short way:** after step 1, double-click `setup.bat`. It does steps 2 and 3, asking before it changes anything outside
this folder. Then double-click `talk.bat` to speak to him, or `type.bat` to type.

**By hand:**

3. In the folder with this file:

   ```powershell
   py -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -e .[voice,dev]
   copy config.example.toml config.toml
   python -m houndmind            # typing
   python -m houndmind --voice    # microphone and speakers
   ```

The model needs about 4 GB of graphics memory. With 12 GB or more, try `qwen3.5:9b`: pull it, then change `model` under
`[local]`. It also runs without a graphics card, only slower. The first voice start downloads about 200 MB.

### Using a small always-on box as his home base

A small plugged-in computer, such as an N100 box, can stay on all day and run this program: his memory, email, projects
and, for now, his voice. It is not the computer inside the robot. That one comes later and will handle the microphone,
speaker, motors and stop button; the link between the two is not built yet.

Without a graphics card, the model will be slow on the box. If another PC at home has a graphics card, let that one do the thinking:

1. On the PC with the graphics card, do step 2 above. Then run `setx OLLAMA_HOST 0.0.0.0`, quit and reopen Ollama, and
   allow it on private networks when Windows Firewall asks. Never allow public networks or forward the port on your
   router: Ollama has no password, so anyone who can reach it can use it.
2. Find that PC's address with `ipconfig` (the IPv4 address, such as 192.168.1.20). Reserve it in your router so that it
   does not change.
3. On the small box, do steps 1 and 3 without Ollama, and set `url = "http://192.168.1.20:11434"` under `[local]`.

What you say to him then crosses your home network unencrypted, but does not leave the house. The other PC must be awake
for conversation. Without it he still answers to "stop" and to simple commands such as "go to the kitchen", "follow me"
and "where are you", which never use the model.

If you control the box with Remote Desktop and its microphone and speaker are plugged into the box itself, open Remote
Desktop's settings before connecting, then Local Resources, Remote audio, Settings, and choose "Play on remote computer".
Otherwise the sound goes to the PC you are sitting at.

### For questions to Claude and projects

Get an API key at https://platform.claude.com, set a monthly spending limit there, and add the key as
`ANTHROPIC_API_KEY` under "Edit environment variables for your account" in Windows. Everything else works without it.

### For email

In `config.toml`, set `service = "email"`, fill in `[email]`, and add people under `[contacts]`. Put the password in an
environment variable called `ROBOT_EMAIL_PASSWORD`. Gmail and some others need an "app password" here, not your normal
one. Until you do this he only practises, and saves messages to `data/outbox.jsonl`.

## His voice

`pitch`, `speed` and `robot_effect` under `[voice]` shape it. `python -m houndmind.audition` says one line several ways,
saves each as a sound file in `data/audition`, and prints the settings for each. Copy the ones you like into `config.toml`.

## First test of a wheeled base

For a Waveshare UGV02 plugged in by USB. This is not yet connected to his mind. **Put it on a block, wheels off the
floor.** Then `pip install -e .[rover]` and `python -m houndmind.chassis COM5`, using the port Device Manager shows.

## Things to try

- "K9, go to the kitchen."
- "K9, remember that Sam likes tea."
- "K9, ask Claude what the weather is tomorrow."
- "K9, tell Sam dinner is at seven." Add Sam under `[contacts]` first.
- "K9, start a new project: a web page that shows a clock." Then "How is the project going?"
- "Stop."

In voice mode, say his name first. For a few seconds after he speaks you can leave it out.

## What leaves the house

| What | When | What is sent, and to whom |
| --- | --- | --- |
| Conversation, stored facts, rooms, sound | Never | |
| Email | You ask, hear it and say yes | The words read out, to that person through your email provider |
| Question to Claude | You ask, hear it and say yes | The question read out, to Anthropic. Claude may search the web with it |
| Project | You ask, hear it and say yes | The brief read out, then whatever is in that project's folder as it works, plus the folder's path and basic facts about the PC (its Windows version and a random ID), to Anthropic. The agent may search the web |
| Downloads | Setup, and the first voice start | Nothing about you beyond an ordinary download |

The program enforces this, not the model: tools that reach outside can only make a proposal, and `gate.py` holds it until
you answer. Two limits to know: he does not recognise voices, so anyone in the room can say yes, and if you ask him to
include something private he will, so listen to what he reads out. The model address must be this PC or another on your
home network, and models that Ollama runs in its cloud are refused. Ollama itself checks for updates.

## How it works

| File | Job |
| --- | --- |
| `app.py` | Decides who gets each thing that is heard |
| `quick.py` | Simple commands, done without the model |
| `mind.py`, `local.py` | Conversation, with the local model |
| `tools.py` | Everything he can do |
| `gate.py` | Holds anything bound for outside until you say yes |
| `messaging.py`, `claude.py`, `projects.py` | The three ways out: email, questions, projects |
| `body.py` | The simulated body. A real chassis replaces this class |
| `voice.py` | Speech recognition and voice, both on this PC |
| `phrases.py` | "Stop", "yes" and "no", understood without any model |

## Other limits

- **Stop** never waits for a model. It halts the body, silences him and drops anything waiting for a yes. It does not
  cancel projects; ask him to do that. With speakers he cannot hear you while he is talking, so use headphones and set
  `headphones = true`, or wait for the sentence to end. This is a convenience, not a safety device: a real robot also
  needs a physical stop button.
- **Projects** each get a folder in `~/robot-projects`. The agent's file tools cannot read or write outside it. On
  Windows it cannot run commands, because there is no sandbox for them there, so code it writes has not been run. On
  Linux, macOS or WSL it can, inside a sandbox. A run stops at about `max_budget_usd` (an estimate, so it can go
  slightly over).
- **The local model is small.** It will sometimes misunderstand or be wrong. For anything that matters, ask Claude.

## Tests

`python -m pytest` uses stand-ins for the models, so it is free and needs no key.
