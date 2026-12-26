"""Say one line several ways, so that you can pick his voice by ear: python -m houndmind.audition"""

from __future__ import annotations

import argparse
import copy
import wave
from pathlib import Path

import numpy as np
import sounddevice as sd

from .config import load
from .voice import Speaker

LINE = "Affirmative, I am ready. Battery is at ninety percent. Shall I patrol the hall?"
VARIANTS = {  # pitch, speed, robot_effect
    "1-as-before": (1.0, 1.0, 0.35),
    "2-default": (1.12, 1.05, 0.35),
    "3-higher": (1.25, 1.05, 0.35),
    "4-crisp": (1.18, 1.15, 0.2),
    "5-metallic": (1.15, 1.0, 0.6),
}


def main() -> None:
    parser = argparse.ArgumentParser(prog="houndmind.audition")
    parser.add_argument("--config", type=Path, default=Path("config.toml"))
    parser.add_argument("--text", default=LINE)
    options = parser.parse_args()
    config = load(options.config)
    folder = config.data_dir / "audition"
    folder.mkdir(parents=True, exist_ok=True)
    speaker = Speaker(config)
    for name, (pitch, speed, effect) in VARIANTS.items():
        voice = copy.copy(speaker)
        voice.pitch, voice.speed, voice.amount = pitch, speed, effect
        audio, rate = voice.make(options.text)
        with wave.open(str(folder / f"{name}.wav"), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(rate)
            out.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
        print(f"{name}: pitch = {pitch}, speed = {speed}, robot_effect = {effect}")
        sd.play(audio, rate, device=config.voice.output_device)
        sd.wait()
    print(f"Saved in {folder}")


if __name__ == "__main__":
    main()
