"""Ears and voice, both on this computer. Sound never leaves it.

Audio is cut into utterances with a voice detector, turned into text by Whisper, and passed on only if it starts with
the robot's name, or comes just after he has spoken. Everything else is discarded.
"""

from __future__ import annotations

import asyncio
import collections
import queue
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

import numpy as np
import sounddevice as sd
import webrtcvad
from faster_whisper import WhisperModel
from piper_tts import PiperVoice
from piper_tts.config import SynthesisConfig
from piper_tts.download_voices import download_voice

from .config import Config
from .phrases import is_stop, strip_name

RATE = 16_000
FRAME_MS = 30
FRAME = RATE * FRAME_MS // 1000
SILENCE_FRAMES = 700 // FRAME_MS
START_FRAMES = 4
LONGEST_FRAMES = 20_000 // FRAME_MS


def utterances(frames: Iterable[bytes | None], detector: webrtcvad.Vad) -> Iterator[np.ndarray]:
    """Group 30 ms frames into spoken phrases. A None frame means "forget what you were collecting"."""
    before: collections.deque[tuple[bytes, bool]] = collections.deque(maxlen=10)
    spoken: list[bytes] = []
    quiet = 0
    for frame in frames:
        if frame is None:
            before.clear()
            spoken, quiet = [], 0
            continue
        voiced = detector.is_speech(frame, RATE)
        if not spoken:
            before.append((frame, voiced))
            if sum(v for _, v in before) >= START_FRAMES:
                spoken = [f for f, _ in before]
                before.clear()
                quiet = 0
            continue
        spoken.append(frame)
        quiet = 0 if voiced else quiet + 1
        if quiet >= SILENCE_FRAMES or len(spoken) >= LONGEST_FRAMES:
            yield np.frombuffer(b"".join(spoken), np.int16).astype(np.float32) / 32768
            spoken, quiet = [], 0


def robot_effect(audio: np.ndarray, rate: int, amount: float) -> np.ndarray:
    """Mix in a buzzing copy of the voice and a very short echo, for a metallic edge."""
    if amount <= 0:
        return audio
    t = np.arange(len(audio)) / rate
    buzz = audio * np.sin(2 * np.pi * 55 * t)
    delay = int(rate * 0.008)
    echo = np.concatenate([np.zeros(delay), audio[:-delay]]) if len(audio) > delay else np.zeros(len(audio))
    mixed = audio * (1 - amount * 0.6) + buzz * amount + echo * amount * 0.4
    peak = float(np.max(np.abs(mixed), initial=0.0))
    return (mixed / max(peak, 1.0)).astype(np.float32)


def raise_pitch(audio: np.ndarray, pitch: float) -> np.ndarray:
    """Play the sound `pitch` times faster: higher and shorter. The voice is made longer beforehand to make up."""
    if pitch == 1.0 or len(audio) < 2:
        return audio
    at = np.arange(0, len(audio), pitch)
    return np.interp(at, np.arange(len(audio)), audio).astype(np.float32)


class Speaker:
    def __init__(self, config: Config) -> None:
        folder = config.data_dir / "voices"
        folder.mkdir(parents=True, exist_ok=True)
        model = folder / f"{config.voice.voice}.onnx"
        if not (model.exists() and Path(f"{model}.json").exists()):
            print(f"Downloading the voice {config.voice.voice} (once)...")
            download_voice(config.voice.voice, folder)
        self.voice = PiperVoice.load(model)
        self.amount = config.voice.robot_effect
        self.pitch = config.voice.pitch
        self.speed = config.voice.speed

    def make(self, text: str) -> tuple[np.ndarray, int]:
        length = getattr(self.voice.config, "length_scale", 1.0) * self.pitch / self.speed
        chunks = list(self.voice.synthesize(text, syn_config=SynthesisConfig(length_scale=length)))
        if not chunks:
            return np.zeros(0, np.float32), RATE
        rate = chunks[0].sample_rate
        audio = np.concatenate([c.audio_float_array for c in chunks]).astype(np.float32)
        return robot_effect(raise_pitch(audio, self.pitch), rate, self.amount), rate


