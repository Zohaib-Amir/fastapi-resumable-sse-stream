"""Simulated model: a fixed answer streamed one word per token. No model is called."""

import asyncio
import re
from collections.abc import AsyncIterator

SIMULATED_ANSWER = (
    "This text comes from a simulated model: a fixed answer, sent one word per token "
    "with a short pause between tokens. Generation runs in a background task on the "
    "server and writes each token to an in-memory log under a sequence number. The page "
    "reads that log over Server-Sent Events. When the connection drops, EventSource "
    "reconnects on its own and sends the last id it saw in the Last-Event-ID header. The "
    "server replays the log from the next id, so the answer carries on where it stopped, "
    "with nothing missing and nothing repeated."
)


def simulated_tokens(prompt: str) -> list[str]:
    """Every token for a prompt, in order. Deterministic, so tests can compare against it."""
    return re.findall(r"\s*\S+", f"(Simulated) You asked: {prompt.strip()} {SIMULATED_ANSWER}")


async def stream_simulated_tokens(prompt: str, delay: float) -> AsyncIterator[str]:
    for token in simulated_tokens(prompt):
        await asyncio.sleep(delay)
        yield token
