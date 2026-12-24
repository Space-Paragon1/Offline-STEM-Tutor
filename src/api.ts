// Typed client for the backend's /v1 API.

import { SSEParser } from "./lib/sse";

// The desktop app and the development server run apart from the backend. Otherwise the
// backend served this page, so its API is at the same address.
// The desktop app starts its own backend on a free port, and says which.
export const IS_DESKTOP = "__TAURI_INTERNALS__" in window;
export const API_BASE_URL: string =
  window.__STEM_TUTOR_API__ ??
  import.meta.env.VITE_API_BASE_URL ??
  (IS_DESKTOP || import.meta.env.DEV ? "http://127.0.0.1:8123" : "");

export type Subject = "cs" | "chem" | "math" | "physics";
export type Mode = "explain" | "socratic" | "hints" | "quiz";
export type Role = "user" | "assistant";

export type HistoryItem = { role: Role; content: string };

export type Citation = {
  source: string;
  page: number;
  chunk_id: string;
  snippet: string;
  score: number;
};

export type AskRequest = {
  question: string;
  subject: Subject;
  mode: Mode;
  history?: HistoryItem[];
  conversation_id?: string | null;
};

export type HealthResponse = {
  ok: boolean;
  version: string;
  llm: { provider: string; ready: boolean; error: string | null; model: string | null };
  index: { chunks: number; documents: number; vectors: boolean; docs_dir: string };
  tools: number;
  code_runner?: boolean;
  /** Students share this server, so only the teacher manages documents and models. */
  classroom?: boolean;
};

export type Conversation = {
  id: string;
  title: string;
  subject: Subject;
  mode: Mode;
  created_at: string;
  updated_at: string;
  message_count: number;
};

export type StoredMessage = {
  id: number;
  role: Role;
  content: string;
  created_at: string;
  route: string | null;
  latency_ms: number | null;
  citations: Citation[];
};

export type ConversationDetail = Conversation & { messages: StoredMessage[] };

export type DocumentInfo = {
  /** "pack": a read-only note that comes with a curriculum pack. */
  origin: "upload" | "pack";
  /** Switched-off documents stay in the library but aren't searched. */
  enabled: boolean;
  name: string;
  kind: string;
  size_bytes: number;
  modified_at: string;
  chunks: number;
};

