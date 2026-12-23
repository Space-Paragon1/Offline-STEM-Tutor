import { describe, expect, it } from "vitest";
import { formatDue, formatDueDate, formatSize, parseStep, percent, routeLabel } from "./format";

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

describe("tutoring steps", () => {
  it.each([
    ["hint:1/5", "Hint 1 of 4"],
    ["hint:5/5", "Full solution"],
    ["socratic:2/4", "Socratic · round 2"],
    ["socratic:4/4", "Socratic · full answer"],
    ["llm", "Local model"],
  ])("routeLabel(%s) = %s", (route, label) => {
    expect(routeLabel(route)).toBe(label);
  });

  it("ignores other routes", () => {
    expect(parseStep("tool:ph")).toBeNull();
    expect(parseStep(undefined)).toBeNull();
  });
});

it.each([
  [12, "12 B"],
  [2048, "2 KB"],
  [491_400_032, "491.4 MB"],
  [2_393_231_072, "2.4 GB"],
])("formatSize(%s) = %s", (bytes, text) => {
  expect(formatSize(bytes)).toBe(text);
});

describe("formatDueDate", () => {
  it("is not late until the day is over", () => {
    expect(formatDueDate("2030-01-31", new Date(2030, 0, 31, 23, 59))).toMatch(/^Due /);
    expect(formatDueDate("2030-01-31", new Date(2030, 1, 1))).toMatch(/^Was due /);
  });
});
