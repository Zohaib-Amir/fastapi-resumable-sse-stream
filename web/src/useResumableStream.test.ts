import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { useResumableStream } from "./useResumableStream";

// Stands in for the browser's EventSource; each test plays the server's side.
class FakeEventSource {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSED = 2;
  static latest: FakeEventSource;

  readyState = FakeEventSource.CONNECTING;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  private listeners = new Map<string, (event: MessageEvent) => void>();

  constructor(readonly url: string) {
    FakeEventSource.latest = this;
  }
  addEventListener(type: string, listener: (event: MessageEvent) => void) {
    this.listeners.set(type, listener);
  }
  close() {
    this.readyState = FakeEventSource.CLOSED;
  }
  open() {
    this.readyState = FakeEventSource.OPEN;
    act(() => this.onopen?.());
  }
  emit(type: string, data: unknown, id = "") {
    const event = new MessageEvent(type, { data: JSON.stringify(data), lastEventId: id });
    act(() => this.listeners.get(type)?.(event));
  }
  /** Connection lost. `retrying` is what a browser does unless the server returned an error. */
  drop(retrying = true) {
    this.readyState = retrying ? FakeEventSource.CONNECTING : FakeEventSource.CLOSED;
    act(() => this.onerror?.());
  }
}

const TOKENS = ["(Simulated)", " tokens", " for", " the", " hook", " tests."];
const FULL_TEXT = TOKENS.join("");

function sendTokens(source: FakeEventSource, from: number, to = TOKENS.length) {
  for (let id = from; id < to; id++) source.emit("token", TOKENS[id], String(id));
}

function start() {
  const { result } = renderHook(() => useResumableStream("/responses/r1/events"));
  const source = FakeEventSource.latest;
  source.open();
  return { result, source };
}

beforeEach(() => vi.stubGlobal("EventSource", FakeEventSource));
afterEach(() => vi.unstubAllGlobals());

test("builds the text from token events and closes on done", () => {
  const { result, source } = start();
  sendTokens(source, 0);
  source.emit("done", TOKENS.length);
  expect(result.current.text).toBe(FULL_TEXT);
  expect(result.current.status).toBe("done");
  expect(source.readyState).toBe(FakeEventSource.CLOSED);
});

test("skips an event delivered twice with the same id", () => {
  const { result, source } = start();
  sendTokens(source, 0, 3);
  source.emit("token", TOKENS[2], "2");
  sendTokens(source, 3);
  expect(result.current.text).toBe(FULL_TEXT);
  expect(result.current.duplicatesSkipped).toBe(1);
});

test("connection cut mid-stream: replayed events are applied once", () => {
  const { result, source } = start();
  sendTokens(source, 0, 4);
  source.drop();
  expect(result.current.status).toBe("reconnecting");

  source.open(); // the browser reconnected; this server replays from an older id
  sendTokens(source, 1);
  source.emit("done", TOKENS.length);

  expect(result.current.text).toBe(FULL_TEXT);
  expect(result.current).toMatchObject({ status: "done", lastId: 5, resumedAfter: [3], duplicatesSkipped: 3 });
});

test("reports failed when the browser stops retrying", () => {
  const { result, source } = start();
  sendTokens(source, 0, 2);
  source.drop(false); // e.g. a 404 after the server's log expired
  expect(result.current.status).toBe("failed");
  expect(result.current.text).toBe(TOKENS[0] + TOKENS[1]);
});
