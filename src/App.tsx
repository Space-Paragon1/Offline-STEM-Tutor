import { useCallback, useEffect, useRef, useState } from "react";
import "./App.css";
import {
  ApiError,
  Conversation,
  createConversation,
  deleteConversation,
  getConversation,
  listConversations,
  Mode,
  streamAsk,
  Subject,
} from "./api";
import { Composer } from "./components/Composer";
import { LibraryPanel } from "./components/LibraryPanel";
import { MessageBubble } from "./components/MessageBubble";
import { PracticeView } from "./components/PracticeView";
import { ProgressView } from "./components/ProgressView";
import { Sidebar } from "./components/Sidebar";
import { statusText, useHealth } from "./hooks/useHealth";
import { useTheme } from "./hooks/useTheme";
import { CodeRunnerContext } from "./lib/code";
import { SUBJECT_NAMES, SUBJECTS } from "./lib/subjects";
import { ChatMessage, fromStored, newKey, View } from "./types";

const EXAMPLES: Record<Subject, string[]> = {
  cs: [
    "Explain recursion with a small Python example",
    "What is the time complexity of quicksort?",
    "Quiz me on linked lists",
  ],
  chem: [
    "What is the molar mass of CuSO4·5H2O?",
    "What is the molarity of 10 g NaCl in 500 mL?",
    "Why is phenol more acidic than ethanol?",
  ],
  math: ["Solve x^2 - 5x + 6 = 0", "What is the derivative of x^2 sin(x)?", "Integrate x e^x"],
};

const MODES: { value: Mode; label: string }[] = [
  { value: "explain", label: "Explain" },
  { value: "socratic", label: "Socratic" },
  { value: "hints", label: "Hints" },
  { value: "quiz", label: "Quiz" },
];

