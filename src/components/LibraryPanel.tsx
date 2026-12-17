import { DragEvent, useEffect, useRef, useState } from "react";
import {
  deleteDocument,
  DocumentInfo,
  documentUrl,
  listDocuments,
  uploadDocuments,
} from "../api";

const ACCEPT = ".pdf,.md,.txt";

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

type Props = { onClose: () => void; onChanged: () => void };

/** Manage the documents the tutor searches: upload, open, remove. */
export function LibraryPanel({ onClose, onChanged }: Props) {
  const [docs, setDocs] = useState<DocumentInfo[] | null>(null);
  const [busy, setBusy] = useState<string>("");
  const [error, setError] = useState("");
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    listDocuments()
      .then(setDocs)
      .catch((e: Error) => setError(e.message));
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  async function run(label: string, action: () => Promise<{ documents: DocumentInfo[] }>) {
    setBusy(label);
    setError("");
    try {
      setDocs((await action()).documents);
      onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
    }
  }

  function upload(files: FileList | null) {
    const list = files ? Array.from(files) : [];
    if (list.length) void run(`Indexing ${list.length} file(s)…`, () => uploadDocuments(list));
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    upload(e.dataTransfer.files);
  }

  return (
    <div className="overlay" role="presentation" onClick={onClose}>
      <section
        className="dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="library-title"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="dialogHeader">
          <h2 id="library-title">Library</h2>
          <button className="iconButton" onClick={onClose} aria-label="Close library">
            ×
          </button>
        </header>
        <p className="muted small">
          The tutor searches these files and cites them in its answers. PDF, Markdown and text.
        </p>

        <div
          className={`dropzone ${dragging ? "dragging" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
        >
          <p>Drop files here or</p>
          <button className="button" onClick={() => input.current?.click()} disabled={!!busy}>
            Choose files
          </button>
          <input
            ref={input}
            type="file"
            accept={ACCEPT}
            multiple
            hidden
            data-testid="library-file-input"
            onChange={(e) => {
              upload(e.target.files);
              e.target.value = "";
            }}
          />
        </div>

        {busy ? <p className="status">{busy}</p> : null}
        {error ? <p className="error">{error}</p> : null}

        {docs === null ? (
          <p className="muted">Loading…</p>
        ) : docs.length === 0 ? (
          <p className="muted">No documents yet. Add your textbook chapters or notes.</p>
        ) : (
          <ul className="docList">
            {docs.map((d) => (
              <li key={d.name}>
                <span className={`docKind ${d.kind}`}>{d.kind}</span>
                <a href={documentUrl(d.name)} target="_blank" rel="noreferrer" className="docName">
                  {d.name}
                </a>
                <span className="muted small">
                  {formatSize(d.size_bytes)} · {d.chunks} chunk{d.chunks === 1 ? "" : "s"}
                </span>
                <button
                  className="iconButton danger"
                  aria-label={`Remove ${d.name}`}
                  disabled={!!busy}
                  onClick={() => {
                    if (window.confirm(`Remove ${d.name} from the library? The file is deleted.`))
                      void run("Re-indexing…", () => deleteDocument(d.name));
                  }}
                >
                  ×
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