class Recogniser:
    def __init__(self, config: Config) -> None:
        print(f"Loading speech recognition ({config.voice.speech_model})...")
        kind = dict(device="cpu", compute_type="int8")
        try:  # Use the copy on disk without contacting the internet, which happens only for the first download.
            self.model = WhisperModel(config.voice.speech_model, local_files_only=True, **kind)
        except Exception:
            print("Downloading it (once)...")
            self.model = WhisperModel(config.voice.speech_model, **kind)
        # A sentence works better than Whisper's "hotwords" setting, which made it leave the name out.
        self.hint = f"A person is talking to a robot dog named {config.robot.name}."

    def words(self, audio: np.ndarray) -> str:
        segments, _ = self.model.transcribe(
            audio, language="en", beam_size=1, condition_on_previous_text=False, initial_prompt=self.hint
        )
        # Whisper invents words for noise; it marks those segments as probably not speech.
        return " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6).strip()


class VoiceInterface:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.names = [config.robot.name, *config.robot.name_aliases]
        self.speaker = Speaker(config)
        self.recogniser = Recogniser(config)
        self._frames: queue.Queue[bytes | None] = queue.Queue()
        self._speaking = threading.Event()
        self._hush = threading.Event()
        self._open_until = 0.0
        self._stream: sd.RawInputStream | None = None

    # Hearing

    def start(self, heard: Callable[[str], None]) -> None:
        loop = asyncio.get_running_loop()

        def callback(data, frames, when, status) -> None:  # type: ignore[no-untyped-def]
            if self._speaking.is_set() and not self.config.voice.headphones:
                return  # Without headphones he would hear himself.
            self._frames.put(bytes(data))

        def listen() -> None:
            for audio in utterances(iter(self._frames.get, "end"), webrtcvad.Vad(2)):
                text = self.recogniser.words(audio)
                if text and (accepted := self.accept(text)):
                    self.show(f"[heard] {accepted}")
                    loop.call_soon_threadsafe(heard, accepted)

        self._stream = sd.RawInputStream(
            samplerate=RATE, blocksize=FRAME, channels=1, dtype="int16",
            device=self.config.voice.input_device, callback=callback,
        )
        self._stream.start()
        threading.Thread(target=listen, daemon=True).start()

    def accept(self, text: str) -> str | None:
        """Decide whether something heard was meant for him."""
        if is_stop(text, self.names):  # Always, with or without his name.
            return text
        if self._speaking.is_set():
            return None
        named, rest = strip_name(text, self.names)
        if named:
            return rest or "Hello."
        return text if time.monotonic() < self._open_until else None

    # Speaking

    async def say(self, text: str) -> None:
        self._hush.clear()
        self.show(f"{self.config.robot.name}: {text}")
        audio, rate = await asyncio.to_thread(self.speaker.make, text)
        try:
            await asyncio.to_thread(self._play, audio, rate)
        finally:
            self._open_until = time.monotonic() + self.config.voice.follow_up_seconds

    def _play(self, audio: np.ndarray, rate: int) -> None:
        self._speaking.set()
        try:
            with sd.OutputStream(
                samplerate=rate, channels=1, dtype="float32", device=self.config.voice.output_device
            ) as out:
                step = rate // 20
                for i in range(0, len(audio), step):
                    if self._hush.is_set():
                        out.abort()
                        return
                    out.write(audio[i : i + step].reshape(-1, 1))
            time.sleep(0.15)  # Let the room go quiet before listening again.
        finally:
            if not self.config.voice.headphones:
                self._frames.put(None)
            self._speaking.clear()

    def hush(self) -> None:
        self._hush.set()

    def show(self, text: str) -> None:
        print(f"   {text}" if text.startswith("[") else text, flush=True)

    def close(self) -> None:
        self._hush.set()
        if self._stream:
            self._stream.close()
