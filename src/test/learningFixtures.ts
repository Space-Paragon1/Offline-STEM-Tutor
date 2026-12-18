import type { AnswerResult, Progress, QuizQuestion, SkillProgress } from "../api";

export const SKILLS = [
  {
    id: "data-structures",
    name: "Data structures",
    subject: "cs",
    description: "",
    pack: "intro-cs",
    questions: 4,
    generated: false,
  },
  {
    id: "complexity",
    name: "Time complexity",
    subject: "cs",
    description: "",
    pack: "intro-cs",
    questions: 3,
    generated: true,
  },
];

export const QUESTIONS: QuizQuestion[] = [
  {
    id: "cs-lifo",
    skill_id: "data-structures",
    kind: "multiple_choice",
    prompt: "Which data structure is last in, first out (LIFO)?",
    options: ["Stack", "Queue", "Linked list", "Heap"],
    unit: null,
  },
  {
    id: "gen:molar-mass:H2O",
    skill_id: "data-structures",
    kind: "numeric",
    prompt: "What is the molar mass of H2O?",
    options: null,
    unit: "g/mol",
  },
];

export function skillProgress(overrides: Partial<SkillProgress> = {}): SkillProgress {
  return {
    skill_id: "data-structures",
    name: "Data structures",
    subject: "cs",
    pack: "intro-cs",
    mastery: 0.2,
    attempts: 0,
    correct: 0,
    accuracy: null,
    due: null,
    status: "new",
    has_questions: true,
    ...overrides,
  };
}

export function answerResult(
  correct: boolean,
  overrides: Partial<AnswerResult> = {},
): AnswerResult {
  return {
    correct,
    score: correct ? 1 : 0,
    feedback: correct ? "Correct." : "Not quite.",
    expected: correct ? "Stack" : "18.02 g/mol",
    explanation: "Because.",
    mastery_before: 0.2,
    skill: skillProgress({
      mastery: correct ? 0.45 : 0.12,
      attempts: 1,
      correct: correct ? 1 : 0,
      status: "learning",
      due: "2026-12-20T12:00:00+00:00",
    }),
    ...overrides,
  };
}

export const PROGRESS: Progress = {
  skills: [
    skillProgress({
      mastery: 0.96,
      attempts: 6,
      correct: 6,
      accuracy: 1,
      status: "mastered",
      due: "2099-01-01T00:00:00+00:00",
    }),
    skillProgress({
      skill_id: "recursion",
      name: "Recursion",
      mastery: 0.31,
      attempts: 3,
      correct: 1,
      accuracy: 1 / 3,
      status: "due",
      due: "2020-01-01T00:00:00+00:00",
    }),
    skillProgress({ skill_id: "hashing", name: "Hash tables", has_questions: false }),
  ],
  attempts: 9,
  correct: 7,
  accuracy: 7 / 9,
  streak_days: 3,
  due_count: 1,
  mastered_count: 1,
  suggestion: { skill_id: "recursion", reason: "Recursion is due for review." },
};
