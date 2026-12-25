"""The local model, reached through Ollama on this PC or another machine in the house."""

from __future__ import annotations

import ipaddress
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx

from .config import Local


class LocalModelError(Exception):
    """The local model cannot be used. The text is meant to be spoken."""


def check_is_local(settings: Local) -> None:
    """Refuse any address outside the house, and any model that Ollama would run in its cloud."""
    host = urlsplit(settings.url).hostname or ""
    if host != "localhost":
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            raise ValueError(f"[local] url must use localhost or a home network number, not {host!r}") from None
        if not (address.is_loopback or address.is_private) or address.is_unspecified:
            raise ValueError(f"[local] url points outside the house: {host}")
    if "cloud" in settings.model.casefold():
        raise ValueError(f"[local] model {settings.model!r} runs in Ollama's cloud. Choose a downloaded one.")


@dataclass
class Reply:
    """What the model said, filled in while it streams."""

    text: str = ""
    calls: list[tuple[str, Any]] = field(default_factory=list)
    raw_calls: list[Any] = field(default_factory=list)
    finished: bool = False
    reason: str = ""


class LocalModel:
    def __init__(self, settings: Local) -> None:
        check_is_local(settings)
        self.settings = settings
        # No proxies and no redirects: requests go to that address or nowhere.
        self._http = httpx.AsyncClient(
            base_url=settings.url,
            trust_env=False,
            follow_redirects=False,
            timeout=httpx.Timeout(settings.timeout_seconds, connect=5.0),
        )
        self._checked = False

    async def close(self) -> None:
        await self._http.aclose()

    async def check(self) -> None:
        """Ask Ollama about the model: that it is downloaded, can use tools, and is not a link to a remote one."""
        name = self.settings.model
        try:
            response = await self._http.post("/api/show", json={"model": name})
        except httpx.HTTPError as error:
            raise LocalModelError("My local model is not running. Start Ollama on the PC.") from error
        if response.status_code == 404:
            raise LocalModelError(f"The local model {name} is not downloaded. Run: ollama pull {name}")
        if response.status_code != 200:
            raise LocalModelError(f"Ollama returned an error, code {response.status_code}.")
        details = response.json()
        if details.get("remote_host") or details.get("remote_model"):
            raise LocalModelError(f"{name} runs on a remote server, so I will not use it. Choose a downloaded model.")
        if "tools" not in details.get("capabilities", []):
            raise LocalModelError(f"{name} cannot use tools, so I could only talk. Choose a model with tool support.")
        self._checked = True

    async def chat(self, messages: list[Any], tools: list[Any], reply: Reply) -> AsyncIterator[str]:
        """Stream one answer. Yields text as it arrives and fills in reply."""
        if not self._checked:
            await self.check()
        body = {
            "model": self.settings.model,
            "messages": messages,
            "tools": tools,
            "stream": True,
            "think": False,
            "keep_alive": self.settings.keep_loaded,
            "options": {"num_ctx": self.settings.context_tokens, "num_predict": 1000},
        }
        try:
            async with self._http.stream("POST", "/api/chat", json=body) as response:
                if response.status_code != 200:
                    detail = (await response.aread()).decode(errors="replace")[:300]
                    raise LocalModelError(f"The local model failed: {detail}")
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    part = json.loads(line)
                    if "error" in part:
                        raise LocalModelError(f"The local model failed: {part['error']}")
                    message = part.get("message", {})
                    for call in message.get("tool_calls") or []:
                        reply.raw_calls.append(call)
                        reply.calls.append((call["function"]["name"], call["function"].get("arguments") or {}))
                    if text := message.get("content"):
                        reply.text += text
                        yield text
                    if part.get("done"):
                        reply.finished, reply.reason = True, part.get("done_reason", "")
        except httpx.HTTPError as error:
            self._checked = False
            raise LocalModelError("I lost contact with my local model. Check that Ollama is running.") from error
        if not reply.finished:
            raise LocalModelError("My local model stopped partway through.")
