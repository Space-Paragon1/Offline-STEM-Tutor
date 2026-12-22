import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { jsonResponse, mockFetch } from "../test/mockBackend";
import { TracePanel } from "./TracePanel";

afterEach(() => vi.restoreAllMocks());

const span = (name: string, attributes: Record<string, unknown>) => ({
  name,
  start_ms: 0,
  duration_ms: 12,
  attributes,
});

const TRACE = {
  id: "abc",
  started_at: 0,
  duration_ms: 1500,
  attributes: { route: "llm" },
  spans: [
    span("tools", { chosen: "none" }),
    span("retrieve", {
      sources: ["phenol.pdf p3"],
      scores: [0.0164],
      found_by: ["bm25"],
      texts: ["Phenoxide is stabilised by resonance."],
    }),
    span("llm.generate", {
      "gen_ai.request.model": "small.gguf",
      tokens_per_second: 21.5,
      time_to_first_token_ms: 420,
      prompt: "<SYSTEM>\nYou are a tutor",
      prompt_version: "v1",
    }),
  ],
};

const open = () => userEvent.click(screen.getByText("How this was answered"));

it("loads the steps only when opened, and only once", async () => {
  const { calls } = mockFetch({ "GET /v1/traces/abc": () => jsonResponse(TRACE) });
  render(<TracePanel traceId="abc" />);
  expect(calls).toHaveLength(0);

  await open();
  expect(await screen.findByText(/none fits/)).toBeInTheDocument();
  expect(
    screen.getByText(/small\.gguf · 21\.5 tokens\/s · first word after 420 ms/),
  ).toBeInTheDocument();
  expect(screen.getByText("Phenoxide is stabilised by resonance.")).toBeInTheDocument();
  expect(screen.getByLabelText("Prompt sent to the model")).toHaveTextContent("You are a tutor");

  await userEvent.click(screen.getByText("Passages found"));
  await open();
  await open();
  expect(calls).toHaveLength(1);
});

it("explains an answer that used no tool or model", async () => {
  mockFetch({ "GET /v1/traces/abc": () => jsonResponse({ ...TRACE, spans: [] }) });
  render(<TracePanel traceId="abc" />);
  await open();
  expect(await screen.findByText(/safety rule/)).toBeInTheDocument();
});

it("says when the details are gone", async () => {
  mockFetch({});
  render(<TracePanel traceId="abc" />);
  await open();
  expect(await screen.findByText("These details are no longer kept.")).toBeInTheDocument();
});
