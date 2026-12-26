"""One-step setup. On Windows, double-click setup.bat. Elsewhere: python3 setup_k9.py"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PYTHON = HERE / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def yes(question: str) -> bool:
    return input(f"{question} [y/N] ").strip().casefold() in ("y", "yes")


def run(*command: str) -> bool:
    print(">", " ".join(command))
    return subprocess.run(command, cwd=HERE).returncode == 0


def main() -> None:
    if not (3, 11) <= sys.version_info[:2] <= (3, 14):
        sys.exit(f"K9 needs Python 3.11 to 3.14, but this is {sys.version.split()[0]} ({sys.executable}).")
    if not PYTHON.exists() and not run(sys.executable, "-m", "venv", str(HERE / ".venv")):
        sys.exit("Could not make the .venv folder.")
    if not run(str(PYTHON), "-m", "pip", "install", "-e", ".[voice]"):
        sys.exit("Installing the parts failed. The message above says why.")
    config = HERE / "config.toml"
    if not config.exists():
        shutil.copy(HERE / "config.example.toml", config)
        print("Made config.toml.")
    found = re.search(r'^\[local\][^\[]*?^model\s*=\s*"([^"]+)"', config.read_text(encoding="utf-8"), re.M)
    model = found[1] if found else "qwen3.5:4b"
    ollama = shutil.which("ollama")
    if not ollama:
        print(f"\nOllama is not installed here. Get it from https://ollama.com/download and run this again, or, if "
              "another PC at home does the thinking, set its address under [local] in config.toml.")
        return
    if os.name == "nt" and os.environ.get("OLLAMA_NO_CLOUD") != "1":
        if yes("Turn off Ollama's cloud features for your Windows account?") and run("setx", "OLLAMA_NO_CLOUD", "1"):
            print("Quit Ollama from the tray and open it again for this to take effect.")
    if yes(f"Download the model {model} now (a few gigabytes)?") and not run(ollama, "pull", model):
        print("The download failed. Is Ollama running?")
    print("\nSetup finished. " + ("Double-click talk.bat or type.bat." if os.name == "nt"
                                  else f"Run: {PYTHON} -m houndmind --voice"))


if __name__ == "__main__":
    main()
