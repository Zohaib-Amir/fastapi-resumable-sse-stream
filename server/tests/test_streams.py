import json
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app import main
from app.log import LogStore
from app.simulated_model import simulated_tokens

PROMPT = "What happens when the connection drops?"
EXPECTED = simulated_tokens(PROMPT)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(main, "TOKEN_DELAY", 0.005)
    # One TestClient context = one event loop, so background generation outlives requests.
    with TestClient(main.app) as client:
        yield client


def read_events(lines: Iterator[str], stop_after: int | None = None) -> list[dict[str, str]]:
    """Parse SSE frames (comment-only frames are skipped). Stop after `stop_after` events."""
    events: list[dict[str, str]] = []
    frame: dict[str, str] = {}
    for line in lines:
        if line:
            name, _, value = line.partition(":")
            frame[name] = value.removeprefix(" ")
            continue
        if "data" in frame:
            events.append(frame)
        frame = {}
        if len(events) == stop_after:
            break
    return events


def stream_with_drop(client: TestClient, url: str, drop_after: int) -> list[dict[str, str]]:
    """Read a few events, cut the connection, then reconnect the way EventSource does."""
    with client.stream("GET", url) as response:
        events = read_events(response.iter_lines(), stop_after=drop_after)
    # Leaving the block closed the connection halfway through the answer.
    last_id = events[-1].get("id")
    headers = {"Last-Event-ID": last_id} if last_id is not None else {}
    with client.stream("GET", url, headers=headers) as response:
        events += read_events(response.iter_lines())
    return events


def assert_exactly_once(events: list[dict[str, str]]) -> None:
    tokens = [e for e in events if e["event"] == "token"]
    assert "".join(json.loads(e["data"]) for e in tokens) == "".join(EXPECTED)
    assert [e.get("id") for e in tokens] == [str(i) for i in range(len(EXPECTED))]
    assert events[-1]["event"] == "done"


def start(client: TestClient) -> str:
    response = client.post("/responses", json={"prompt": PROMPT})
    assert response.status_code == 201
    return response.json()["id"]


def test_resumable_stream_after_drop(client: TestClient) -> None:
    response_id = start(client)
    events = stream_with_drop(client, f"/responses/{response_id}/events", drop_after=10)
    assert_exactly_once(events)


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="naive endpoint: the drop cancels generation and the reconnect restarts it, "
    "so the first 10 tokens arrive twice",
)
def test_naive_stream_after_drop(client: TestClient) -> None:
    events = stream_with_drop(client, f"/naive/events?prompt={PROMPT}", drop_after=10)
    assert_exactly_once(events)


def test_last_event_id_replays_from_the_next_id(client: TestClient) -> None:
    response_id = start(client)
    url = f"/responses/{response_id}/events"
    with client.stream("GET", url) as response:
        read_events(response.iter_lines())  # returns once generation has finished
    with client.stream("GET", url, headers={"Last-Event-ID": "4"}) as response:
        events = read_events(response.iter_lines())
    assert [e.get("id") for e in events[:-1]] == [str(i) for i in range(5, len(EXPECTED))]


def test_disconnect_ends_open_streams_without_done(client: TestClient) -> None:
    response_id = start(client)
    with client.stream("GET", f"/responses/{response_id}/events") as response:
        lines = response.iter_lines()
        events = read_events(lines, stop_after=3)
        assert client.post(f"/responses/{response_id}/disconnect").status_code == 204
        events += read_events(lines)
    # No "done", so a browser's EventSource treats this as a lost connection and retries.
    assert events[-1]["event"] == "token"
    assert len(events) < len(EXPECTED)


def test_store_is_bounded_by_count_and_age(client: TestClient) -> None:
    store = LogStore(max_logs=2, ttl=60)
    first, second, third = store.create(), store.create(), store.create()
    assert store.get(first.id) is None
    assert store.get(third.id) is third
    second.created -= 61
    third.created -= 61
    assert store.get(third.id) is None
    assert client.get("/responses/unknown/events").status_code == 404
