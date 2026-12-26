"""Low-level driving for a Waveshare UGV02 base over USB serial. A bench test; the mind does not use it yet.

Commands are lines of JSON: {"T":1,"L":0.2,"R":0.2} sets wheel speeds in metres a second, and {"T":136,"cmd":500}
makes the base stop by itself if no new command arrives within 500 ms.
"""

from __future__ import annotations

import argparse
import json
import time
from typing import Any

MAX_SPEED = 0.2  # Metres a second. Deliberately slow.
HEARTBEAT_MS = 500
RESEND_SECONDS = 0.1


class Rover:
    def __init__(self, port: Any, max_speed: float = MAX_SPEED) -> None:
        """port is an open serial port, or anything with write()."""
        self.port = port
        self.max_speed = max_speed
        self._send({"T": 136, "cmd": HEARTBEAT_MS})
        self.stop()

    def _send(self, command: dict[str, Any]) -> None:
        self.port.write((json.dumps(command, separators=(",", ":")) + "\n").encode())

    def _wheels(self, left: float, right: float) -> None:
        limit = self.max_speed
        self._send({"T": 1, "L": max(-limit, min(limit, left)), "R": max(-limit, min(limit, right))})

    def drive(self, left: float, right: float, seconds: float) -> None:
        """Drive for a while, then stop, also if interrupted."""
        end = time.monotonic() + seconds
        try:
            while time.monotonic() < end:
                self._wheels(left, right)
                time.sleep(RESEND_SECONDS)
        finally:
            self.stop()

    def stop(self) -> None:
        self._wheels(0, 0)


def main() -> None:
    parser = argparse.ArgumentParser(prog="houndmind.chassis")
    parser.add_argument("port", help="such as COM5, or /dev/ttyUSB0")
    options = parser.parse_args()
    import serial  # From: pip install -e .[rover]

    input("Put the base on a block with its wheels off the floor, then press Enter. Ctrl+C stops. ")
    with serial.Serial(options.port, 115200, timeout=1) as port:
        time.sleep(2)  # Opening the port can restart the controller board.
        rover = Rover(port)
        for label, left, right in (("Forward", 0.1, 0.1), ("Back", -0.1, -0.1), ("Left", -0.1, 0.1), ("Right", 0.1, -0.1)):
            print(label)
            rover.drive(left, right, 1.5)
            time.sleep(0.5)
    print("Done. If a wheel turned the wrong way, note which and at which step.")


if __name__ == "__main__":
    main()
