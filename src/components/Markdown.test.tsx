import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { API_BASE_URL } from "../api";
import { Markdown } from "./Markdown";

describe("citations in answers", () => {
  const citation = (source: string, page = 0) => ({
    source,
    page,
    chunk_id: source,
    snippet: "",
    score: 1,
  });
  const citations = [citation("Phenol.pdf", 12), citation("notes.md")];

  it("link to the source", () => {
    render(
      <Markdown citations={citations}>
        {"It is acidic. [Source 1] So is this [Source 1, 2]."}
      </Markdown>,
    );
    const [first, second] = screen.getAllByRole("link", { name: "Source 1: Phenol.pdf, p. 12" });
    expect(first).toHaveTextContent(/^1$/);
    expect(first.getAttribute("href")).toMatch(/Phenol\.pdf\/file#page=12$/);
    expect(second).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Source 2: notes.md" })).toBeInTheDocument();
    expect(screen.queryByText(/\[Source/)).toBeNull();
  });

  it("stay as text in code, and when there is no such source", () => {
    render(<Markdown citations={citations}>{"`[Source 1]` and [Source 7]"}</Markdown>);
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText("[Source 1]").tagName).toBe("CODE");
    expect(screen.getByText(/\[Source 7\]/)).toBeInTheDocument();
  });
});

describe("images in answers", () => {
  it("loads drawings from the app's own backend", () => {
    render(<Markdown>{"![Ethanol](/v1/structures.svg?smiles=CCO)"}</Markdown>);
    expect(screen.getByRole("img", { name: "Ethanol" })).toHaveAttribute(
      "src",
      `${API_BASE_URL}/v1/structures.svg?smiles=CCO`,
    );
  });

  it("never contacts another server", () => {
    render(<Markdown>{"![A cat](https://example.org/cat.png) ![x](//example.org/v1/a)"}</Markdown>);
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.getByText("[image: A cat]")).toBeInTheDocument();
  });
});
