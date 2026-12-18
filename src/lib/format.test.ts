import { describe, expect, it } from "vitest";
import { formatDue, percent } from "./format";

const NOW = Date.parse("2026-12-10T12:00:00Z");

describe("formatDue", () => {
  it.each([
    [null, "Not started"],
    ["2026-12-10T11:00:00Z", "Due now"],
    ["2026-12-11T06:00:00Z", "Review tomorrow"],
    ["2026-12-14T12:00:00Z", "Review in 4 days"],
    ["2027-06-10T12:00:00Z", "Review in 6 months"],
  ])("formatDue(%s) = %s", (iso, text) => {
    expect(formatDue(iso, NOW)).toBe(text);
  });
});

describe("percent", () => {
  it("rounds and handles missing values", () => {
    expect(percent(0.456)).toBe("46%");
    expect(percent(null)).toBe("–");
  });
});