export default function App() {
  const { theme, toggle: toggleTheme } = useTheme();
  const { health, offline, refresh: refreshHealth } = useHealth();

  const [subject, setSubject] = useState<Subject>("cs");
  const [mode, setMode] = useState<Mode>("explain");
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState("");
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [view, setView] = useState<View>("chat");
  // Bumping `nonce` remounts Practice, so "Practise this skill" always starts fresh.
  const [practice, setPractice] = useState({ skill: null as string | null, auto: false, nonce: 0 });

  const abortRef = useRef<AbortController | null>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const endRef = useRef<HTMLDivElement>(null);

  const loadConversations = useCallback(async () => {
    try {
      setConversations(await listConversations());
    } catch {
      // backend offline: the status indicator already says so
    }
  }, []);

  // Load saved chats once the backend answers (and again if it restarts).
  const backendVersion = health?.version;
  useEffect(() => {
    if (!backendVersion) return;
    let cancelled = false;
    listConversations()
      .then((list) => !cancelled && setConversations(list))
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [backendVersion]);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [messages]);

  const newChat = useCallback(() => {
    if (abortRef.current) return;
    setView("chat");
    setActiveId(null);
    setMessages([]);
    setError("");
    composerRef.current?.focus();
  }, []);

  const stop = useCallback(() => abortRef.current?.abort(), []);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        newChat();
      } else if (e.key === "Escape" && !libraryOpen) {
        stop();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [newChat, stop, libraryOpen]);

  async function selectConversation(id: string) {
    if (streaming) return;
    try {
      const conv = await getConversation(id);
      setView("chat");
      setActiveId(conv.id);
      setSubject(conv.subject);
      setMode(conv.mode);
      setMessages(conv.messages.map(fromStored));
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function removeConversation(id: string) {
    const conv = conversations.find((c) => c.id === id);
    if (!window.confirm(`Delete "${conv?.title ?? "this chat"}"? This can't be undone.`)) return;
    try {
      await deleteConversation(id);
      if (id === activeId) newChat();
      await loadConversations();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function send(text = question) {
    const q = text.trim();
    if (!q || streaming) return;
    setQuestion("");
    setError("");

    const botKey = newKey();
    setMessages((prev) => [
      ...prev,
      { key: newKey(), role: "user", content: q, subject },
      { key: botKey, role: "assistant", content: "", streaming: true },
    ]);
    const update = (patch: (m: ChatMessage) => Partial<ChatMessage>) =>
      setMessages((prev) => prev.map((m) => (m.key === botKey ? { ...m, ...patch(m) } : m)));

    const controller = new AbortController();
    abortRef.current = controller;
    setStreaming(true);
    try {
      let conversationId = activeId;
      if (!conversationId) {
        conversationId = (await createConversation(subject, mode)).id;
        setActiveId(conversationId);
      }
      await streamAsk(
        { question: q, subject, mode, conversation_id: conversationId },
        {
          onStart: (e) => update(() => ({ citations: e.citations, route: e.route })),
          onToken: (t) => update((m) => ({ content: m.content + t })),
          onDone: (e) =>
            update(() => ({
              content: e.answer,
              route: e.route,
              latencyMs: e.latency_ms,
              streaming: false,
            })),
        },
        controller.signal,
      );
    } catch (e) {
      if ((e as Error).name === "AbortError") {
        update((m) => ({
          streaming: false,
          route: "stopped",
          content: (m.content ? m.content + "\n\n" : "") + "*(stopped)*",
        }));
      } else {
        setMessages((prev) => prev.filter((m) => m.key !== botKey || m.content));
        update(() => ({ streaming: false }));
        setError(
          e instanceof ApiError
            ? e.message
            : `Couldn't reach the backend. Is it running? (${(e as Error).message})`,
        );
      }
    } finally {
      abortRef.current = null;
      setStreaming(false);
      void loadConversations();
    }
  }

  function openPractice(skill: string | null, auto: boolean) {
    setPractice((p) => ({ skill, auto, nonce: p.nonce + 1 }));
    setView("practice");
  }

  function changeView(next: View) {
    if (next === "practice") openPractice(null, false);
    else setView(next);
  }

  const activeTitle =
    view === "practice"
      ? "Practice"
      : view === "progress"
        ? "Progress"
        : (conversations.find((c) => c.id === activeId)?.title ?? "New chat");
  const dot = offline ? "bad" : health?.llm.ready ? "good" : "warn";

  return (
    <CodeRunnerContext.Provider value={health?.code_runner === true && !offline}>
      <div className="layout">
        <Sidebar
          view={view}
          onView={changeView}
          conversations={conversations}
          activeId={activeId}
          disabled={streaming}
          onNew={newChat}
          onSelect={selectConversation}
          onDelete={removeConversation}
          onOpenLibrary={() => setLibraryOpen(true)}
          documentCount={health?.index.documents ?? 0}
        />

        <main className="main">
          <header className="topbar">
            <div className="topbarTitle">
              <h1>{activeTitle}</h1>
              <span className="status" role="status">
                <span className={`statusDot ${dot}`} aria-hidden />
                {statusText(health, offline)}
              </span>
            </div>
            <div className="controls">
              <div className="segmented" role="radiogroup" aria-label="Subject">
                {SUBJECTS.map((s) => (
                  <button
                    key={s}
                    role="radio"
                    aria-checked={subject === s}
                    className={subject === s ? "on" : ""}
                    onClick={() => setSubject(s)}
                    disabled={streaming}
                  >
                    {SUBJECT_NAMES[s]}
                  </button>
                ))}
              </div>
              {view === "chat" ? (
                <select
                  className="select"
                  value={mode}
                  onChange={(e) => setMode(e.target.value as Mode)}
                  disabled={streaming}
                  aria-label="Mode"
                >
                  {MODES.map((m) => (
                    <option key={m.value} value={m.value}>
                      {m.label}
                    </option>
                  ))}
                </select>
              ) : null}
              <button
                className="iconButton"
                onClick={toggleTheme}
                aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
                title="Toggle theme"
              >
                {theme === "dark" ? "☀" : "☾"}
              </button>
            </div>
          </header>

          {view === "chat" ? (
            <>
              <section className="chat" aria-live="polite">
                <div className="chatInner">
                  {messages.length === 0 ? (
                    <div className="empty">
                      <h2>What are we learning today?</h2>
                      <p className="muted">
                        Exact answers for math, formulas and complexity, cited answers from your own
                        documents, all running on this computer.
                      </p>
                      <div className="examples">
                        {EXAMPLES[subject].map((ex) => (
                          <button key={ex} className="example" onClick={() => void send(ex)}>
                            {ex}
                          </button>
                        ))}
                      </div>
                    </div>
                  ) : (
                    messages.map((m) => <MessageBubble key={m.key} message={m} />)
                  )}
                  <div ref={endRef} />
                </div>
              </section>

              <footer className="footer">
                <div className="footerInner">
                  {error ? (
                    <p className="error" role="alert">
                      {error}
                    </p>
                  ) : null}
                  <Composer
                    ref={composerRef}
                    value={question}
                    onChange={setQuestion}
                    onSend={() => void send()}
                    onStop={stop}
                    streaming={streaming}
                    placeholder={`Ask a ${SUBJECT_NAMES[subject].toLowerCase()} question… (Enter to send, Shift+Enter for a new line)`}
                  />
                </div>
              </footer>
            </>
          ) : (
            <section className="chat">
              <div className="chatInner">
                {view === "practice" ? (
                  <PracticeView
                    key={`${subject}-${practice.nonce}`}
                    subject={subject}
                    initialSkill={practice.skill}
                    autoStart={practice.auto}
                    onShowProgress={() => setView("progress")}
                  />
                ) : (
                  <ProgressView
                    key={subject}
                    subject={subject}
                    onPractice={(s) => openPractice(s, true)}
                  />
                )}
              </div>
            </section>
          )}
        </main>

        {libraryOpen ? (
          <LibraryPanel
            onClose={() => setLibraryOpen(false)}
            onChanged={() => void refreshHealth()}
          />
        ) : null}
      </div>
    </CodeRunnerContext.Provider>
  );
}
