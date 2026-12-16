import { useEffect, useReducer } from "react";

export type StreamStatus = "idle" | "connecting" | "streaming" | "reconnecting" | "done" | "failed";

export interface StreamState {
  text: string;
  status: StreamStatus;
  /** Highest event id applied so far; -1 before the first token. */
  lastId: number;
  /** The last applied id at each automatic reconnect, i.e. what Last-Event-ID carried. */
  resumedAfter: number[];
  duplicatesSkipped: number;
}

type Action =
  | { type: "reset"; status: StreamStatus }
  | { type: "open" }
  | { type: "token"; id: number; token: string }
  | { type: "error"; closed: boolean }
  | { type: "done" };

const initialState: StreamState = {
  text: "",
  status: "idle",
  lastId: -1,
  resumedAfter: [],
  duplicatesSkipped: 0,
};

function reduce(state: StreamState, action: Action): StreamState {
  switch (action.type) {
    case "reset":
      return { ...initialState, status: action.status };
    case "open":
      // EventSource fires "open" on the first connection and after every automatic reconnect.
      return state.status === "reconnecting"
        ? { ...state, status: "streaming", resumedAfter: [...state.resumedAfter, state.lastId] }
        : { ...state, status: "streaming" };
    case "token":
      // Ids are sequence numbers, so anything at or below lastId has already been applied.
      if (action.id <= state.lastId) {
        return { ...state, duplicatesSkipped: state.duplicatesSkipped + 1 };
      }
      return { ...state, text: state.text + action.token, lastId: action.id };
    case "error":
      // CONNECTING means the browser will retry on its own; CLOSED means it gave up.
      return { ...state, status: action.closed ? "failed" : "reconnecting" };
    case "done":
      return { ...state, status: "done" };
  }
}

/** Streams token events from `url` with the browser's EventSource, applying each id once. */
export function useResumableStream(url: string | null): StreamState {
  const [state, dispatch] = useReducer(reduce, initialState);

  useEffect(() => {
    dispatch({ type: "reset", status: url === null ? "idle" : "connecting" });
    if (url === null) return;
    const source = new EventSource(url);
    source.onopen = () => dispatch({ type: "open" });
    source.onerror = () => dispatch({ type: "error", closed: source.readyState === EventSource.CLOSED });
    source.addEventListener("token", (event) => {
      dispatch({ type: "token", id: Number(event.lastEventId), token: JSON.parse(event.data) as string });
    });
    source.addEventListener("done", () => {
      source.close(); // otherwise EventSource reconnects when the server ends the stream
      dispatch({ type: "done" });
    });
    return () => source.close();
  }, [url]);

  return state;
}
