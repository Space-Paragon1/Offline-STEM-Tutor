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
  renameConversation,
  streamAsk,
  Subject,
} from "./api";
import { AssignmentList } from "./components/AssignmentList";
import { Composer } from "./components/Composer";
import { LibraryPanel } from "./components/LibraryPanel";
import { MessageBubble } from "./components/MessageBubble";
import { ModelsPanel } from "./components/ModelsPanel";
import { PracticeView } from "./components/PracticeView";
import { ProgressView } from "./components/ProgressView";
import { Sidebar } from "./components/Sidebar";
import { SubjectPicker } from "./components/SubjectPicker";
import { TeacherView } from "./components/TeacherView";
import { UpdatesPanel } from "./components/UpdatesPanel";
import { statusText, useHealth } from "./hooks/useHealth";
import { useTheme } from "./hooks/useTheme";
import { useUpdates } from "./hooks/useUpdates";
import { CodeRunnerContext } from "./lib/code";
import { parseStep } from "./lib/format";
import { SUBJECT_NAMES } from "./lib/subjects";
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
  physics: [
    "A 1000 kg car goes from rest to 72 km/h in 10 s. What force is needed?",
    "How long does a ball take to fall 20 m?",
    "Convert 72 km/h to m/s",
  ],
};

const MODES: { value: Mode; label: string }[] = [
  { value: "explain", label: "Explain" },
  { value: "socratic", label: "Socratic" },
  { value: "hints", label: "Hints" },
  { value: "quiz", label: "Quiz" },
];

const SETUP_DISMISSED = "stem-tutor-setup-dismissed";

