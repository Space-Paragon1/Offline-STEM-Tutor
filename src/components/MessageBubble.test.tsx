import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { formatLatency, routeLabel } from "../lib/format";
import { MessageBubble } from "./MessageBubble";

describe("MessageBubble", () => {
  it("labels exact tool answers and shows latency", () => {
    render(
      <MessageBubble
        message={{
          key: "a",
          role: "assistant",
          content: "The molar mass of **H2O** is **18.015 g/mol**.",
          route: "tool:molar_mass",
          latencyMs: 3,
        }}
      />,
    );
    expect(screen.getByText("Exact tool · molar_mass · 3 ms")).toBeInTheDocument();
    expect(screen.getByText("18.015 g/mol").tagName).toBe("STRONG");
  });

  it("links citations to the cited page", () => {
    render(
      <MessageBubble
        message={{
          key: "b",
          role: "assistant",
          content: "Phenol is acidic.",
          route: "llm",
          citations: [
            { source: "Phenol.pdf", page: 12, chunk_id: "x", snippet: "pKa = 10", score: 0.03 },
          ],
        }}
      />,
    );
    expect(screen.getByText("1 source")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: "Phenol.pdf, p. 12" });
    expect(link.getAttribute("href")).toMatch(/Phenol\.pdf\/file#page=12$/);
  });

  it("renders LaTeX math and highlighted code", () => {
    const { container } = render(
      <MessageBubble
        message={{
          key: "c",
          role: "assistant",
          content: "Euler: $e^{i\\pi} + 1 = 0$\n\n```python\ndef f():\n    return 1\n```",
        }}
      />,
    );
    expect(container.querySelector(".katex")).not.toBeNull();
    expect(container.querySelector("code.hljs, code.language-python")).not.toBeNull();
    expect(container.querySelector(".hljs-keyword")?.textContent).toBe("def");
  });

  it("shows a thinking state before the first token", () => {
    render(
      <MessageBubble message={{ key: "d", role: "assistant", content: "", streaming: true }} />,
    );
    expect(screen.getByText("Thinking…")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Copy answer" })).toBeNull();
  });

  it("renders user text as plain text, not markdown", () => {
    render(<MessageBubble message={{ key: "e", role: "user", content: "**not bold**" }} />);
    expect(screen.getByText("**not bold**")).toBeInTheDocument();
  });
});

describe("helpers", () => {
  it.each([
    [12.4, "12 ms"],
    [999, "999 ms"],
    [2345, "2.3 s"],
  ])("formatLatency(%s) = %s", (ms, out) => expect(formatLatency(ms)).toBe(out));

  it.each([
    ["tool:molarity", "Exact tool · molarity"],
    ["llm", "Local model"],
    ["stopped", "Stopped"],
    ["refused", "Safety"],
    ["error", "Notice"],
  ])("routeLabel(%s) = %s", (route, out) => expect(routeLabel(route)).toBe(out));
});
