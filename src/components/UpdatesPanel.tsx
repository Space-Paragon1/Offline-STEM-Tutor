import { useDialog } from "../hooks/useDialog";
import type { Updates } from "../hooks/useUpdates";
import { RELEASES_URL } from "../lib/updates";

type Props = { updates: Updates; version?: string; onClose: () => void };

export function UpdatesPanel({ updates, version, onClose }: Props) {
  const ref = useDialog(onClose);
  const { status } = updates;
  const busy = status.name === "checking" || status.name === "installing";

  return (
    <div className="overlay" role="presentation" onClick={onClose}>
      <section
        ref={ref}
        tabIndex={-1}
        className="dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="updates-title"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="dialogHeader">
          <h2 id="updates-title">Updates</h2>
          <button className="iconButton" onClick={onClose} aria-label="Close updates">
            ×
          </button>
        </header>
        <p className="muted small">
          {version ? `You have version ${version}. ` : ""}
          Updates come from GitHub, and nothing about you or your work is sent. Your chats, progress
          and models stay as they are.
        </p>

        <div role="status">
          {status.name === "checking" ? <p>Looking for a new version…</p> : null}
          {status.name === "current" ? <p>✓ You have the newest version.</p> : null}
          {status.name === "available" ? (
            <p>Version {status.version} is ready to install.</p>
          ) : null}
        </div>
        {status.name === "installing" ? (
          <div className="downloadBox">
            <p id="update-label">
              {status.percent < 100
                ? `Downloading version ${status.version}: ${status.percent}%`
                : "Installing. The app closes and opens again by itself…"}
            </p>
            <progress aria-labelledby="update-label" value={status.percent} max={100} />
          </div>
        ) : null}
        {status.name === "failed" ? (
          <p className="error" role="alert">
            {status.message} You can also get the installer from the{" "}
            <a href={RELEASES_URL} target="_blank" rel="noreferrer">
              releases page
            </a>
            .
          </p>
        ) : null}

        <div className="nextSteps">
          {status.name === "available" ? (
            <>
              <button
                className="button primary"
                onClick={() => void updates.install(status.version)}
              >
                Install and restart
              </button>
              <a
                className="button"
                href={`${RELEASES_URL}/tag/v${status.version}`}
                target="_blank"
                rel="noreferrer"
              >
                What&apos;s new
              </a>
            </>
          ) : (
            <button className="button" onClick={() => void updates.check()} disabled={busy}>
              Look for updates
            </button>
          )}
        </div>
        <label className="updatesAutomatic">
          <input
            type="checkbox"
            checked={updates.automatic}
            onChange={(e) => updates.changeAutomatic(e.target.checked)}
          />
          Look for updates when the app starts
        </label>
      </section>
    </div>
  );
}
