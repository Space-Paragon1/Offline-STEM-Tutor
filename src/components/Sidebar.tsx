import { FormEvent, useState } from "react";
import { Conversation, conversationExportUrl, IS_DESKTOP } from "../api";
import { SUBJECT_SHORT_NAMES } from "../lib/subjects";
import type { View } from "../types";

const VIEWS: { id: View; label: string; icon: string }[] = [
  { id: "chat", label: "Chat", icon: "💬" },
  { id: "practice", label: "Practice", icon: "✎" },
  { id: "progress", label: "Progress", icon: "▤" },
];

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
  view: View;
  /** On narrow screens the sidebar is a drawer; this says whether it is showing. */
  open: boolean;
  onView: (view: View) => void;
  conversations: Conversation[];
  activeId: string | null;
  disabled: boolean;
  onNew: () => void;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
  onRename: (id: string, title: string) => void;
  onOpenLibrary: () => void;
  /** Missing in classroom mode, where the teacher chooses the model. */
  onOpenModels?: () => void;
  documentCount: number;
  classroom?: boolean;
  /** Only in the desktop app, which can update itself. */
  onOpenUpdates?: () => void;
  newVersion?: string;
};

const TITLE_MAX = 200;

/** Edits a chat's title in place: Enter or clicking away saves, Escape cancels. */
function RenameForm(props: {
  title: string;
  onSave: (title: string) => void;
  onCancel: () => void;
}) {
  const [title, setTitle] = useState(props.title);

  function save(e?: FormEvent) {
    e?.preventDefault();
    const next = title.trim();
    if (next && next !== props.title) props.onSave(next);
    else props.onCancel();
  }

  return (
    <form className="convRename" onSubmit={save}>
      <input
        className="input"
        value={title}
        maxLength={TITLE_MAX}
        aria-label="Chat title"
        autoFocus
        onFocus={(e) => e.target.select()}
        onChange={(e) => setTitle(e.target.value)}
        onBlur={() => save()}
        onKeyDown={(e) => {
          if (e.key !== "Escape") return;
          e.stopPropagation();
          props.onCancel();
        }}
      />
    </form>
  );
}

export function Sidebar(props: Props) {
  const { conversations, activeId, disabled, view } = props;
  const [renaming, setRenaming] = useState<string | null>(null);
  return (
    <aside id="sidebar" className={`sidebar ${props.open ? "open" : ""}`} aria-label="Sidebar">
      <div className="brand">
        <span className="brandMark" aria-hidden>
          ∑
        </span>
        <span>STEM Tutor</span>
      </div>

      <nav className="viewNav" aria-label="Sections">
        {VIEWS.map((v) => (
          <button
            key={v.id}
            className={view === v.id ? "on" : ""}
            aria-current={view === v.id ? "page" : undefined}
            onClick={() => props.onView(v.id)}
            disabled={disabled && v.id !== view}
          >
            <span aria-hidden>{v.icon}</span> {v.label}
          </button>
        ))}
      </nav>

      <button className="button primary block" onClick={props.onNew} disabled={disabled}>
        New chat <kbd>Ctrl K</kbd>
      </button>

      <nav className="convList" aria-label="Saved chats">
        {conversations.length === 0 ? (
          <p className="muted small">No saved chats yet.</p>
        ) : (
          conversations.map((c) =>
            c.id === renaming ? (
              <RenameForm
                key={c.id}
                title={c.title}
                onCancel={() => setRenaming(null)}
                onSave={(title) => {
                  setRenaming(null);
                  props.onRename(c.id, title);
                }}
              />
            ) : (
              <div
                key={c.id}
                className={`convItem ${c.id === activeId && view === "chat" ? "active" : ""}`}
              >
                <button
                  className="convSelect"
                  onClick={() => props.onSelect(c.id)}
                  disabled={disabled}
                  aria-current={c.id === activeId ? "true" : undefined}
                >
                  <span className="convTitle">{c.title}</span>
                  <span className="convMeta">
                    {SUBJECT_SHORT_NAMES[c.subject]} · {relativeTime(c.updated_at)}
                  </span>
                </button>
                <div className="convActions">
                  <button
                    className="iconButton"
                    onClick={() => setRenaming(c.id)}
                    disabled={disabled}
                    aria-label={`Rename "${c.title}"`}
                    title="Rename"
                  >
                    ✎
                  </button>
                  <a
                    className="iconButton"
                    href={conversationExportUrl(c.id)}
                    // The desktop window can't download, so the browser does it.
                    target={IS_DESKTOP ? "_blank" : undefined}
                    rel="noreferrer"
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
            ),
          )
        )}
      </nav>

      <div className="sidebarFoot">
        <button className="button block" onClick={props.onOpenLibrary}>
          Library <span className="countBadge">{props.documentCount}</span>
        </button>
        {props.onOpenModels ? (
          <button className="button block" onClick={props.onOpenModels}>
            Models
          </button>
        ) : null}
        {props.classroom ? (
          <button
            className="button block"
            aria-current={view === "teacher" ? "page" : undefined}
            onClick={() => props.onView("teacher")}
            disabled={disabled}
          >
            Teacher
          </button>
        ) : null}
        {props.onOpenUpdates ? (
          <button
            className={`button block wide ${props.newVersion ? "primary" : ""}`}
            onClick={props.onOpenUpdates}
          >
            {props.newVersion ? `Update to ${props.newVersion}` : "Updates"}
          </button>
        ) : null}
      </div>
    </aside>
  );
}
