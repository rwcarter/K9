# Houndmind

The mind of a home robot dog: he talks, acts through a small set of tools, drafts messages, and hands bigger jobs to a
Claude agent that works in the background. The body is simulated for now. He is
called K9, and his personality is an original one. Change the name in `config.toml` and the personality in
`houndmind/persona.py`.

## Set up (Windows, PowerShell)

You need Python 3.11 to 3.13 and a Claude API key from https://platform.claude.com. Set a monthly spending limit there too.

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .[voice,dev]
copy config.example.toml config.toml
$env:ANTHROPIC_API_KEY = "your key"
python -m houndmind            # typing
python -m houndmind --voice    # microphone and speakers
```

The key set this way lasts until you close the window. To keep it, add it under "Edit environment variables for your
account" in Windows. Never put it in `config.toml`. The first voice start downloads about 200 MB.

## Things to try

- "K9, go to the kitchen."
- "K9, remember that Sam likes tea."
- "K9, tell Sam dinner is at seven." Add Sam under `[contacts]` first.
- "K9, start a new project: a web page that shows a clock." Then "How is the project going?"
- "Stop."

In voice mode, say his name first. For a few seconds after he speaks you can leave it out.

## How it works

| File | Job |
| --- | --- |
| `app.py` | Decides who gets each thing that is heard |
| `mind.py` | The conversation with Claude; hard questions go to a larger model with web search |
| `tools.py` | Everything he can do |
| `body.py` | The simulated body. A real chassis replaces this class |
| `messaging.py` | Drafts, confirmation and sending |
| `projects.py` | Background Claude agents |
| `voice.py` | Speech recognition and voice, both on this PC |
| `phrases.py` | "Stop", "yes" and "no", understood without Claude |

## Limits he works under

- **Stop** never waits for Claude. It halts the body, silences him and throws away any unsent message. It does not
  cancel background projects; ask him to do that. With speakers he cannot hear you while he is talking, so use
  headphones and set `headphones = true`, or wait for the sentence to end. This is a convenience, not a safety device: a
  real robot also needs a physical stop button.
- **Messages** are read out word for word and sent only after a clear "yes". The program enforces this, not Claude. He
  does not recognise voices, so anyone in the room can say yes.
- **Projects** each get a folder in `~/robot-projects`. The agent's file tools cannot read or write outside it. On
  Windows it cannot run commands, because there is no sandbox for them there, so code it writes has not been run. On
  Linux, macOS or WSL it can, inside a sandbox. A run stops at about `max_budget_usd` (an estimate, so it can go
  slightly over).
- **Events** such as a finished project let him speak, but not start new actions.
- **Privacy:** audio stays on this PC. The words he accepts, his stored facts and room state go to Claude.
  His data is in `data/`.

## Tests

`python -m pytest` uses a stand-in for Claude, so it is free and needs no key.
