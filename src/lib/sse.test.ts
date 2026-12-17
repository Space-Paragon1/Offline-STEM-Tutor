import { describe, expect, it } from "vitest";
import { SSEParser } from "./sse";

describe("SSEParser", () => {
  it("parses complete events", () => {
    const p = new SSEParser();
    expect(p.push('event: token\ndata: {"text":"hi"}\n\nevent: done\ndata: {}\n\n')).toEqual([
      { event: "token", data: '{"text":"hi"}' },
      { event: "done", data: "{}" },
    ]);
  });

  it("buffers events split across chunks, even mid-line", () => {
    const p = new SSEParser();
    expect(p.push("event: tok")).toEqual([]);
    expect(p.push('en\ndata: {"te')).toEqual([]);
    expect(p.push('xt":"a"}\n')).toEqual([]);
    expect(p.push("\n")).toEqual([{ event: "token", data: '{"text":"a"}' }]);
  });

  it("handles CRLF line endings", () => {
    expect(new SSEParser().push("event: start\r\ndata: 1\r\n\r\n")).toEqual([
      { event: "start", data: "1" },
    ]);
  });

  it("joins multi-line data and defaults the event name", () => {
    expect(new SSEParser().push("data: a\ndata: b\n\n")).toEqual([
      { event: "message", data: "a\nb" },
    ]);
  });

  it("ignores comments and events without data", () => {
    expect(new SSEParser().push(": keep-alive\n\nevent: ping\n\n")).toEqual([]);
  });
});
