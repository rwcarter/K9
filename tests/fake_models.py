"""Stand-ins for the Claude API and for Ollama, so tests cost nothing and need no key or model."""

from __future__ import annotations

import contextlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def text(value: str) -> dict[str, Any]:
    return {"type": "text", "text": value}


def call(name: str, id: str = "toolu_1", **arguments: Any) -> dict[str, Any]:
    return {"type": "tool_use", "id": id, "name": name, "input": arguments}


class FakeClaude:
    """Answers each /v1/messages request with the next scripted list of content blocks."""

    def __init__(self) -> None:
        self.script: list[Any] = []
        self.requests: list[dict[str, Any]] = []
        self.hold = threading.Event()
        self.hold.set()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args: Any) -> None:
                pass

            def do_HEAD(self) -> None:
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def reply(self, status: int, body: bytes, kind: str) -> None:
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                with contextlib.suppress(ConnectionError):  # The robot hung up, as it does on "stop".
                    self.wfile.write(body)

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if not self.path.startswith("/v1/messages") or "count_tokens" in self.path:
                    self.reply(200, b'{"input_tokens": 10}', "application/json")
                    return
                fake.requests.append(body)
                step = fake.script.pop(0) if fake.script else [text("Done.")]
                fake.hold.wait(10)
                if isinstance(step, int):
                    error = {"type": "error", "error": {"type": "authentication_error", "message": "no"}}
                    self.reply(step, json.dumps(error).encode(), "application/json")
                    return
                stop = "tool_use" if any(b["type"] == "tool_use" for b in step) else "end_turn"
                message = {
                    "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": step,
                    "stop_reason": stop, "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 5},
                }
                if not body.get("stream"):
                    self.reply(200, json.dumps(message).encode(), "application/json")
                    return
                events: list[dict[str, Any]] = [
                    {"type": "message_start", "message": {**message, "content": [], "stop_reason": None}}
                ]
                for index, block in enumerate(step):
                    if block["type"] == "text":
                        empty = {"type": "text", "text": ""}
                        size = 7
                        parts = [block["text"][i : i + size] for i in range(0, len(block["text"]), size)]
                        deltas = [{"type": "text_delta", "text": part} for part in parts]
                    else:
                        empty = {**block, "input": {}}
                        deltas = [{"type": "input_json_delta", "partial_json": json.dumps(block["input"])}]
                    events.append({"type": "content_block_start", "index": index, "content_block": empty})
                    events += [{"type": "content_block_delta", "index": index, "delta": d} for d in deltas]
                    events.append({"type": "content_block_stop", "index": index})
                events.append({
                    "type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                    "usage": {"output_tokens": 5},
                })
                events.append({"type": "message_stop"})
                data = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
                self.reply(200, data.encode(), "text/event-stream")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.hold.set()
        self.server.shutdown()
        self.server.server_close()


class FakeOllama:
    """Answers each /api/chat request with the next scripted list of text and tool calls."""

    def __init__(self) -> None:
        self.script: list[Any] = []
        self.requests: list[dict[str, Any]] = []
        self.details: dict[str, Any] = {"capabilities": ["completion", "tools"]}
        self.hold = threading.Event()
        self.hold.set()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/show":
                    lines = [fake.details]
                else:
                    fake.requests.append(body)
                    step = fake.script.pop(0) if fake.script else [text("Done.")]
                    fake.hold.wait(10)
                    lines = []
                    for block in step:
                        if block["type"] == "text":
                            parts = [block["text"][i : i + 7] for i in range(0, len(block["text"]), 7)]
                            lines += [{"message": {"role": "assistant", "content": part}} for part in parts]
                        else:
                            function = {"name": block["name"], "arguments": block["input"]}
                            lines.append({"message": {"content": "", "tool_calls": [{"function": function}]}})
                    lines.append({"message": {"content": ""}, "done": True, "done_reason": "stop"})
                data = "".join(json.dumps(line) + "\n" for line in lines).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                with contextlib.suppress(ConnectionError):
                    self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.hold.set()
        self.server.shutdown()
        self.server.server_close()