export type DocumentsChanged = { documents: DocumentInfo[]; chunks: number };

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function errorFrom(res: Response): Promise<ApiError> {
  let detail: unknown = null;
  try {
    detail = ((await res.json()) as { detail?: unknown }).detail;
  } catch {
    // non-JSON error body
  }
  const message =
    typeof detail === "string"
      ? detail
      : Array.isArray(detail)
        ? detail.map((d: { msg?: string }) => d.msg).join("; ")
        : `Backend error (${res.status})`;
  return new ApiError(message, res.status);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, init);
  if (!res.ok) throw await errorFrom(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

// --- System -------------------------------------------------------------------
export const getHealth = () => request<HealthResponse>("/v1/health");

// --- Conversations ------------------------------------------------------------
export const listConversations = () => request<Conversation[]>("/v1/conversations");
export const getConversation = (id: string) =>
  request<ConversationDetail>(`/v1/conversations/${encodeURIComponent(id)}`);
export const createConversation = (subject: Subject, mode: Mode) =>
  request<Conversation>("/v1/conversations", json("POST", { subject, mode }));
export const renameConversation = (id: string, title: string) =>
  request<Conversation>(`/v1/conversations/${encodeURIComponent(id)}`, json("PATCH", { title }));
export const deleteConversation = (id: string) =>
  request<void>(`/v1/conversations/${encodeURIComponent(id)}`, { method: "DELETE" });
export const conversationExportUrl = (id: string) =>
  `${API_BASE_URL}/v1/conversations/${encodeURIComponent(id)}/export`;

// --- Practice and progress ----------------------------------------------------
export type Skill = {
  id: string;
  name: string;
  subject: Subject;
  description: string;
  pack: string;
  questions: number;
  generated: boolean;
};

export type QuestionKind = "multiple_choice" | "numeric" | "short_answer";

export type QuizQuestion = {
  id: string;
  skill_id: string;
  kind: QuestionKind;
  prompt: string;
  options: string[] | null;
  unit: string | null;
};

export type SkillStatus = "new" | "learning" | "due" | "mastered";

export type SkillProgress = {
  skill_id: string;
  name: string;
  subject: Subject;
  pack: string;
  mastery: number;
  attempts: number;
  correct: number;
  accuracy: number | null;
  due: string | null;
  status: SkillStatus;
  has_questions: boolean;
};

export type AnswerResult = {
  correct: boolean;
  score: number;
  feedback: string;
  expected: string;
  explanation: string;
  /** Null for model-written questions, which don't change mastery. */
  mastery_before: number | null;
  skill: SkillProgress | null;
};

export type Progress = {
  skills: SkillProgress[];
  attempts: number;
  correct: number;
  accuracy: number | null;
  streak_days: number;
  due_count: number;
  mastered_count: number;
  suggestion: { skill_id: string | null; reason: string };
};

export const listSkills = (subject: Subject) => request<Skill[]>(`/v1/skills?subject=${subject}`);
export const startQuiz = (req: { subject: Subject; skill_id?: string | null; count?: number }) =>
  request<{ questions: QuizQuestion[] }>("/v1/quiz", json("POST", req));
/** Have the local model write questions on any topic. Slow: allow a minute or more. */
export const writeQuiz = (req: { subject: Subject; topic: string; count: number }) =>
  request<{ questions: QuizQuestion[] }>("/v1/quiz/write", json("POST", req));
export const answerQuestion = (question_id: string, answer: string) =>
  request<AnswerResult>("/v1/quiz/answer", json("POST", { question_id, answer }));
export const getProgress = (subject: Subject) =>
  request<Progress>(`/v1/progress?subject=${subject}`);
export const resetProgress = () => request<void>("/v1/progress", { method: "DELETE" });

// --- Documents ----------------------------------------------------------------
export const listDocuments = () => request<DocumentInfo[]>("/v1/documents");
export type IndexProgress = {
  active: boolean;
  stage: "reading" | "embedding" | null;
  done: number;
  total: number;
  current: string | null;
};
export const getIndexProgress = () => request<IndexProgress>("/v1/documents/progress");
export const setDocumentEnabled = (name: string, enabled: boolean) =>
  request<DocumentInfo>(`/v1/documents/${encodeURIComponent(name)}`, json("PATCH", { enabled }));
export const deleteDocument = (name: string) =>
  request<DocumentsChanged>(`/v1/documents/${encodeURIComponent(name)}`, { method: "DELETE" });
export function uploadDocuments(files: File[]): Promise<DocumentsChanged> {
  const form = new FormData();
  for (const f of files) form.append("files", f);
  return request<DocumentsChanged>("/v1/documents", { method: "POST", body: form });
}
export function documentUrl(name: string, page?: number): string {
  const url = `${API_BASE_URL}/v1/documents/${encodeURIComponent(name)}/file`;
  return page && page > 0 ? `${url}#page=${page}` : url;
}

// --- Models -------------------------------------------------------------------
export type ModelInfo = {
  id: string | null;
  name: string;
  filename: string;
  description: string;
  license: string | null;
  size_bytes: number;
  min_ram_gb: number | null;
  installed: boolean;
  active: boolean;
  recommended: boolean;
  partial_bytes: number;
};

export type ModelDownload = {
  model_id: string;
  status: "downloading" | "verifying" | "done" | "failed" | "cancelled";
  received_bytes: number;
  total_bytes: number;
  error: string | null;
};

export type ModelsOverview = {
  provider: string;
  can_download: boolean;
  can_switch: boolean;
  runtime_installed: boolean;
  ram_gb: number | null;
  models_dir: string;
  models: ModelInfo[];
  download: ModelDownload | null;
};

export const getModels = () => request<ModelsOverview>("/v1/models");
export const downloadModel = (id: string) =>
  request<ModelsOverview>("/v1/models/download", json("POST", { id }));
export const cancelModelDownload = () =>
  request<ModelsOverview>("/v1/models/download", { method: "DELETE" });
export const activateModel = (filename: string) =>
  request<ModelsOverview>("/v1/models/activate", json("POST", { filename }));
export const deleteModel = (filename: string) =>
  request<ModelsOverview>(`/v1/models/${encodeURIComponent(filename)}`, { method: "DELETE" });

// --- Asking -------------------------------------------------------------------
export type StreamHandlers = {
  onStart?: (e: {
    route: string;
    citations: Citation[];
    conversation_id: string | null;
    /** Another subject whose tools can answer this question exactly. */
    suggested_subject?: Subject | null;
  }) => void;
  onToken?: (text: string) => void;
  onError?: (message: string) => void;
  onDone?: (e: {
    answer: string;
    route: string;
    latency_ms: number;
    trace_id?: string | null;
    conversation_id: string | null;
  }) => void;
};

/**
 * Ask a question and receive the answer token by token.
 * Abort `signal` to stop generation; the promise then rejects with an AbortError.
 */
export async function streamAsk(
  req: AskRequest,
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(`${API_BASE_URL}/v1/ask/stream`, { ...json("POST", req), signal });
  if (!res.ok) throw await errorFrom(res);
  if (!res.body) throw new ApiError("Streaming is not supported by this browser", 0);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  const parser = new SSEParser();
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    for (const msg of parser.push(decoder.decode(value, { stream: true }))) {
      const data = JSON.parse(msg.data);
      if (msg.event === "start") handlers.onStart?.(data);
      else if (msg.event === "token") handlers.onToken?.(data.text);
      else if (msg.event === "error") handlers.onError?.(data.message);
      else if (msg.event === "done") handlers.onDone?.(data);
    }
  }
}

