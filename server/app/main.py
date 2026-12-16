"""Token streams that survive a dropped connection.

Generation runs in a background task and writes to a log. Clients read the log over
SSE and, after a reconnect, continue from the id in the Last-Event-ID header.
"""

import asyncio
import os
from collections.abc import AsyncIterable, AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.sse import EventSourceResponse, ServerSentEvent
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .log import LogStore, ResponseLog
from .simulated_model import stream_simulated_tokens

TOKEN_DELAY = float(os.environ.get("TOKEN_DELAY", "0.1"))  # seconds between simulated tokens
MAX_LOGS = 100
LOG_TTL_SECONDS = 600
MAX_TOKENS_PER_RESPONSE = 4096
RETRY_MS = 1000  # how long EventSource waits before reconnecting

store = LogStore(max_logs=MAX_LOGS, ttl=LOG_TTL_SECONDS)
running: set[asyncio.Task[None]] = set()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    for task in running:
        task.cancel()


app = FastAPI(title="Resumable SSE token streams", lifespan=lifespan)


class NewResponse(BaseModel):
    prompt: str


async def generate(log: ResponseLog, prompt: str) -> None:
    """Not tied to any request, so a dropped client does not stop it."""
    try:
        async for token in stream_simulated_tokens(prompt, TOKEN_DELAY):
            if len(log.tokens) >= MAX_TOKENS_PER_RESPONSE:
                break
            log.append(token)
    finally:
        log.finish()


@app.post("/responses", status_code=201)
async def create_response(body: NewResponse) -> dict[str, str]:
    log = store.create()
    task = asyncio.create_task(generate(log, body.prompt))
    running.add(task)
    task.add_done_callback(running.discard)
    return {"id": log.id}


def get_log(response_id: str) -> ResponseLog:
    log = store.get(response_id)
    if log is None:
        raise HTTPException(404, "Unknown or expired response")
    return log


@app.get("/responses/{response_id}/events", response_class=EventSourceResponse)
async def response_events(
    log: Annotated[ResponseLog, Depends(get_log)],
    last_event_id: Annotated[int | None, Header()] = None,
) -> AsyncIterable[ServerSentEvent]:
    """Replay the log after Last-Event-ID, then follow it live until generation ends."""
    seq = 0 if last_event_id is None else last_event_id + 1
    drops = log.drops
    yield ServerSentEvent(comment=f"from id {seq}", retry=RETRY_MS)
    while log.drops == drops:
        changed = log.changed  # taken before reading, so an append in between still wakes us
        if seq < len(log.tokens):
            yield ServerSentEvent(data=log.tokens[seq], event="token", id=str(seq))
            seq += 1
        elif log.done:
            # Data is the token count; EventSource ignores events without data.
            yield ServerSentEvent(data=seq, event="done")
            return
        else:
            await changed.wait()
    # Dropped: end without "done", so EventSource reconnects with Last-Event-ID.


@app.post("/responses/{response_id}/disconnect", status_code=204)
async def disconnect(log: Annotated[ResponseLog, Depends(get_log)]) -> None:
    """Fault injection for the demo: end open streams, as a proxy timeout would."""
    log.drop_streams()


@app.get("/naive/events", response_class=EventSourceResponse)
async def naive_events(prompt: str) -> AsyncIterable[ServerSentEvent]:
    """For comparison: generation runs inside the request. A drop cancels it, and the
    reconnect starts the answer again from the first token."""
    count = 0
    async for token in stream_simulated_tokens(prompt, TOKEN_DELAY):
        yield ServerSentEvent(data=token, event="token")
        count += 1
    yield ServerSentEvent(data=count, event="done")


STATIC_DIR = Path(__file__).parent.parent / "static"  # the built demo page, in Docker
if STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
