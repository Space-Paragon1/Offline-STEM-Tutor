import { useContext, useId, useState, type ReactNode } from "react";
import { runPython, type RunResult } from "../api";
import { CodeRunnerContext, hastText, languageOf, RUNNABLE, type HastNode } from "../lib/code";
import { formatLatency } from "../lib/format";

/** Hints mark code with backticks, as in Markdown; show those parts as code. */
function withInlineCode(text: string): ReactNode[] {
  return text.split(/`([^`]+)`/).map((part, i) => (i % 2 ? <code key={i}>{part}</code> : part));
}

function statusLine(result: RunResult): string {
  switch (result.status) {
    case "ok":
      return `Ran in ${formatLatency(result.duration_ms)}`;
    case "timeout":
      return "Stopped: it ran too long";
    case "output_limit":
      return "Stopped: too much output";
    default:
      return result.error?.line
        ? `${result.error.type} on line ${result.error.line}`
        : `Exited with code ${result.exit_code}`;
  }
}

function RunOutput({ result }: { result: RunResult }) {
  const failed = result.status !== "ok";
  return (
    <div className={`runOutput ${failed ? "failed" : ""}`}>
      <p className="runStatus">{statusLine(result)}</p>
      {result.stdout ? <pre className="runStream">{result.stdout}</pre> : null}
      {failed && result.stderr ? (
        <pre className="runStream stderr">{result.stderr.trimEnd()}</pre>
      ) : null}
      {!result.stdout && !result.stderr && !failed ? (
        <p className="muted">No output. Use print() to show values.</p>
      ) : null}
      {result.truncated ? <p className="muted">Output was cut short.</p> : null}
      {result.explanation ? <p className="runHint">{withInlineCode(result.explanation)}</p> : null}
    </div>
  );
}

type Props = { node?: HastNode; children?: ReactNode };

/** A fenced code block. Python blocks can be edited and run when the backend allows it. */
export function CodeBlock({ node, children }: Props) {
  const canRun = useContext(CodeRunnerContext);
  const original = hastText(node).replace(/\n$/, "");
  const language = languageOf(node);
  const runnable = canRun && language !== null && RUNNABLE.has(language);

  // Only the student's edits are state: while an answer streams in, `original`
  // keeps growing, and the block must keep showing it.
  const [edited, setEdited] = useState<string | null>(null);
  const code = edited ?? original;
  const setCode = (value: string) => setEdited(value === original ? null : value);
  const [editing, setEditing] = useState(false);
  const [stdin, setStdin] = useState("");
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<RunResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const inputId = useId();

  async function run() {
    setRunning(true);
    setError(null);
    try {
      setResult(await runPython(code, stdin));
    } catch (e) {
      setResult(null);
      setError(e instanceof Error ? e.message : "Couldn't run the code.");
    } finally {
      setRunning(false);
    }
  }

  async function copy() {
    await navigator.clipboard?.writeText(code);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  }

  const changed = edited !== null;
  const wantsInput = runnable && /\binput\s*\(/.test(code);

  return (
    <div className="codeBlock">
      <div className="codeToolbar">
        <span className="codeLang">{language ?? "code"}</span>
        <span className="spacer" />
        <button className="iconButton small" onClick={() => void copy()}>
          {copied ? "Copied" : "Copy"}
        </button>
        {runnable ? (
          <>
            {editing && changed ? (
              <button className="iconButton small" onClick={() => setEdited(null)}>
                Reset
              </button>
            ) : null}
            <button
              className="iconButton small"
              onClick={() => setEditing((v) => !v)}
              aria-pressed={editing}
            >
              {editing ? "Done" : "Edit"}
            </button>
            <button
              className="button primary small"
              onClick={() => void run()}
              disabled={running || !code.trim()}
            >
              {running ? "Running…" : "▶ Run"}
            </button>
          </>
        ) : null}
      </div>
      {editing ? (
        <textarea
          className="codeEditor"
          aria-label="Code"
          value={code}
          spellCheck={false}
          rows={Math.min(Math.max(code.split("\n").length + 1, 4), 24)}
          onChange={(e) => setCode(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
              e.preventDefault();
              void run();
            }
            if (e.key === "Tab" && !e.shiftKey) {
              e.preventDefault();
              const el = e.currentTarget;
              const { selectionStart: a, selectionEnd: b } = el;
              setCode(code.slice(0, a) + "    " + code.slice(b));
              window.requestAnimationFrame(() => el.setSelectionRange(a + 4, a + 4));
            }
          }}
        />
      ) : changed ? (
        <pre>
          <code>{code}</code>
        </pre>
      ) : (
        <pre>{children}</pre>
      )}
      {wantsInput ? (
        <div className="codeInput">
          <label htmlFor={inputId}>Input for input(), one value per line</label>
          <textarea
            id={inputId}
            className="codeEditor"
            rows={2}
            value={stdin}
            spellCheck={false}
            onChange={(e) => setStdin(e.target.value)}
          />
        </div>
      ) : null}
      <div aria-live="polite">
        {result ? <RunOutput result={result} /> : null}
        {error ? <p className="runOutput failed">{error}</p> : null}
      </div>
    </div>
  );
}
