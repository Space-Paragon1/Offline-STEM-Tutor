import { Conversation, conversationExportUrl } from "../api";

function relativeTime(iso: string, now = Date.now()): string {
  const minutes = Math.round((now - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  return days === 1 ? "yesterday" : `${days} days ago`;
}

type Props = {
  conversations: Conversation[];
  activeId: string | null;
  disabled: boolean;
  onNew: () => void;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
  onOpenLibrary: () => void;
  documentCount: number;
};

export function Sidebar(props: Props) {
  const { conversations, activeId, disabled } = props;
  return (
    <aside className="sidebar" aria-label="Conversations">
      <div className="brand">
        <span className="brandMark" aria-hidden>
          ∑
        </span>
        <span>STEM Tutor</span>
      </div>

      <button className="button primary block" onClick={props.onNew} disabled={disabled}>
        New chat <kbd>Ctrl K</kbd>
      </button>

      <nav className="convList">
        {conversations.length === 0 ? (
          <p className="muted small">No saved chats yet.</p>
        ) : (
          conversations.map((c) => (
            <div key={c.id} className={`convItem ${c.id === activeId ? "active" : ""}`}>
              <button
                className="convSelect"
                onClick={() => props.onSelect(c.id)}
                disabled={disabled}
                aria-current={c.id === activeId ? "true" : undefined}
              >
                <span className="convTitle">{c.title}</span>
                <span className="convMeta">
                  {c.subject === "chem" ? "Chemistry" : "CS"} · {relativeTime(c.updated_at)}
                </span>
              </button>
              <div className="convActions">
                <a
                  className="iconButton"
                  href={conversationExportUrl(c.id)}
                  aria-label={`Export "${c.title}" as Markdown`}
                  title="Export as Markdown"
                >
                  ↓
                </a>
                <button
                  className="iconButton danger"
                  onClick={() => props.onDelete(c.id)}
                  disabled={disabled}
                  aria-label={`Delete "${c.title}"`}
                  title="Delete"
                >
                  ×
                </button>
              </div>
            </div>
          ))
        )}
      </nav>

      <button className="button block" onClick={props.onOpenLibrary}>
        Library <span className="countBadge">{props.documentCount}</span>
      </button>
    </aside>
  );
}
