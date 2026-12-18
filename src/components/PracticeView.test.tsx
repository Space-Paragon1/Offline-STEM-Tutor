import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { answerResult, QUESTIONS, SKILLS } from "../test/learningFixtures";
import { jsonResponse, mockFetch } from "../test/mockBackend";
import { PracticeView } from "./PracticeView";

function backend() {
  return mockFetch({
    "GET /v1/skills": () => jsonResponse(SKILLS),
    "POST /v1/quiz": () => jsonResponse({ questions: QUESTIONS }),
    "POST /v1/quiz/answer": (_url, init) => {
      const { question_id, answer } = JSON.parse(String(init?.body));
      const right = question_id === "cs-lifo" ? answer === "0" : answer.startsWith("18");
      return jsonResponse(answerResult(right));
    },
  });
}

describe("PracticeView", () => {
  it("runs a quiz from setup to summary", async () => {
    const { calls } = backend();
    const onShowProgress = vi.fn();
    const user = userEvent.setup();
    render(<PracticeView subject="cs" initialSkill={null} onShowProgress={onShowProgress} />);

    await screen.findByRole("option", { name: "Data structures" });
    await user.selectOptions(screen.getByLabelText("What to practise"), "data-structures");
    await user.click(screen.getByRole("button", { name: "Start practice" }));

    // Question 1: multiple choice, answered correctly.
    expect(await screen.findByText("Question 1 of 2 · Data structures")).toBeInTheDocument();
    const check = screen.getByRole("button", { name: "Check answer" });
    expect(check).toBeDisabled();
    await user.click(screen.getByRole("radio", { name: /Stack/ }));
    await user.click(check);
    expect(await screen.findByText("✓ Correct")).toBeInTheDocument();
    expect(screen.getByText("Data structures mastery 20% → 45%")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Queue/ })).toBeDisabled();

    // Question 2: numeric, answered wrongly.
    await user.click(screen.getByRole("button", { name: "Next question" }));
    expect(screen.getByText("g/mol")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Your answer"), "17{Enter}");
    expect(await screen.findByText("✗ Not quite")).toBeInTheDocument();
    expect(screen.getByText("18.02 g/mol")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "See results" }));
    expect(screen.getByRole("heading", { name: "1 of 2 correct" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "See progress" }));
    expect(onShowProgress).toHaveBeenCalled();

    const quiz = calls.find((c) => c.path === "/v1/quiz")!;
    expect(quiz.body).toEqual({ subject: "cs", skill_id: "data-structures", count: 5 });
    const answers = calls.filter((c) => c.path === "/v1/quiz/answer").map((c) => c.body);
    expect(answers).toEqual([
      { question_id: "cs-lifo", answer: "0" },
      { question_id: "gen:molar-mass:H2O", answer: "17" },
    ]);
  });

  it("starts straight away when opened for a skill", async () => {
    const { calls } = backend();
    render(
      <PracticeView subject="cs" initialSkill="complexity" autoStart onShowProgress={() => {}} />,
    );
    expect(await screen.findByText(/Question 1 of 2/)).toBeInTheDocument();
    const quizCalls = calls.filter((c) => c.path === "/v1/quiz");
    expect(quizCalls).toHaveLength(1);
    expect(quizCalls[0].body).toMatchObject({ skill_id: "complexity" });
  });

  it("says so when a skill has no questions", async () => {
    mockFetch({
      "GET /v1/skills": () => jsonResponse(SKILLS),
      "POST /v1/quiz": () => jsonResponse({ questions: [] }),
    });
    const user = userEvent.setup();
    render(<PracticeView subject="cs" initialSkill={null} onShowProgress={() => {}} />);
    await user.click(screen.getByRole("button", { name: "Start practice" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("no questions");
  });
});
