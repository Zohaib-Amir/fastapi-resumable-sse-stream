"""Bounded in-memory token logs, one per response. Lives in a single process."""

import asyncio
import time
import uuid
from dataclasses import dataclass, field


@dataclass
class ResponseLog:
    id: str
    created: float = field(default_factory=time.monotonic)
    tokens: list[str] = field(default_factory=list)  # token seq N is tokens[N]
    done: bool = False
    drops: int = 0  # bumped to end every open stream (the demo's "drop connection")
    changed: asyncio.Event = field(default_factory=asyncio.Event)

    def append(self, token: str) -> None:
        self.tokens.append(token)
        self._notify()

    def finish(self) -> None:
        self.done = True
        self._notify()

    def drop_streams(self) -> None:
        self.drops += 1
        self._notify()

    def _notify(self) -> None:
        # Wake every stream waiting on the current event, then start a fresh one.
        self.changed.set()
        self.changed = asyncio.Event()


class LogStore:
    """Keeps at most `max_logs` logs, each for at most `ttl` seconds. Oldest go first."""

    def __init__(self, max_logs: int, ttl: float) -> None:
        self.max_logs = max_logs
        self.ttl = ttl
        self._logs: dict[str, ResponseLog] = {}  # insertion order is creation order

    def create(self) -> ResponseLog:
        log = ResponseLog(id=uuid.uuid4().hex)
        self._logs[log.id] = log
        self._evict()
        return log

    def get(self, log_id: str) -> ResponseLog | None:
        self._evict()
        return self._logs.get(log_id)

    def _evict(self) -> None:
        # Streams already reading an evicted log finish normally; new requests get a 404.
        now = time.monotonic()
        while self._logs:
            oldest = next(iter(self._logs.values()))
            if len(self._logs) <= self.max_logs and now - oldest.created < self.ttl:
                return
            del self._logs[oldest.id]
