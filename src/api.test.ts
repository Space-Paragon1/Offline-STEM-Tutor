import { describe, expect, it, vi } from "vitest";
import { ApiError, documentUrl, streamAsk } from "./api";
import { jsonResponse, mockFetch, sse, streamResponse } from "./test/mockBackend";

describe("streamAsk", () => {
  it("dispatches start, tokens and done in order, across awkward chunk splits", async () => {
    const body =
      sse("start", { route: "llm", citations: [], conversation_id: "c1" }) +
      sse("token", { text: "Hello " }) +
      sse("token", { text: "world" }) +
      sse("done", { answer: "Hello world", route: "llm", latency_ms: 5, conversation_id: "c1" });
    // Split the stream every 7 characters to simulate network chunking.
    const chunks = body.match(/[\s\S]{1,7}/g)!;
    const { calls } = mockFetch({ "POST /v1/ask/stream": () => streamResponse(chunks) });

    const seen: string[] = [];
    await streamAsk(
      { question: "hi", subject: "cs", mode: "explain", conversation_id: "c1" },
      {
        onStart: (e) => seen.push(`start:${e.route}`),
        onToken: (t) => seen.push(`token:${t}`),
        onDone: (e) => seen.push(`done:${e.answer}`),
      },
    );

    expect(seen).toEqual(["start:llm", "token:Hello ", "token:world", "done:Hello world"]);
    expect(calls[0].body).toMatchObject({ question: "hi", conversation_id: "c1" });
  });

  it("surfaces validation errors from the backend", async () => {
    mockFetch({
      "POST /v1/ask/stream": () =>
        jsonResponse({ detail: [{ msg: "String should have at least 1 character" }] }, 422),
    });
    const err = await streamAsk({ question: "", subject: "cs", mode: "explain" }, {}).catch(
      (e: unknown) => e,
    );
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(422);
    expect((err as ApiError).message).toContain("at least 1 character");
  });

  it("forwards error events", async () => {
    mockFetch({
      "POST /v1/ask/stream": () =>
        streamResponse([sse("error", { message: "out of memory" }), sse("done", {})]),
    });
    const onError = vi.fn();
    await streamAsk({ question: "q", subject: "cs", mode: "explain" }, { onError });
    expect(onError).toHaveBeenCalledWith("out of memory");
  });
});

describe("documentUrl", () => {
  it("links to a PDF page", () => {
    expect(documentUrl("Organic Chem.pdf", 7)).toMatch(
      /\/v1\/documents\/Organic%20Chem\.pdf\/file#page=7$/,
    );
  });
  it("omits the page for page 0", () => {
    expect(documentUrl("notes.md", 0)).toMatch(/notes\.md\/file$/);
  });
});
