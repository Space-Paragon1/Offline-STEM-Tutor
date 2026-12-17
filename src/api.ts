// Typed client for the backend's /v1 API.

export const API_BASE_URL: string =
  import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8123";

export type Subject = "cs" | "chem";
export type Mode = "explain" | "socratic" | "hints" | "quiz";

export type HistoryItem = {
  role: "user" | "assistant";
  content: string;
};

export type Citation = {
  source: string;
  page: number;
  chunk_id: string;
  snippet: string;
  score: number;
};

export type AskResponse = {
  answer: string;
  /** What produced the answer: "tool:<name>", "llm", or "error". */
  route: string;
  citations: Citation[];
  latency_ms: number;
};

export type HealthResponse = {
  ok: boolean;
  version: string;
  llm: { provider: string; ready: boolean; error: string | null; model_path: string | null };
  index: { chunks: number; vectors: boolean; docs_dir: string };
  tools: number;
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, init);

  let data: unknown = null;
  try {
    data = await res.json();
  } catch {
    // non-JSON body; handled below
  }

  if (!res.ok) {
    const detail = (data as { detail?: unknown } | null)?.detail;
    const msg =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d: { msg?: string }) => d.msg).join("; ")
          : `Backend error (${res.status})`;
    throw new Error(msg);
  }
  return data as T;
}

export function askTutor(
  question: string,
  subject: Subject,
  mode: Mode,
  history: HistoryItem[] = []
): Promise<AskResponse> {
  return request<AskResponse>("/v1/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, subject, mode, history }),
  });
}

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>("/v1/health");
}
