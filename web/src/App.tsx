import { useState } from "react";
import { useResumableStream } from "./useResumableStream";

export function App() {
  const [prompt, setPrompt] = useState("What happens when the connection drops?");
  const [responseId, setResponseId] = useState<string | null>(null);
  const stream = useResumableStream(responseId ? `/responses/${responseId}/events` : null);

  async function start() {
    const response = await fetch("/responses", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt }),
    });
    setResponseId(((await response.json()) as { id: string }).id);
  }

  async function drop() {
    await fetch(`/responses/${responseId}/disconnect`, { method: "POST" });
  }

  return (
    <main style={{ maxWidth: 680, margin: "2rem auto", fontFamily: "system-ui, sans-serif" }}>
      <h1>Resumable SSE stream</h1>
      <p>Answers come from a simulated model on the server. No model is called.</p>
      <input value={prompt} onChange={(e) => setPrompt(e.target.value)} style={{ width: "100%" }} />
      <p>
        <button onClick={start}>Start</button>{" "}
        <button onClick={drop} disabled={stream.status !== "streaming"}>
          Drop connection
        </button>
      </p>
      <p>
        Status: <b>{stream.status}</b> · last id: {stream.lastId} · duplicates skipped:{" "}
        {stream.duplicatesSkipped}
      </p>
      <ul>
        {stream.resumedAfter.map((id, i) => (
          <li key={i}>Reconnected and resumed after id {id}</li>
        ))}
      </ul>
      <p style={{ whiteSpace: "pre-wrap", lineHeight: 1.5 }}>{stream.text}</p>
    </main>
  );
}
