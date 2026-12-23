import { memo, useState } from "react";
import { documentUrl } from "../api";
import type { ChatMessage } from "../types";
import { sourceName } from "../lib/citations";
import { formatLatency, routeLabel } from "../lib/format";
import { Markdown } from "./Markdown";
import { TracePanel } from "./TracePanel";

// Memoised: while an answer streams, only the message being written re-renders.
export const MessageBubble = memo(function MessageBubble({ message }: { message: ChatMessage }) {
  const [copied, setCopied] = useState(false);
  const isUser = message.role === "user";
  const route = message.route ?? undefined;

  async function copy() {
    await navigator.clipboard?.writeText(message.content);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  }

  return (
    <article
      className={`msg ${isUser ? "msgUser" : "msgAssistant"}`}
      aria-busy={message.streaming || undefined}
    >
      <header className="msgHeader">
        <span className="msgRole">{isUser ? "You" : "Tutor"}</span>
        {isUser && message.subject ? <span className="pill">{message.subject}</span> : null}
        {!isUser && route && !message.streaming ? (
          <span className={`routeBadge ${route.startsWith("tool:") ? "tool" : ""}`}>
            {routeLabel(route)}
            {typeof message.latencyMs === "number" && message.latencyMs > 0
              ? ` · ${formatLatency(message.latencyMs)}`
              : null}
          </span>
        ) : null}
        {!isUser && !message.streaming && message.content ? (
          <button className="iconButton msgCopy" onClick={copy} aria-label="Copy answer">
            {copied ? "Copied" : "Copy"}
          </button>
        ) : null}
      </header>

      <div className="msgBody">
        {isUser ? (
          <p className="userText">{message.content}</p>
        ) : message.content ? (
          <Markdown citations={message.citations}>{message.content}</Markdown>
        ) : message.streaming ? (
          <p className="thinking">Thinking…</p>
        ) : null}
        {message.streaming && message.content ? <span className="caret" aria-hidden /> : null}
      </div>

      {!isUser && message.citations && message.citations.length > 0 ? (
        <details className="citations">
          <summary>
            {message.citations.length} source{message.citations.length > 1 ? "s" : ""}
          </summary>
          <ol>
            {message.citations.map((c) => (
              <li key={c.chunk_id}>
                <a href={documentUrl(c.source, c.page)} target="_blank" rel="noreferrer">
                  {sourceName(c)}
                </a>
                <p className="citationSnippet">{c.snippet}</p>
              </li>
            ))}
          </ol>
        </details>
      ) : null}
      {!isUser && message.traceId ? <TracePanel traceId={message.traceId} /> : null}
    </article>
  );
});
