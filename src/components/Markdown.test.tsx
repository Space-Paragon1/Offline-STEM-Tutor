import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { API_BASE_URL } from "../api";
import { Markdown } from "./Markdown";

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
