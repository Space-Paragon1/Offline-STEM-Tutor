import { useState } from "react";
import { ApiError, getTrace, type Trace, type TraceSpan } from "../api";
import { formatLatency } from "../lib/format";

const STEP_NAMES: Record<string, string> = {
  tools: "Looked for an exact tool",
  retrieve: "Searched your library",
  "llm.generate": "Wrote the answer",
};

const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
const text = (value: unknown): string => (value == null ? "" : String(value));

function outcome(span: TraceSpan): string {
  const a = span.attributes;
  if (span.name === "tools") {
    const chosen = text(a.chosen);
    return chosen.startsWith("tool:") ? `used ${chosen.slice(5)}` : "none fits";
  }
  if (span.name === "retrieve") {
    const n = list(a.sources).length;
    return n === 0 ? "nothing relevant" : `${n} passage${n === 1 ? "" : "s"}`;
  }
  const parts = [text(a["gen_ai.request.model"])];
  if (a.tokens_per_second != null) parts.push(`${text(a.tokens_per_second)} tokens/s`);
  if (typeof a.time_to_first_token_ms === "number") {
    parts.push(`first word after ${formatLatency(a.time_to_first_token_ms)}`);
  }
  if (a.error != null) parts.push(`failed: ${text(a.error)}`);
  return parts.filter(Boolean).join(" · ");
}

function Steps({ trace }: { trace: Trace }) {
  const found = trace.spans.find((s) => s.name === "retrieve")?.attributes;
  const generated = trace.spans.find((s) => s.name === "llm.generate")?.attributes;
  const texts = list(found?.texts);
  const foundBy = list(found?.found_by);

  return (
    <>
      {trace.spans.length > 0 ? (
        <ol className="traceSteps">
          {trace.spans.map((s) => (
            <li key={`${s.name}-${s.start_ms}`}>
              <span>
                <strong>{STEP_NAMES[s.name] ?? s.name}</strong>: {outcome(s)}
              </span>
              <span className="traceTime">{formatLatency(s.duration_ms)}</span>
            </li>
          ))}
        </ol>
      ) : (
        <p>Answered by a safety rule, before any tool or model was used.</p>
      )}

      {texts.length > 0 ? (
        <details>
          <summary>Passages found</summary>
          <ol>
            {texts.map((passage, i) => (
              <li key={i}>
                {text(list(found?.sources)[i])}{" "}
                <span className="traceTime">
                  score {text(list(found?.scores)[i])}, found by {text(foundBy[i])}
                </span>
                <p className="tracePassage">{text(passage)}</p>
              </li>
            ))}
          </ol>
        </details>
      ) : null}

      {generated?.prompt ? (
        <details>
          <summary>Exact prompt ({text(generated.prompt_version)})</summary>
          <pre className="tracePrompt" tabIndex={0} aria-label="Prompt sent to the model">
            {text(generated.prompt)}
          </pre>
        </details>
      ) : null}

      <p className="traceNote">Kept in memory on this computer until the backend stops.</p>
    </>
  );
}

/** What happened behind one answer. Fetched when first opened. */
export function TracePanel({ traceId }: { traceId: string }) {
  const [trace, setTrace] = useState<Trace | null>(null);
  const [error, setError] = useState("");

  async function load() {
    setError("");
    try {
      setTrace(await getTrace(traceId));
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 404
          ? "These details are no longer kept."
          : "Couldn't load the details.",
      );
    }
  }

  return (
    <details
      className="citations trace"
      onToggle={(e) => {
        if (e.target === e.currentTarget && e.currentTarget.open && !trace) void load();
      }}
    >
      <summary>How this was answered</summary>
      {trace ? <Steps trace={trace} /> : <p role="status">{error || "Loading…"}</p>}
    </details>
  );
}
