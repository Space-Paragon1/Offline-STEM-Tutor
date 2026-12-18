import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { PROGRESS } from "../test/learningFixtures";
import { jsonResponse, mockFetch } from "../test/mockBackend";
import { ProgressView } from "./ProgressView";

describe("ProgressView", () => {
  it("shows stats, the suggestion and every skill", async () => {
    mockFetch({ "GET /v1/progress": () => jsonResponse(PROGRESS) });
    const onPractice = vi.fn();
    const user = userEvent.setup();
    render(<ProgressView subject="cs" onPractice={onPractice} />);

    expect(await screen.findByText("1 / 3")).toBeInTheDocument();
    expect(screen.getByText("78%")).toBeInTheDocument();
    expect(screen.getByText("3 days")).toBeInTheDocument();
    expect(screen.getByText("Recursion is due for review.")).toBeInTheDocument();

    const skills = within(screen.getByRole("list", { name: "Skills" })).getAllByRole("listitem");
    expect(skills).toHaveLength(3);
    expect(within(skills[0]).getByText("Mastered")).toBeInTheDocument();
    expect(within(skills[0]).getByRole("progressbar")).toHaveAttribute("aria-valuenow", "96");
    expect(within(skills[1]).getByText("Review due")).toBeInTheDocument();
    expect(within(skills[1]).getByText(/1\/3 correct · Due now/)).toBeInTheDocument();
    expect(within(skills[2]).getByRole("button", { name: "Practise Hash tables" })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "Start" }));
    expect(onPractice).toHaveBeenLastCalledWith("recursion");
    await user.click(screen.getByRole("button", { name: "Practise Data structures" }));
    expect(onPractice).toHaveBeenLastCalledWith("data-structures");
  });

  it("asks before resetting progress", async () => {
    let progress = PROGRESS;
    const { calls } = mockFetch({
      "GET /v1/progress": () => jsonResponse(progress),
      "DELETE /v1/progress": () => {
        progress = { ...PROGRESS, attempts: 0, correct: 0, accuracy: null, streak_days: 0 };
        return new Response(null, { status: 204 });
      },
    });
    const confirm = vi
      .spyOn(window, "confirm")
      .mockReturnValueOnce(false)
      .mockReturnValueOnce(true);
    const user = userEvent.setup();
    render(<ProgressView subject="cs" onPractice={() => {}} />);

    const reset = await screen.findByRole("button", { name: "Reset progress" });
    await user.click(reset);
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);

    await user.click(reset);
    await waitFor(() => expect(screen.getByText("0 days")).toBeInTheDocument());
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("button", { name: "Reset progress" })).toBeNull();
  });
});