// --- Classroom ------------------------------------------------------------------
export type AssignedSkill = {
  skill_id: string;
  name: string;
  subject: Subject;
  correct: number;
  goal: number;
};

export type Assignment = {
  id: string;
  title: string;
  due: string | null;
  done: boolean;
  skills: AssignedSkill[];
};

/** Null numbers are about too few students to show. */
export type ClassSkill = {
  skill_id: string;
  name: string;
  subject: Subject;
  pack: string;
  has_questions: boolean;
  students: number | null;
  mastered: number | null;
  mastery: number | null;
  accuracy: number | null;
};

export type ClassAssignment = {
  id: string;
  title: string;
  goal: number;
  due: string | null;
  skills: string[];
  finished: number | null;
};

export type ClassReport = {
  students: number;
  answers: number | null;
  min_group: number;
  active_days: number;
  skills: ClassSkill[];
  assignments: ClassAssignment[];
};

export type NewAssignment = {
  title: string;
  skill_ids: string[];
  goal: number;
  due: string | null;
};

export type Pack = { id: string; name: string };

export const listPacks = () => request<Pack[]>("/v1/packs");
export const listAssignments = () => request<Assignment[]>("/v1/assignments");
export const teacherLogin = (code: string) =>
  request<void>("/v1/teacher/login", json("POST", { code }));
export const teacherLogout = () => request<void>("/v1/teacher/logout", { method: "POST" });
export const getClassReport = () => request<ClassReport>("/v1/teacher/class");
export const createAssignment = (body: NewAssignment) =>
  request<ClassReport>("/v1/teacher/assignments", json("POST", body));
export const deleteAssignment = (id: string) =>
  request<ClassReport>(`/v1/teacher/assignments/${encodeURIComponent(id)}`, { method: "DELETE" });

// --- Traces -------------------------------------------------------------------
export type TraceSpan = {
  name: string;
  start_ms: number;
  duration_ms: number;
  attributes: Record<string, unknown>;
};

export type Trace = {
  id: string;
  started_at: number;
  duration_ms: number;
  attributes: Record<string, unknown>;
  spans: TraceSpan[];
};

export const getTrace = (id: string) => request<Trace>(`/v1/traces/${encodeURIComponent(id)}`);

// --- Code runner --------------------------------------------------------------
export type RunStatus = "ok" | "error" | "timeout" | "output_limit";

export type RunResult = {
  status: RunStatus;
  stdout: string;
  stderr: string;
  exit_code: number | null;
  duration_ms: number;
  truncated: boolean;
  error: { type: string; message: string; line: number | null } | null;
  explanation: string | null;
};

export const runPython = (code: string, stdin = "") =>
  request<RunResult>("/v1/run", json("POST", { code, stdin }));
