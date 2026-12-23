import { FormEvent, ReactNode, useCallback, useEffect, useRef, useState } from "react";
import {
  answerQuestion,
  AnswerResult,
  listSkills,
  QuizQuestion,
  Skill,
  SkillProgress,
  startQuiz,
  Subject,
  writeQuiz,
} from "../api";
import { percent } from "../lib/format";
import { MasteryBar } from "./MasteryBar";

type Props = {
  subject: Subject;
  /** Skill to practise; null for a smart mix of due and weak skills. */
  initialSkill: string | null;
  /** Start straight away instead of showing the setup screen. */
  autoStart?: boolean;
  onShowProgress: () => void;
  /** Shown above the setup screen. */
  intro?: ReactNode;
};

type Attempt = { question: QuizQuestion; answer: string; result: AnswerResult };

type Phase =
  | { name: "setup" }
  | { name: "loading" }
  | { name: "question"; questions: QuizQuestion[]; index: number; result: AnswerResult | null }
  | { name: "summary"; questions: QuizQuestion[] };

// The "What to practise" choice that has the model write questions.
const WRITE = "write:";
const LETTERS = "ABCDEF";
// Already said by the ✓/✗ heading, so not repeated underneath.
const GENERIC_FEEDBACK = new Set(["Correct.", "Not quite."]);

