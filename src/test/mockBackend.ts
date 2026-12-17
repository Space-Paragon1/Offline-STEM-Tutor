import { vi } from "vitest";

export const sse = (event: string, data: unknown) =>
  `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;

/** A streaming Response whose body arrives in the given chunks. */
export function streamResponse(chunks: string[], status = 200): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const c of chunks) controller.enqueue(encoder.encode(c));
      controller.close();
    },
  });
  return new Response(body, { status, headers: { "Content-Type": "text/event-stream" } });
}

export const jsonResponse = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });

type Handler = (url: URL, init?: RequestInit) => Response | Promise<Response>;

/** Route fetch() calls by "METHOD /path" to handlers; unknown routes return 404. */
export function mockFetch(routes: Record<string, Handler>) {
  const calls: { method: string; path: string; body: unknown }[] = [];
  const spy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = new URL(String(input));
    const method = (init?.method ?? "GET").toUpperCase();
    const key = `${method} ${url.pathname}`;
    let body: unknown = init?.body;
    if (typeof body === "string") body = JSON.parse(body);
    calls.push({ method, path: url.pathname, body });
    const handler = routes[key];
    return handler ? handler(url, init) : jsonResponse({ detail: `No mock for ${key}` }, 404);
  });
  return { spy, calls };
}

export const HEALTH = {
  ok: true,
  version: "0.3.0",
  llm: { provider: "fake", ready: true, error: null, model: "fake" },
  index: { chunks: 3, documents: 1, vectors: false, docs_dir: "/docs" },
  tools: 3,
};
