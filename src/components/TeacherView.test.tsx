import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { ClassReport } from "../api";
import { jsonResponse, mockFetch } from "../test/mockBackend";
import { AssignmentList } from "./AssignmentList";
import { TeacherView } from "./TeacherView";

const skill = {
  subject: "cs" as const,
  pack: "intro-cs",
  has_questions: true,
  students: null,
  mastered: null,
  mastery: null,
  accuracy: null,
};
const REPORT: ClassReport = {
  students: 5,
  answers: 42,
  min_group: 3,
  active_days: 30,
  skills: [
    {
      ...skill,
      skill_id: "recursion",
      name: "Recursion",
      students: 4,
      mastered: 1,
      mastery: 0.6,
      accuracy: 0.75,
    },
    { ...skill, skill_id: "sorting", name: "Sorting" },
    { ...skill, skill_id: "hashing", name: "Hash tables", students: 0 },
  ],
  assignments: [
    { id: "a1", title: "Week 1", goal: 3, due: null, skills: ["Recursion"], finished: 2 },
  ],
};
const PACKS = [{ id: "intro-cs", name: "Introduction to CS" }];

describe("TeacherView", () => {
  it("asks for the code, and says when it is wrong", async () => {
    let open = false;
    mockFetch({
      "GET /v1/packs": () => jsonResponse(PACKS),
      "GET /v1/teacher/class": () =>
        open
          ? jsonResponse(REPORT)
          : jsonResponse({ detail: "Enter the teacher code first." }, 401),
      "POST /v1/teacher/login": (_url, init) => {
        open = String(init?.body).includes("good-code");
        return open
          ? new Response(null, { status: 204 })
          : jsonResponse({ detail: "That isn't the teacher code." }, 403);
      },
    });
    const user = userEvent.setup();
    render(<TeacherView subject="cs" />);
    const input = await screen.findByLabelText("Teacher code");
    await user.type(input, "bad{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("That isn't the teacher code.");
    await user.clear(input);
    await user.type(input, "good-code{Enter}");
    expect(await screen.findByText("42")).toBeInTheDocument();
  });

  it("shows class totals, and says why a number is missing", async () => {
    mockFetch({
      "GET /v1/packs": () => jsonResponse(PACKS),
      "GET /v1/teacher/class": () => jsonResponse(REPORT),
    });
    render(<TeacherView subject="cs" />);
    const list = await screen.findByRole("list", { name: "Class skills" });
    const [recursion, sorting, hashing] = within(list).getAllByRole("listitem");
    expect(recursion).toHaveTextContent("60% average mastery · 75% right · 1 of 4 students");
    expect(sorting).toHaveTextContent("Fewer than 3 students have tried this");
    expect(hashing).toHaveTextContent("Nobody has tried this yet");
    expect(screen.getByText(/2 of 5 students finished/)).toBeInTheDocument();
  });

  it("assigns the chosen skills of a pack, and removes an assignment", async () => {
    const { calls } = mockFetch({
      "GET /v1/packs": () => jsonResponse(PACKS),
      "GET /v1/teacher/class": () => jsonResponse(REPORT),
      "POST /v1/teacher/assignments": () => jsonResponse(REPORT, 201),
      "DELETE /v1/teacher/assignments/a1": () => jsonResponse({ ...REPORT, assignments: [] }),
    });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const user = userEvent.setup();
    render(<TeacherView subject="cs" />);
    await user.selectOptions(await screen.findByLabelText("Assign a curriculum pack"), "intro-cs");
    await user.click(screen.getByRole("checkbox", { name: "Sorting" }));
    await user.type(screen.getByLabelText("Due (optional)"), "2030-01-31");
    await user.click(screen.getByRole("button", { name: "Assign to the class" }));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      title: "Introduction to CS",
      skill_ids: ["recursion", "hashing"],
      goal: 3,
      due: "2030-01-31",
    });
    await user.click(await screen.findByRole("button", { name: "Remove Week 1" }));
    expect(await screen.findByText("Nothing assigned yet.")).toBeInTheDocument();
  });
});

describe("AssignmentList", () => {
  it("shows the student's progress and starts practice", async () => {
    const skills = [
      { skill_id: "recursion", name: "Recursion", subject: "cs", correct: 1, goal: 3 },
    ];
    mockFetch({
      "GET /v1/assignments": () =>
        jsonResponse([{ id: "a", title: "Week 1", due: null, done: false, skills }]),
    });
    const onPractice = vi.fn();
    render(<AssignmentList onPractice={onPractice} />);
    expect(await screen.findByText("1 of 3 right")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Practise Recursion for Week 1" }));
    expect(onPractice).toHaveBeenCalledWith(expect.objectContaining({ skill_id: "recursion" }));
  });
});
