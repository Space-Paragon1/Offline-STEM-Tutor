import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Conversation } from "../api";
import { Sidebar } from "./Sidebar";

const CHAT: Conversation = {
  id: "c1",
  title: "Sorting",
  subject: "cs",
  mode: "explain",
  created_at: "2026-12-17T10:00:00Z",
  updated_at: "2026-12-17T10:00:00Z",
  message_count: 2,
};

function setup() {
  const onRename = vi.fn();
  const noop = () => undefined;
  render(
    <Sidebar
      view="chat"
      open={false}
      onView={noop}
      conversations={[CHAT]}
      activeId={null}
      disabled={false}
      onNew={noop}
      onSelect={noop}
      onDelete={noop}
      onRename={onRename}
      onOpenLibrary={noop}
      onOpenModels={noop}
      documentCount={0}
    />,
  );
  return { onRename, user: userEvent.setup() };
}

describe("renaming a chat", () => {
  it("saves once with Enter", async () => {
    const { onRename, user } = setup();
    await user.click(screen.getByRole("button", { name: 'Rename "Sorting"' }));
    await user.clear(screen.getByLabelText("Chat title"));
    await user.type(screen.getByLabelText("Chat title"), "  Merge sort {Enter}");
    expect(onRename).toHaveBeenCalledTimes(1);
    expect(onRename).toHaveBeenCalledWith("c1", "Merge sort");
  });

  it("keeps the title on Escape, or when nothing or an empty title was typed", async () => {
    const { onRename, user } = setup();
    for (const keys of ["x{Escape}", "{Enter}", "{Backspace}{Enter}"]) {
      await user.click(screen.getByRole("button", { name: 'Rename "Sorting"' }));
      await user.type(screen.getByLabelText("Chat title"), keys, {
        initialSelectionStart: 0,
        initialSelectionEnd: keys.startsWith("{B") ? 7 : 0,
      });
      expect(await screen.findByRole("button", { name: /^Sorting/ })).toBeInTheDocument();
    }
    expect(onRename).not.toHaveBeenCalled();
  });
});
