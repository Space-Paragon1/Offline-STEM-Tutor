import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "./App";
import { PROGRESS, QUESTIONS, SKILLS } from "./test/learningFixtures";
import { HEALTH, MODELS, jsonResponse, mockFetch, sse, streamResponse } from "./test/mockBackend";

const CONV = {
  id: "c1",
  title: "New chat",
  subject: "chem",
  mode: "explain",
  created_at: "2026-12-17T10:00:00Z",
  updated_at: "2026-12-17T10:00:00Z",
  message_count: 0,
};

describe("App", () => {
  it("hides what only the teacher may change in classroom mode", async () => {
    mockFetch({
      "GET /v1/health": () =>
        jsonResponse({
          ...HEALTH,
          classroom: true,
          llm: { provider: "llama_cpp", ready: false, error: "No model", model: null },
        }),
      "GET /v1/conversations": () => jsonResponse([]),
    });
    render(<App />);
    expect(await screen.findByText(/your school's server/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Models" })).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull(); // no offer to download a model
  });

  const notice = (answer: string, suggested: string | null) => [
    sse("start", { route: "error", citations: [], suggested_subject: suggested }),
    sse("done", { answer, route: "error", latency_ms: 1 }),
  ];
  const noModel = {
    ...HEALTH,
    llm: { provider: "llama_cpp", ready: false, error: "Model file not found", model: null },
  };

  it("asks again in the subject whose tools can answer", async () => {
    const { calls } = mockFetch({
      "GET /v1/health": () => jsonResponse(HEALTH),
      "GET /v1/conversations": () => jsonResponse([]),
      "POST /v1/conversations": () => jsonResponse(CONV, 201),
      "POST /v1/ask/stream": (_url, init) =>
        streamResponse(
          JSON.parse(String(init?.body)).subject === "chem"
            ? [
                sse("start", { route: "tool:balance_equation", citations: [] }),
                sse("done", { answer: "Balanced.", route: "tool:balance_equation", latency_ms: 1 }),
              ]
            : notice("Switch to Chemistry.", "chem"),
        ),
    });
    const user = userEvent.setup();
    render(<App />);
    await screen.findByText("fake ready");
    await user.type(screen.getByLabelText("Your question"), "Balance H2 + O2 -> H2O{Enter}");
    await user.click(
      await screen.findByRole("button", { name: "Get the exact answer in Chemistry" }),
    );

    expect(await screen.findByText("Balanced.")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Chemistry" })).toBeChecked();
    expect(screen.queryByRole("button", { name: /exact answer/ })).toBeNull();
    const asks = calls.filter((c) => c.path === "/v1/ask/stream").map((c) => c.body);
    expect(asks).toMatchObject([
      { question: "Balance H2 + O2 -> H2O", subject: "cs" },
      { question: "Balance H2 + O2 -> H2O", subject: "chem" },
    ]);
  });

  it("opens the models when an answer needs one", async () => {
    localStorage.setItem("stem-tutor-setup-dismissed", "yes");
    mockFetch({
      "GET /v1/health": () => jsonResponse(noModel),
      "GET /v1/models": () => jsonResponse(MODELS),
      "GET /v1/conversations": () => jsonResponse([]),
      "POST /v1/conversations": () => jsonResponse(CONV, 201),
      "POST /v1/ask/stream": () => streamResponse(notice("This needs a model.", null)),
    });
    const user = userEvent.setup();
    render(<App />);
    await screen.findByText(/Model unavailable/);
    await user.type(screen.getByLabelText("Your question"), "Explain recursion{Enter}");
    await screen.findByText("This needs a model.");
    await user.click(await screen.findByRole("button", { name: "Choose a model" }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    localStorage.clear();
  });

  it("reminds people who skipped setup that there is no model", async () => {
    let health: object = noModel;
    mockFetch({
      "GET /v1/health": () => jsonResponse(health),
      "GET /v1/models": () => jsonResponse(MODELS),
      "GET /v1/conversations": () => jsonResponse([]),
    });
    const user = userEvent.setup();
    const { unmount } = render(<App />);
    await user.click(await screen.findByRole("button", { name: "Skip for now" }));
    expect(screen.getByText(/No language model yet/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Choose a model" }));
    expect(await screen.findByRole("dialog", { name: "Models" })).toBeInTheDocument();
    unmount();

    health = HEALTH;
    render(<App />);
    await screen.findByText("fake ready");
    expect(screen.queryByText(/No language model yet/)).toBeNull();
    localStorage.clear();
  });

  it("creates a conversation and streams the answer into the chat", async () => {
    const conversations: (typeof CONV)[] = [];
    const { calls } = mockFetch({
      "GET /v1/health": () => jsonResponse(HEALTH),
      "GET /v1/conversations": () => jsonResponse(conversations),
      "POST /v1/conversations": () => {
        conversations.push({ ...CONV, title: "Why is phenol acidic?", message_count: 2 });
        return jsonResponse(CONV, 201);
      },
      "POST /v1/ask/stream": () =>
        streamResponse([
          sse("start", {
            route: "llm",
            citations: [{ source: "Phenol.pdf", page: 12, chunk_id: "k", snippet: "", score: 1 }],
            conversation_id: "c1",
          }),
          sse("token", { text: "Resonance " }),
          sse("token", { text: "stabilises phenoxide." }),
          sse("done", {
            answer: "Resonance stabilises phenoxide.",
            route: "llm",
            latency_ms: 1200,
            conversation_id: "c1",
          }),
        ]),
    });

    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByText("fake ready")).toBeInTheDocument();

    await user.click(screen.getByRole("radio", { name: "Chemistry" }));
    await user.type(screen.getByLabelText("Your question"), "Why is phenol acidic?{Enter}");

    expect(await screen.findByText("Resonance stabilises phenoxide.")).toBeInTheDocument();
    expect(screen.getByText("Local model · 1.2 s")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Phenol.pdf, p. 12" })).toBeInTheDocument();

    const ask = calls.find((c) => c.path === "/v1/ask/stream")!;
    expect(ask.body).toMatchObject({
      question: "Why is phenol acidic?",
      subject: "chem",
      conversation_id: "c1",
    });

    // The sidebar refreshes and shows the newly titled conversation.
    const sidebar = screen.getByRole("navigation", { name: "Saved chats" });
    expect(await within(sidebar).findByText("Why is phenol acidic?")).toBeInTheDocument();
  });

  it("asks math questions and renders the LaTeX in the answer", async () => {
    const { calls } = mockFetch({
      "GET /v1/health": () => jsonResponse(HEALTH),
      "GET /v1/conversations": () => jsonResponse([]),
      "POST /v1/conversations": () => jsonResponse({ ...CONV, subject: "math" }, 201),
      "POST /v1/ask/stream": () =>
        streamResponse([
          sse("start", { route: "tool:solve_equation", citations: [], conversation_id: "c1" }),
          sse("token", { text: "**Answer:** $x = 2$" }),
          sse("done", {
            answer: "**Answer:** $x = 2$",
            route: "tool:solve_equation",
            latency_ms: 5,
            conversation_id: "c1",
          }),
        ]),
    });
    const user = userEvent.setup();
    const { container } = render(<App />);
    await user.click(await screen.findByRole("radio", { name: "Math" }));
    expect(screen.getByPlaceholderText(/Ask a math question/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Solve x^2 - 5x + 6 = 0" }));

    expect(await screen.findByText(/Exact tool · solve_equation/)).toBeInTheDocument();
    expect(container.querySelector(".katex")).not.toBeNull();
    expect(calls.find((c) => c.path === "/v1/ask/stream")!.body).toMatchObject({ subject: "math" });
  });

  it("loads a saved conversation from the sidebar", async () => {
    mockFetch({
      "GET /v1/health": () => jsonResponse(HEALTH),
      "GET /v1/conversations": () => jsonResponse([{ ...CONV, title: "Sorting", subject: "cs" }]),
      "GET /v1/conversations/c1": () =>
        jsonResponse({
          ...CONV,
          title: "Sorting",
          subject: "cs",
          mode: "quiz",
          messages: [
            {
              id: 1,
              role: "user",
              content: "Quiz me",
              created_at: "",
              route: null,
              latency_ms: null,
              citations: [],
            },
            {
              id: 2,
              role: "assistant",
              content: "1. What is a stable sort?",
              created_at: "",
              route: "llm",
              latency_ms: 900,
              citations: [],
            },
          ],
        }),
    });
    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole("button", { name: /^Sorting/ }));

    expect(await screen.findByText("What is a stable sort?", { exact: false })).toBeInTheDocument();
    expect(screen.getByLabelText("Mode")).toHaveValue("quiz");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Sorting");
  });

  it("shows a clear error when the backend is down", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByText("Backend offline")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Your question"), "hello{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't reach the backend");
  });

  it("starts from example prompts", async () => {
    mockFetch({
      "GET /v1/health": () => jsonResponse(HEALTH),
      "GET /v1/conversations": () => jsonResponse([]),
    });
    render(<App />);
    expect(await screen.findByText("What are we learning today?")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /time complexity of quicksort/ })).toBeVisible();
  });

  it("switches theme and remembers it", async () => {
    mockFetch({ "GET /v1/health": () => jsonResponse(HEALTH) });
    const user = userEvent.setup();
    render(<App />);
    const toggle = screen.getByRole("button", { name: /Switch to (dark|light) mode/ });
    const before = document.documentElement.dataset.theme;
    await user.click(toggle);
    await waitFor(() => expect(document.documentElement.dataset.theme).not.toBe(before));
    expect(localStorage.getItem("stem-tutor-theme")).toBe(document.documentElement.dataset.theme);
  });

  it("moves between Chat, Progress and Practice", async () => {
    const { calls } = mockFetch({
      "GET /v1/health": () => jsonResponse(HEALTH),
      "GET /v1/conversations": () => jsonResponse([]),
      "GET /v1/progress": () => jsonResponse(PROGRESS),
      "GET /v1/skills": () => jsonResponse(SKILLS),
      "POST /v1/quiz": () => jsonResponse({ questions: QUESTIONS }),
    });
    const user = userEvent.setup();
    render(<App />);
    const sections = screen.getByRole("navigation", { name: "Sections" });

    await user.click(within(sections).getByRole("button", { name: /Progress/ }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Progress");
    expect(screen.queryByLabelText("Mode")).toBeNull();
    expect(await screen.findByText("Recursion is due for review.")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Practise Recursion" }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Practice");
    expect(await screen.findByText(/Question 1 of 2/)).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/v1/quiz")?.body).toMatchObject({
      skill_id: "recursion",
    });

    await user.click(within(sections).getByRole("button", { name: /Chat/ }));
    expect(screen.getByText("What are we learning today?")).toBeInTheDocument();
    expect(screen.getByLabelText("Mode")).toBeInTheDocument();
  });
});
