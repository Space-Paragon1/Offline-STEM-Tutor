import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import { HEALTH, jsonResponse, mockFetch, MODELS } from "../test/mockBackend";
import { ModelsPanel } from "./ModelsPanel";

const NO_MODEL = {
  ...HEALTH,
  llm: { provider: "llama_cpp", ready: false, error: "Model file not found", model: "m.gguf" },
};

describe("ModelsPanel", () => {
  it("downloads a model and shows its progress until it is in use", async () => {
    let polls = 0;
    const [small, big] = MODELS.models;
    const state = (status: string, received: number, installed = false) => ({
      ...MODELS,
      models: [small, { ...big, installed, active: installed }],
      download: {
        model_id: "big",
        status,
        received_bytes: received,
        total_bytes: 2_400_000_000,
        error: null,
      },
    });
    const { calls } = mockFetch({
      "GET /v1/models": () => {
        polls++;
        if (polls === 1) return jsonResponse(MODELS);
        return jsonResponse(polls === 2 ? state("downloading", 1.2e9) : state("done", 2.4e9, true));
      },
      "POST /v1/models/download": () => jsonResponse(state("downloading", 0), 202),
    });
    const onChanged = vi.fn();
    const user = userEvent.setup();
    render(<ModelsPanel setup onClose={() => undefined} onChanged={onChanged} />);

    await user.click(await screen.findByRole("button", { name: "Download Big model" }));
    expect(calls.find((c) => c.method === "POST")!.body).toEqual({ id: "big" });
    expect(await screen.findByText(/\(50%\)/, {}, { timeout: 3000 })).toBeInTheDocument();
    expect(
      await screen.findByText(/Big model is installed and in use/, {}, { timeout: 3000 }),
    ).toBeInTheDocument();
    expect(onChanged).toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Start learning" })).toBeInTheDocument();
  });

  it("switches and deletes installed models", async () => {
    const [small, big] = MODELS.models;
    const installed = {
      ...MODELS,
      models: [
        { ...small, installed: true },
        { ...big, installed: true, active: true },
      ],
    };
    const { calls } = mockFetch({
      "GET /v1/models": () => jsonResponse(installed),
      "POST /v1/models/activate": () => jsonResponse(installed),
      "DELETE /v1/models/small.gguf": () => jsonResponse(MODELS),
    });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const user = userEvent.setup();
    render(<ModelsPanel setup={false} onClose={() => undefined} onChanged={() => undefined} />);
    await user.click(await screen.findByRole("button", { name: "Use Small model" }));
    expect(calls[calls.length - 1]).toMatchObject({
      method: "POST",
      body: { filename: "small.gguf" },
    });
    // The model in use can't be deleted.
    expect(screen.queryByRole("button", { name: "Delete Big model" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Delete Small model" }));
    await waitFor(() => expect(calls[calls.length - 1].method).toBe("DELETE"));
  });

  it("reports a failed download and a missing runtime", async () => {
    mockFetch({
      "GET /v1/models": () =>
        jsonResponse({
          ...MODELS,
          runtime_installed: false,
          download: {
            model_id: "big",
            status: "failed",
            received_bytes: 5,
            total_bytes: 10,
            error: "Not enough disk space",
          },
        }),
    });
    render(<ModelsPanel setup={false} onClose={() => undefined} onChanged={() => undefined} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Not enough disk space");
    expect(screen.getByText(/runtime isn't installed/)).toBeInTheDocument();
  });

  it("opens by itself on a first run, once", async () => {
    localStorage.clear();
    mockFetch({
      "GET /v1/health": () => jsonResponse(NO_MODEL),
      "GET /v1/conversations": () => jsonResponse([]),
      "GET /v1/models": () => jsonResponse(MODELS),
    });
    const user = userEvent.setup();
    const { unmount } = render(<App />);
    expect(await screen.findByRole("dialog", { name: "Set up your tutor" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Skip for now" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    unmount();

    render(<App />);
    expect(await screen.findByText(/Model unavailable/)).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    localStorage.clear();
  });
});
