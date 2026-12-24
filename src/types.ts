import type { Citation, Role, StoredMessage, Subject } from "./api";

/** A message as shown in the chat (stored, or still streaming). */
export type ChatMessage = {
  key: string;
  role: Role;
  content: string;
  subject?: Subject;
  citations?: Citation[];
  route?: string | null;
  latencyMs?: number | null;
  /** For the debug panel. Not stored, so only answers from this session have one. */
  traceId?: string | null;
  /** Another subject whose tools can answer this exactly. Not stored either. */
  suggestedSubject?: Subject | null;
  streaming?: boolean;
};

let counter = 0;
export const newKey = () => `m${Date.now().toString(36)}${(counter++).toString(36)}`;

export function fromStored(m: StoredMessage): ChatMessage {
  return {
    key: `s${m.id}`,
    role: m.role,
    content: m.content,
    citations: m.citations,
    route: m.route,
    latencyMs: m.latency_ms,
  };
}

/** The main screens. "teacher" is only in classroom mode. */
export type View = "chat" | "practice" | "progress" | "teacher";
