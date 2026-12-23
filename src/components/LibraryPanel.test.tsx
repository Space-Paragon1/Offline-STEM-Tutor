import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { DOCS, jsonResponse, mockFetch } from "../test/mockBackend";
import { LibraryPanel } from "./LibraryPanel";

const renderPanel = () =>
  render(<LibraryPanel onClose={() => undefined} onChanged={() => undefined} />);

describe("LibraryPanel", () => {
  it("only lists and opens documents in classroom mode", async () => {
    mockFetch({ "GET /v1/documents": () => jsonResponse(DOCS) });
    render(<LibraryPanel onClose={() => undefined} onChanged={() => undefined} readOnly />);
    expect(await screen.findByRole("link", { name: "phenol.pdf" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Choose files" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Remove phenol.pdf" })).toBeNull();
    expect(screen.getByRole("checkbox", { name: "Search phenol.pdf" })).toBeDisabled();
  });

  it("switches a document off without deleting it", async () => {
    const { calls } = mockFetch({
      "GET /v1/documents": () => jsonResponse(DOCS),
      "PATCH /v1/documents/phenol.pdf": () => jsonResponse({ ...DOCS[0], enabled: false }),
    });
    const user = userEvent.setup();
    renderPanel();
    const box = await screen.findByRole("checkbox", { name: "Search phenol.pdf" });
    expect(box).toBeChecked();
    await user.click(box);
    await waitFor(() => expect(box).not.toBeChecked());
    expect(calls[calls.length - 1]).toMatchObject({ method: "PATCH", body: { enabled: false } });
  });

  it("offers no delete button for notes from packs", async () => {
    mockFetch({ "GET /v1/documents": () => jsonResponse(DOCS) });
    renderPanel();
    expect(await screen.findByRole("button", { name: "Remove phenol.pdf" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Remove intro-cs/ })).toBeNull();
    expect(screen.getByText("from pack")).toBeInTheDocument();
  });

  it("shows how far indexing has got", async () => {
    let finish: (r: Response) => void = () => undefined;
    mockFetch({
      "GET /v1/documents": () => jsonResponse(DOCS),
      "POST /v1/documents": () => new Promise<Response>((resolve) => (finish = resolve)),
      "GET /v1/documents/progress": () =>
        jsonResponse({
          active: true,
          stage: "reading",
          done: 1,
          total: 4,
          current: "book.pdf",
        }),
    });
    const user = userEvent.setup();
    renderPanel();
    await screen.findByText("phenol.pdf");
    await user.upload(
      screen.getByTestId("library-file-input"),
      new File(["x"], "book.pdf", { type: "application/pdf" }),
    );
    expect(await screen.findByText("Reading book.pdf (2 of 4)")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("value", "0.25");
    finish(jsonResponse({ documents: DOCS, chunks: 4 }, 201));
    await waitFor(() => expect(screen.queryByRole("progressbar")).toBeNull());
  });
});
