"""Questions to Claude over the internet. Called only through the gate, after the owner has said yes."""

from __future__ import annotations

import time
from typing import Any

import anthropic

FALLBACK_BETA = "server-side-fallback-2026-07-01"
NO_KEY = "I have no working Claude key. Set ANTHROPIC_API_KEY and restart me."


def explain(error: Exception) -> str:
    if isinstance(error, (anthropic.AuthenticationError, TypeError)):  # TypeError: the library found no key at all.
        return NO_KEY
    if isinstance(error, anthropic.RateLimitError):
        return "Claude says I am asking too often, or the spending limit is reached."
    if isinstance(error, anthropic.APIStatusError):
        return f"Claude returned an error, code {error.status_code}."
    return "I cannot reach Claude. Check the network."


async def ask(model: str, question: str) -> str:
    """Send this question, and nothing else from the house, to Claude."""
    system = (
        f"Today is {time.strftime('%A %d %B %Y')}. Your answer is read aloud by a robot: be accurate and plain, under "
        "120 words, no formatting. Search the web for anything that may have changed recently. Say when you are unsure."
    )
    messages: list[Any] = [{"role": "user", "content": question}]
    try:
        async with anthropic.AsyncAnthropic(timeout=180.0) as client:
            for _ in range(4):
                response = await client.beta.messages.create(
                    model=model,
                    max_tokens=16000,
                    system=system,
                    messages=messages,
                    tools=[{"type": "web_search_20260318", "name": "web_search", "max_uses": 5}],
                    output_config={"effort": "medium"},
                    betas=[FALLBACK_BETA],
                    fallbacks="default",
                )
                if response.stop_reason != "pause_turn":
                    break
                messages.append({"role": "assistant", "content": response.content})
    except (anthropic.AnthropicError, TypeError) as error:
        raise ValueError(explain(error)) from error
    if response.stop_reason == "refusal":
        raise ValueError("Claude declined that question.")
    text = "".join(block.text for block in response.content if block.type == "text").strip()
    if not text:
        raise ValueError("Claude gave no answer.")
    return text