export default function App() {
  const { theme, toggle: toggleTheme } = useTheme();
  const { health, offline, refresh: refreshHealth } = useHealth();
  const updates = useUpdates();

  const [subject, setSubject] = useState<Subject>("cs");
  const [mode, setMode] = useState<Mode>("explain");
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState("");
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false); // the sidebar, on narrow screens
  const [modelsOpen, setModelsOpen] = useState(false);
  const [updatesOpen, setUpdatesOpen] = useState(false);
  const [setupDismissed, setSetupDismissed] = useState(
    () => localStorage.getItem(SETUP_DISMISSED) === "yes",
  );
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

  const classroom = health?.classroom === true;
  // First run: no model yet, so offer to set one up (once).
  const needsModel =
    !offline &&
    !classroom &&
    health?.llm.provider === "llama_cpp" &&
    !health.llm.ready &&
    !!health.llm.error;
  // Stays in setup mode until closed, even after the download made the model ready.
  const [settingUp, setSettingUp] = useState(false);
  if (needsModel && !setupDismissed && !settingUp) setSettingUp(true);
  const dialogOpen = libraryOpen || modelsOpen || settingUp || updatesOpen;

  const closeModels = useCallback(() => {
    setModelsOpen(false);
    setSettingUp(false);
    setSetupDismissed(true);
    localStorage.setItem(SETUP_DISMISSED, "yes");
  }, []);

  const newChat = useCallback(() => {
    if (abortRef.current) return;
    setMenuOpen(false);
    setView("chat");
    setActiveId(null);
    setMessages([]);
    setError("");
    composerRef.current?.focus();
  }, []);

  const stop = useCallback(() => abortRef.current?.abort(), []);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k" && !dialogOpen) {
        e.preventDefault();
        newChat();
      } else if (e.key === "Escape" && !dialogOpen) {
        setMenuOpen(false);
        stop();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [newChat, stop, dialogOpen]);

  async function selectConversation(id: string) {
    if (streaming) return;
    try {
      const conv = await getConversation(id);
      setMenuOpen(false);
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

  async function rename(id: string, title: string) {
    try {
      await renameConversation(id, title);
      await loadConversations();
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

  async function send(text = question, about = subject) {
    const q = text.trim();
    if (!q || streaming) return;
    setQuestion("");
    setError("");

    const botKey = newKey();
    setMessages((prev) => [
      ...prev,
      { key: newKey(), role: "user", content: q, subject: about },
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
        conversationId = (await createConversation(about, mode)).id;
        setActiveId(conversationId);
      }
      await streamAsk(
        { question: q, subject: about, mode, conversation_id: conversationId },
        {
          onStart: (e) =>
            update(() => ({
              citations: e.citations,
              route: e.route,
              suggestedSubject: e.suggested_subject,
            })),
          onToken: (t) => update((m) => ({ content: m.content + t })),
          onDone: (e) =>
            update(() => ({
              content: e.answer,
              route: e.route,
              latencyMs: e.latency_ms,
              traceId: e.trace_id,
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
    setMenuOpen(false);
    if (next === "practice") openPractice(null, false);
    else setView(next);
  }

  const activeTitle =
    view === "practice"
      ? "Practice"
      : view === "progress"
        ? "Progress"
        : view === "teacher"
          ? "Your class"
          : (conversations.find((c) => c.id === activeId)?.title ?? "New chat");
  const assignments = classroom ? (
    <AssignmentList
      onPractice={(s) => {
        setSubject(s.subject);
        openPractice(s.skill_id, true);
      }}
    />
  ) : null;
  // In Hints and Socratic mode, offer the next step under the latest answer.
  const latest = messages[messages.length - 1];
  const step = streaming ? null : parseStep(latest?.route);
  const suggested = streaming ? null : latest?.suggestedSubject;
  const asked = messages[messages.length - 2]?.content;
  const dot = offline ? "bad" : health?.llm.ready ? "good" : "warn";

  return (
    <CodeRunnerContext.Provider value={health?.code_runner === true && !offline}>
      <a className="skipLink" href="#main">
        Skip to content
      </a>
      <div className="layout">
        <Sidebar
          view={view}
          open={menuOpen}
          onView={changeView}
          conversations={conversations}
          activeId={activeId}
          disabled={streaming}
          onNew={newChat}
          onSelect={selectConversation}
          onDelete={removeConversation}
          onRename={rename}
          onOpenLibrary={() => {
            setMenuOpen(false);
            setLibraryOpen(true);
          }}
          onOpenModels={
            classroom
              ? undefined
              : () => {
                  setMenuOpen(false);
                  setModelsOpen(true);
                }
          }
          documentCount={health?.index.documents ?? 0}
          classroom={classroom}
          onOpenUpdates={
            updates.supported
              ? () => {
                  setMenuOpen(false);
                  setUpdatesOpen(true);
                }
              : undefined
          }
          newVersion={updates.status.name === "available" ? updates.status.version : undefined}
        />

        {menuOpen ? <div className="sidebarScrim" onClick={() => setMenuOpen(false)} /> : null}

        <main className="main" id="main" tabIndex={-1}>
          <header className="topbar">
            <button
              className="iconButton menuButton"
              aria-label="Menu"
              aria-expanded={menuOpen}
              aria-controls="sidebar"
              onClick={() => setMenuOpen((o) => !o)}
            >
              ☰
            </button>
            <div className="topbarTitle">
              <h1>{activeTitle}</h1>
              <span className="status" role="status">
                <span className={`statusDot ${dot}`} aria-hidden />
                {statusText(health, offline)}
              </span>
            </div>
            <div className="controls">
              <SubjectPicker value={subject} onChange={setSubject} disabled={streaming} />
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
              <section className="chat" aria-label="Conversation" tabIndex={0}>
                <div className="chatInner">
                  {messages.length === 0 ? (
                    <div className="empty">
                      <h2>What are we learning today?</h2>
                      <p className="muted">
                        Exact answers for math, physics, formulas and complexity, cited answers from
                        your own documents, all running on{" "}
                        {classroom ? "your school's server" : "this computer"}.
                      </p>
                      <div className="examples">
                        {EXAMPLES[subject].map((ex) => (
                          <button key={ex} className="example" onClick={() => void send(ex)}>
                            {ex}
                          </button>
                        ))}
                      </div>
                      {needsModel ? (
                        <div className="notice modelReminder">
                          <span>
                            No language model yet. Exact answers work, but open questions need one.
                          </span>
                          <button className="button" onClick={() => setModelsOpen(true)}>
                            Choose a model
                          </button>
                        </div>
                      ) : null}
                    </div>
                  ) : (
                    messages.map((m) => <MessageBubble key={m.key} message={m} />)
                  )}
                  {step && !step.final && mode === (step.kind === "hint" ? "hints" : "socratic") ? (
                    <div className="nextSteps">
                      {step.kind === "hint" && step.step < step.total - 1 ? (
                        <button className="button" onClick={() => void send("Another hint")}>
                          Another hint
                        </button>
                      ) : null}
                      <button
                        className="button"
                        onClick={() => void send("Show me the full solution")}
                      >
                        Show the solution
                      </button>
                    </div>
                  ) : null}
                  {suggested && suggested !== subject && asked ? (
                    <div className="nextSteps">
                      <button
                        className="button"
                        onClick={() => {
                          setSubject(suggested);
                          void send(asked, suggested);
                        }}
                      >
                        Get the exact answer in {SUBJECT_NAMES[suggested]}
                      </button>
                    </div>
                  ) : needsModel && !streaming && latest?.route === "error" ? (
                    <div className="nextSteps">
                      <button className="button" onClick={() => setModelsOpen(true)}>
                        Choose a model
                      </button>
                    </div>
                  ) : null}
                  {/* Announcing every token would be unusable, so only say when it's done. */}
                  <div className="visuallyHidden" role="status" aria-label="Answer status">
                    {streaming
                      ? "The tutor is answering."
                      : latest?.role === "assistant" && !latest.key.startsWith("s")
                        ? "Answer ready."
                        : ""}
                  </div>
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
            <section className="chat" aria-label={activeTitle} tabIndex={0}>
              <div className="chatInner">
                {view === "practice" ? (
                  <PracticeView
                    key={`${subject}-${practice.nonce}`}
                    subject={subject}
                    initialSkill={practice.skill}
                    autoStart={practice.auto}
                    onShowProgress={() => setView("progress")}
                    intro={assignments}
                  />
                ) : view === "teacher" ? (
                  <TeacherView subject={subject} />
                ) : (
                  <>
                    {assignments}
                    <ProgressView
                      key={subject}
                      subject={subject}
                      onPractice={(s) => openPractice(s, true)}
                    />
                  </>
                )}
              </div>
            </section>
          )}
        </main>

        {modelsOpen || settingUp ? (
          <ModelsPanel setup={settingUp} onClose={closeModels} onChanged={refreshHealth} />
        ) : null}
        {updatesOpen ? (
          <UpdatesPanel
            updates={updates}
            version={health?.version}
            onClose={() => setUpdatesOpen(false)}
          />
        ) : null}
        {libraryOpen ? (
          <LibraryPanel
            readOnly={classroom}
            onClose={() => setLibraryOpen(false)}
            onChanged={() => void refreshHealth()}
          />
        ) : null}
      </div>
    </CodeRunnerContext.Provider>
  );
}
