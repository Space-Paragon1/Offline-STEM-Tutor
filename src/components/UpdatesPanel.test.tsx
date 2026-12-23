import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useUpdates } from "../hooks/useUpdates";
import { checkForUpdate, installUpdate } from "../lib/updates";
import { UpdatesPanel } from "./UpdatesPanel";

vi.mock("../lib/updates", () => ({
  RELEASES_URL: "https://example.test/releases",
  checkForUpdate: vi.fn(),
  installUpdate: vi.fn(),
}));
const check = vi.mocked(checkForUpdate);
const install = vi.mocked(installUpdate);

function App() {
  return <UpdatesPanel updates={useUpdates()} version="0.9.0" onClose={() => undefined} />;
}

beforeEach(() => {
  localStorage.clear();
  vi.resetAllMocks();
  window.__STEM_TUTOR_UPDATES__ = true;
});
afterEach(() => {
  delete window.__STEM_TUTOR_UPDATES__;
});

describe("updates", () => {
  it("offers a new version, and installs it only when asked", async () => {
    check.mockResolvedValue("0.9.1");
    install.mockImplementation((onProgress) => {
      onProgress(40);
      return new Promise(() => undefined);
    });
    render(<App />);
    expect(await screen.findByText("Version 0.9.1 is ready to install.")).toBeInTheDocument();
    expect(install).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Install and restart" }));
    expect(screen.getByText("Downloading version 0.9.1: 40%")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Look for updates" })).toBeDisabled();
  });

  it("stays quiet when the computer is offline at the start, but not when asked", async () => {
    check.mockRejectedValue("no network");
    render(<App />);
    expect(check).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Look for updates" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't look for updates");
  });

  it("remembers not to look by itself", async () => {
    check.mockResolvedValue(null);
    const { unmount } = render(<App />);
    await userEvent.click(screen.getByRole("checkbox"));
    unmount();
    check.mockClear();
    render(<App />);
    expect(screen.getByRole("checkbox")).not.toBeChecked();
    expect(check).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Look for updates" }));
    expect(await screen.findByText(/You have the newest version/)).toBeInTheDocument();
  });

  it("says why an update failed", async () => {
    check.mockResolvedValue("0.9.1");
    install.mockRejectedValue("signature mismatch");
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Install and restart" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("signature mismatch");
  });

  it("does nothing in a build that can't update itself", () => {
    delete window.__STEM_TUTOR_UPDATES__;
    render(<App />);
    expect(check).not.toHaveBeenCalled();
  });
});
