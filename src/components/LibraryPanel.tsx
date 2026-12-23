import { DragEvent, useEffect, useRef, useState } from "react";
import {
  deleteDocument,
  DocumentInfo,
  documentUrl,
  getIndexProgress,
  IndexProgress,
  listDocuments,
  setDocumentEnabled,
  uploadDocuments,
} from "../api";
import { useDialog } from "../hooks/useDialog";
import { formatSize } from "../lib/format";

const ACCEPT = ".pdf,.md,.txt";

function describe(p: IndexProgress): string {
  if (p.stage === "embedding") return `Preparing search: ${p.done} of ${p.total} passages`;
  return `Reading ${p.current} (${p.done + 1} of ${p.total})`;
}

type Props = {
  onClose: () => void;
  onChanged: () => void;
  /** Classroom mode: students can open documents, and the teacher manages them. */
  readOnly?: boolean;
};

/** Manage the documents the tutor searches: upload, open, remove. */
export function LibraryPanel({ onClose, onChanged, readOnly = false }: Props) {
  const [docs, setDocs] = useState<DocumentInfo[] | null>(null);
  const [busy, setBusy] = useState<string>("");
  const [error, setError] = useState("");
  const [progress, setProgress] = useState<IndexProgress | null>(null);
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const ref = useDialog(onClose);

  useEffect(() => {
    listDocuments()
      .then(setDocs)
      .catch((e: Error) => setError(e.message));
  }, []);

  // While files are being indexed, show how far it has got.
  const working = busy !== "";
  useEffect(() => {
    if (!working) return;
    let cancelled = false;
    const timer = window.setInterval(() => {
      getIndexProgress()
        .then((p) => !cancelled && setProgress(p.active ? p : null))
        .catch(() => undefined);
    }, 400);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [working]);

  async function toggle(doc: DocumentInfo) {
    setError("");
    try {
      const updated = await setDocumentEnabled(doc.name, !doc.enabled);
      setDocs((prev) => prev?.map((d) => (d.name === doc.name ? updated : d)) ?? null);
    } catch (e) {
      setError((e as Error).message);
    }
  }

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
      setProgress(null);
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
        ref={ref}
        tabIndex={-1}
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
          The tutor searches these files and cites them in its answers. PDF, Markdown and text.{" "}
          {readOnly
            ? "Your teacher chooses the files."
            : "Untick a file to leave it out without deleting it."}
        </p>

        {readOnly ? null : (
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
        )}

        <div role="status" className="small">
          {busy ? <p>{progress ? describe(progress) : busy}</p> : null}
        </div>
        {busy ? (
          <progress
            aria-label="Indexing progress"
            value={progress && progress.total > 0 ? progress.done / progress.total : undefined}
          />
        ) : null}
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : null}

        {docs === null ? (
          <p className="muted">Loading…</p>
        ) : docs.length === 0 ? (
          <p className="muted">No documents yet. Add your textbook chapters or notes.</p>
        ) : (
          <ul className="docList">
            {docs.map((d) => (
              <li key={d.name} className={d.enabled ? "" : "off"}>
                <input
                  type="checkbox"
                  checked={d.enabled}
                  disabled={readOnly}
                  onChange={() => void toggle(d)}
                  aria-label={`Search ${d.name}`}
                />
                <span className={`docKind ${d.kind}`}>{d.kind}</span>
                <a href={documentUrl(d.name)} target="_blank" rel="noreferrer" className="docName">
                  {d.name}
                </a>
                <span className="muted small">
                  {formatSize(d.size_bytes)} · {d.chunks} chunk{d.chunks === 1 ? "" : "s"}
                </span>
                {d.origin === "pack" ? (
                  <span className="muted small">from pack</span>
                ) : readOnly ? null : (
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
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
