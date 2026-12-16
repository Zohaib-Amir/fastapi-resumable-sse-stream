# fastapi-resumable-sse-stream

A streamed answer that survives a dropped connection: FastAPI's native SSE plus a React hook on `EventSource`.

- `POST /responses` starts generation in a background task that writes tokens to a bounded in-memory log.
- `GET /responses/{id}/events` streams the log as `ServerSentEvent(id=seq)`, reading `Last-Event-ID` via `Header()` to resume.
- `useResumableStream` (`web/src`) applies each event id once.
- `GET /naive/events` generates inside the request, for comparison.

The model is simulated (a fixed answer, one word per token). No API keys.

## Run

Needs Docker and make.

```sh
make test   # pytest (server) and vitest (hook)
make demo   # page on http://localhost:8000
make down   # remove containers
```

## What the output shows

- `test_resumable_stream_after_drop`: the connection is cut mid-answer, the reconnect sends `Last-Event-ID`, and every token id arrives once.
- `test_naive_stream_after_drop`: same check on the naive endpoint, an expected failure (XFAIL). The reconnect restarts generation, repeating the first 10 tokens.
- vitest: duplicate and replayed ids leave the hook's text unchanged.

In the demo, "Drop connection" makes the server end the stream, like a proxy timeout. The browser reconnects and the page shows the id it resumed after.

## Trade-offs

- **In-memory vs shared log.** Single process only: another instance would answer a reconnect with 404. Sticky sessions help until a deploy; a shared log (such as Redis Streams) survives both, at a network hop per read.
- **Bounds.** Logs are capped by count, age and length (`server/app/main.py`). After expiry the hook reports `failed`.
- **SSE vs WebSocket.** The stream is one-way. SSE is plain HTTP with built-in retries and `Last-Event-ID`; a WebSocket would need the same log and ids.

## Still rough

Generation continues after all clients leave. Ids are unauthenticated. Real network loss in a browser is untested.
