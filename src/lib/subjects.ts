import { Subject } from "../api";

export const SUBJECTS: readonly Subject[] = ["cs", "chem", "math", "physics"];

export const SUBJECT_NAMES: Record<Subject, string> = {
  cs: "Computer Science",
  chem: "Chemistry",
  math: "Math",
  physics: "Physics",
};

/** Where space is tight, such as the chat list. */
export const SUBJECT_SHORT_NAMES: Record<Subject, string> = {
  ...SUBJECT_NAMES,
  cs: "CS",
};
