import { useCallback, useEffect, useState } from "react";
import {
  activateModel,
  cancelModelDownload,
  deleteModel,
  downloadModel,
  getModels,
  ModelInfo,
  ModelsOverview,
} from "../api";
import { useDialog } from "../hooks/useDialog";
import { formatSize } from "../lib/format";

type Props = {
  /** First run: explain what a model is for, and offer to skip. */
  setup: boolean;
  onClose: () => void;
  /** The active model changed, so health should be fetched again. */
  onChanged: () => void;
};

const POLL_MS = 700;

/** Download, switch and delete local models. Doubles as the first-run setup. */
export function ModelsPanel({ setup, onClose, onChanged }: Props) {
  const [overview, setOverview] = useState<ModelsOverview | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const ref = useDialog(onClose);

  useEffect(() => {
    getModels()
      .then(setOverview)
      .catch((e: Error) => setError(e.message));
  }, []);

  const download = overview?.download ?? null;
  const running = download?.status === "downloading" || download?.status === "verifying";

  useEffect(() => {
    if (!running) return;
    let cancelled = false;
    const timer = window.setInterval(() => {
      getModels()
        .then((next) => {
          if (cancelled) return;
          setOverview(next);
          if (next.download?.status === "done") onChanged();
        })
        .catch(() => undefined); // the next poll tries again
    }, POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [running, onChanged]);

  const run = useCallback(
    async (action: () => Promise<ModelsOverview>) => {
      setBusy(true);
      setError("");
      try {
        setOverview(await action());
        onChanged();
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setBusy(false);
      }
    },
    [onChanged],
  );

  function remove(m: ModelInfo) {
    const size = formatSize(m.size_bytes);
    if (window.confirm(`Delete ${m.name} (${size}) from this computer?`))
      void run(() => deleteModel(m.filename));
  }

  const percent = download
    ? Math.floor((100 * download.received_bytes) / Math.max(1, download.total_bytes))
    : 0;
  const downloading = overview?.models.find((m) => m.id && m.id === download?.model_id);
  const ready = overview?.models.some((m) => m.active) ?? false;

  return (
    <div className="overlay" role="presentation" onClick={onClose}>
      <section
        ref={ref}
        tabIndex={-1}
        className="dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="models-title"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="dialogHeader">
          <h2 id="models-title">{setup ? "Set up your tutor" : "Models"}</h2>
          <button className="iconButton" onClick={onClose} aria-label="Close models">
            ×
          </button>
        </header>
        <p className="muted small">
          {setup
            ? "The tutor needs a language model for explanations, hints and written questions. " +
              "You download it once, and after that everything runs on this computer. Exact " +
              "tools and practice work without one."
            : "Language models run on this computer. Bigger ones explain better but need more memory."}
          {overview?.ram_gb
            ? ` This computer has ${Math.round(overview.ram_gb)} GB of memory.`
            : ""}
        </p>

        {overview && !overview.runtime_installed ? (
          <p className="notice">
            The model runtime isn&apos;t installed yet. In the <code>backend</code> folder, run{" "}
            <code>pip install &quot;stem-tutor[llm]&quot;</code> and restart the backend.
          </p>
        ) : null}
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : null}

        {download && downloading && running ? (
          <div className="downloadBox">
            <p id="download-label">
              {download.status === "verifying" ? "Checking" : "Downloading"} {downloading.name}
            </p>
            <progress aria-labelledby="download-label" value={percent} max={100} />
            <div className="downloadFoot">
              <span className="muted small">
                {download.status === "verifying"
                  ? "Making sure the file arrived intact…"
                  : `${formatSize(download.received_bytes)} of ${formatSize(download.total_bytes)} (${percent}%)`}
              </span>
              <button
                className="button small"
                onClick={() => void run(cancelModelDownload)}
                disabled={busy}
              >
                Pause
              </button>
            </div>
          </div>
        ) : null}
        <div role="status" className="small">
          {download?.status === "done" && downloading ? (
            <p>
              ✓ {downloading.name} is installed{downloading.active ? " and in use" : ""}.
            </p>
          ) : null}
        </div>
        {download?.status === "failed" ? (
          <p className="error" role="alert">
            {download.error}
          </p>
        ) : null}

        {overview === null ? (
          error ? null : (
            <p className="muted">Loading…</p>
          )
        ) : overview.models.length === 0 ? (
          <p className="muted">
            {overview.can_switch
              ? "No models found. Is Ollama running?"
              : `The "${overview.provider}" provider has no models to manage.`}
          </p>
        ) : (
          <ul className="modelList">
            {overview.models.map((m) => (
              <li key={m.filename}>
                <div className="modelInfo">
                  <h3>
                    {m.name}
                    {m.recommended ? (
                      <span className="statusPill mastered">Recommended</span>
                    ) : null}
                    {m.active ? <span className="statusPill learning">In use</span> : null}
                  </h3>
                  {m.description ? <p className="muted small">{m.description}</p> : null}
                  <p className="muted small">
                    {[
                      m.size_bytes ? formatSize(m.size_bytes) : null,
                      m.min_ram_gb ? `${m.min_ram_gb} GB memory` : null,
                      m.license ? `${m.license} licence` : null,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                </div>
                <div className="modelActions">
                  {!m.installed && m.id ? (
                    <button
                      className={`button ${m.recommended && !ready ? "primary" : ""}`}
                      disabled={busy || running}
                      aria-label={`${m.partial_bytes ? "Continue downloading" : "Download"} ${m.name}`}
                      onClick={() => void run(() => downloadModel(m.id!))}
                    >
                      {m.partial_bytes ? "Continue" : "Download"}
                    </button>
                  ) : null}
                  {m.installed && !m.active && overview.can_switch ? (
                    <button
                      className="button"
                      disabled={busy}
                      aria-label={`Use ${m.name}`}
                      onClick={() => void run(() => activateModel(m.filename))}
                    >
                      Use
                    </button>
                  ) : null}
                  {m.installed && !m.active && overview.can_download ? (
                    <button
                      className="iconButton danger"
                      disabled={busy}
                      aria-label={`Delete ${m.name}`}
                      onClick={() => remove(m)}
                    >
                      ×
                    </button>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        )}
        {overview?.can_download ? (
          <p className="muted small">
            Models come from Hugging Face and are checked against their published checksum. To use
            your own, put a GGUF file in <code className="path">{overview.models_dir}</code>.
          </p>
        ) : null}
        {setup ? (
          <div className="actions">
            <button className="button" onClick={onClose}>
              {ready ? "Start learning" : running ? "Continue in the background" : "Skip for now"}
            </button>
          </div>
        ) : null}
      </section>
    </div>
  );
}