export function PracticeView({
  subject,
  initialSkill,
  autoStart = false,
  onShowProgress,
  intro,
}: Props) {
  const [skills, setSkills] = useState<Skill[]>([]);
  const [skillId, setSkillId] = useState<string>(initialSkill ?? "");
  const [topic, setTopic] = useState("");
  const [count, setCount] = useState(5);
  const [phase, setPhase] = useState<Phase>(autoStart ? { name: "loading" } : { name: "setup" });
  const [answer, setAnswer] = useState("");
  const [attempts, setAttempts] = useState<Attempt[]>([]);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const nextRef = useRef<HTMLButtonElement>(null);
  const inputRef = useRef<HTMLInputElement & HTMLTextAreaElement>(null);

  useEffect(() => {
    let cancelled = false;
    listSkills(subject)
      .then((list) => !cancelled && setSkills(list))
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [subject]);

  const writing = skillId === WRITE;
  const skillName = (id: string) =>
    id === "ai-written"
      ? `Written by the model: ${topic}`
      : (skills.find((s) => s.id === id)?.name ?? id);

  const start = useCallback(async () => {
    setPhase({ name: "loading" });
    setAttempts([]);
    setAnswer("");
    setError("");
    try {
      const { questions } = writing
        ? await writeQuiz({ subject, topic: topic.trim(), count })
        : await startQuiz({ subject, skill_id: skillId || null, count });
      if (questions.length === 0) {
        setError("There are no questions for this skill yet.");
        setPhase({ name: "setup" });
        return;
      }
      setPhase({ name: "question", questions, index: 0, result: null });
    } catch (e) {
      setError((e as Error).message);
      setPhase({ name: "setup" });
    }
  }, [subject, skillId, count, writing, topic]);

  // Auto-start once, when opened from the Progress screen.
  const autoStarted = useRef(false);
  useEffect(() => {
    if (!autoStart || autoStarted.current) return;
    autoStarted.current = true;
    void start();
  }, [autoStart, start]);

  const current = phase.name === "question" ? phase.questions[phase.index] : null;
  const answered = phase.name === "question" && phase.result !== null;

  useEffect(() => {
    if (answered) nextRef.current?.focus();
    else inputRef.current?.focus();
  }, [answered, current?.id]);

  async function submit(e?: FormEvent) {
    e?.preventDefault();
    if (phase.name !== "question" || !current || answered || !answer.trim()) return;
    setSubmitting(true);
    setError("");
    try {
      const result = await answerQuestion(current.id, answer);
      setAttempts((prev) => [...prev, { question: current, answer, result }]);
      setPhase({ ...phase, result });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  function next() {
    if (phase.name !== "question") return;
    setAnswer("");
    if (phase.index + 1 < phase.questions.length) {
      setPhase({ ...phase, index: phase.index + 1, result: null });
    } else {
      setPhase({ name: "summary", questions: phase.questions });
    }
  }

  // --- Setup -----------------------------------------------------------------
  if (phase.name === "setup" || phase.name === "loading") {
    return (
      <>
        {intro}
        <div className="panel practiceSetup">
          <h2>Practice</h2>
          <p className="muted">
            Auto-graded questions. Each answer updates your mastery and schedules your next review.
          </p>
          <label className="field">
            <span>What to practise</span>
            <select
              className="select"
              value={skillId}
              onChange={(e) => {
                setSkillId(e.target.value);
                if (e.target.value === WRITE) setCount((n) => Math.min(n, 5));
              }}
            >
              <option value="">Smart mix: due and weakest skills first</option>
              {skills.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
              <option value={WRITE}>Any topic: questions written by the model</option>
            </select>
          </label>
          {writing ? (
            <>
              <label className="field">
                <span>Topic</span>
                <input
                  className="input"
                  value={topic}
                  maxLength={200}
                  placeholder="e.g. hash collisions"
                  aria-describedby="write-note"
                  onChange={(e) => setTopic(e.target.value)}
                />
              </label>
              <p id="write-note" className="muted small">
                The model checks its own questions, but it can still be wrong, so these don&apos;t
                change your mastery. Writing them can take a few minutes on a slow computer.
              </p>
            </>
          ) : null}
          <label className="field">
            <span>Questions</span>
            <select
              className="select"
              value={count}
              onChange={(e) => setCount(Number(e.target.value))}
            >
              {(writing ? [1, 3, 5] : [3, 5, 10]).map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
          {error ? (
            <p className="error" role="alert">
              {error}
            </p>
          ) : null}
          <button
            className="button primary"
            onClick={() => void start()}
            disabled={phase.name === "loading" || (writing && topic.trim().length < 2)}
          >
            {phase.name === "loading"
              ? writing
                ? "Writing questions…"
                : "Preparing…"
              : "Start practice"}
          </button>
        </div>
      </>
    );
  }

  // --- Summary ---------------------------------------------------------------
  if (phase.name === "summary") {
    const correct = attempts.filter((a) => a.result.correct).length;
    const bySkill = new Map<string, { before: number; after: SkillProgress }>();
    for (const a of attempts) {
      if (!a.result.skill || a.result.mastery_before === null) continue;
      const prev = bySkill.get(a.question.skill_id);
      bySkill.set(a.question.skill_id, {
        before: prev?.before ?? a.result.mastery_before,
        after: a.result.skill,
      });
    }
    return (
      <div className="panel">
        <h2>
          {correct} of {attempts.length} correct
        </h2>
        <ul className="skillChanges">
          {[...bySkill.entries()].map(([id, { before, after }]) => (
            <li key={id}>
              <div className="skillChangeHead">
                <strong>{after.name}</strong>
                <span className="muted">
                  {percent(before)} → {percent(after.mastery)}
                </span>
              </div>
              <MasteryBar
                value={after.mastery}
                label={`${after.name} mastery`}
                status={after.status}
              />
            </li>
          ))}
        </ul>
        <div className="actions">
          <button className="button primary" onClick={() => void start()}>
            Practise again
          </button>
          <button className="button" onClick={onShowProgress}>
            See progress
          </button>
        </div>
      </div>
    );
  }

  // --- Question --------------------------------------------------------------
  const q = current!;
  const result = phase.result;
  return (
    <div className="panel question">
      <div className="questionHead">
        <span className="muted small">
          Question {phase.index + 1} of {phase.questions.length} · {skillName(q.skill_id)}
        </span>
        <div
          className="quizProgress"
          aria-hidden
          style={{ ["--done" as string]: `${(phase.index / phase.questions.length) * 100}%` }}
        />
      </div>
      <h2 className="prompt">{q.prompt}</h2>

      <form onSubmit={submit}>
        {q.kind === "multiple_choice" && q.options ? (
          <fieldset className="options" disabled={answered}>
            <legend className="visuallyHidden">Choose one answer</legend>
            {q.options.map((opt, i) => {
              const chosen = answer === String(i);
              const state = !result
                ? ""
                : opt === result.expected
                  ? "right"
                  : chosen
                    ? "wrong"
                    : "";
              return (
                <label key={opt} className={`option ${chosen ? "chosen" : ""} ${state}`}>
                  <input
                    type="radio"
                    name="answer"
                    value={i}
                    checked={chosen}
                    onChange={() => setAnswer(String(i))}
                    ref={i === 0 ? inputRef : undefined}
                  />
                  <span className="optionLetter" aria-hidden>
                    {LETTERS[i]}
                  </span>
                  <span>{opt}</span>
                </label>
              );
            })}
          </fieldset>
        ) : q.kind === "numeric" ? (
          <label className="numericAnswer">
            <span className="visuallyHidden">Your answer</span>
            <input
              ref={inputRef}
              className="input"
              inputMode="decimal"
              autoComplete="off"
              value={answer}
              onChange={(e) => setAnswer(e.target.value)}
              disabled={answered}
              placeholder={q.unit ? `e.g. 1.25 ${q.unit}` : "Your answer"}
              aria-label="Your answer"
            />
            {q.unit ? <span className="unit">{q.unit}</span> : null}
          </label>
        ) : (
          <textarea
            ref={inputRef}
            className="input"
            rows={4}
            value={answer}
            onChange={(e) => setAnswer(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) void submit();
            }}
            disabled={answered}
            placeholder="Explain in a sentence or two (Ctrl+Enter to submit)"
            aria-label="Your answer"
          />
        )}

        {!result ? (
          <button className="button primary" type="submit" disabled={!answer.trim() || submitting}>
            {submitting ? "Checking…" : "Check answer"}
          </button>
        ) : null}
      </form>

      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}

      {result ? (
        <div className={`feedback ${result.correct ? "right" : "wrong"}`} role="status">
          <p className="feedbackTitle">{result.correct ? "✓ Correct" : "✗ Not quite"}</p>
          {result.feedback && !GENERIC_FEEDBACK.has(result.feedback) ? (
            <p>{result.feedback}</p>
          ) : null}
          {!result.correct || q.kind === "short_answer" ? (
            <p>
              <strong>{q.kind === "short_answer" ? "A good answer: " : "Answer: "}</strong>
              {result.expected}
            </p>
          ) : null}
          {result.explanation ? <p className="muted">{result.explanation}</p> : null}
          {result.skill && result.mastery_before !== null ? (
            <div className="masteryChange">
              <span className="small">
                {result.skill.name} mastery {percent(result.mastery_before)} →{" "}
                {percent(result.skill.mastery)}
              </span>
              <MasteryBar
                value={result.skill.mastery}
                label={`${result.skill.name} mastery`}
                status={result.skill.status}
              />
            </div>
          ) : (
            <p className="muted small">
              Written by the local model, so this doesn&apos;t change your mastery.
            </p>
          )}
          <button ref={nextRef} className="button primary" onClick={next}>
            {phase.index + 1 < phase.questions.length ? "Next question" : "See results"}
          </button>
        </div>
      ) : null}
    </div>
  );
}
