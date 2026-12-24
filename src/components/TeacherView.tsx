import { FormEvent, useEffect, useState } from "react";
import {
  ApiError,
  ClassReport,
  createAssignment,
  deleteAssignment,
  getClassReport,
  listPacks,
  NewAssignment,
  Pack,
  Subject,
  teacherLogin,
  teacherLogout,
} from "../api";
import { formatDueDate, percent } from "../lib/format";
import { SUBJECT_NAMES } from "../lib/subjects";
import { MasteryBar } from "./MasteryBar";
import { Stat } from "./Stat";

/** The class as a whole, and what it has been assigned. Needs the teacher's code. */
export function TeacherView({ subject }: { subject: Subject }) {
  const [report, setReport] = useState<ClassReport | null>(null);
  const [packs, setPacks] = useState<Pack[]>([]);
  const [locked, setLocked] = useState(false);
  const [error, setError] = useState("");
  const [generation, setGeneration] = useState(0);

  useEffect(() => {
    let cancelled = false;
    Promise.all([getClassReport(), listPacks()])
      .then(([r, p]) => {
        if (cancelled) return;
        setReport(r);
        setPacks(p);
        setLocked(false);
        setError("");
      })
      .catch((e: Error) => {
        if (cancelled) return;
        if (e instanceof ApiError && e.status === 401) setLocked(true);
        else setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, [generation]);
  const reload = () => setGeneration((g) => g + 1);

  /** Runs a change that answers with the new report. */
  async function change(action: () => Promise<ClassReport>): Promise<boolean> {
    try {
      setReport(await action());
      setError("");
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setLocked(true);
      else setError((e as Error).message);
      return false;
    }
  }

  function remove(id: string, title: string) {
    if (window.confirm(`Remove "${title}" for the whole class?`))
      void change(() => deleteAssignment(id));
  }

  async function logout() {
    await teacherLogout().catch(() => undefined);
    setReport(null);
    reload();
  }

  if (locked) return <Login onDone={reload} />;
  const problem = error ? (
    <p className="error" role="alert">
      {error}
    </p>
  ) : null;
  if (!report) return problem ?? <p className="muted">Loading the class…</p>;

  const few = `Fewer than ${report.min_group} students`;
  const skills = report.skills.filter((s) => s.subject === subject);
  return (
    <div className="progressView">
      {problem}
      <div className="stats two">
        <Stat
          label={`Students practising, last ${report.active_days} days`}
          value={String(report.students)}
        />
        <Stat label="Questions they answered" value={report.answers?.toString() ?? "–"} />
      </div>
      <p className="muted small">
        These are totals for the class, never one student&apos;s results. Numbers about fewer than{" "}
        {report.min_group} students are hidden, because they would give someone away.
      </p>

      <section className="panel assignments" aria-labelledby="class-assignments">
        <h2 id="class-assignments">Assignments</h2>
        {report.assignments.length === 0 ? <p className="muted">Nothing assigned yet.</p> : null}
        {report.assignments.map((a) => (
          <div key={a.id} className="assignment">
            <div className="skillName">
              <strong>{a.title}</strong>
              {a.due ? <span className="muted small">{formatDueDate(a.due)}</span> : null}
              <button
                className="iconButton danger"
                onClick={() => remove(a.id, a.title)}
                aria-label={`Remove ${a.title}`}
              >
                ×
              </button>
            </div>
            <p className="muted small">
              {a.skills.join(", ")} · {a.goal} right in each ·{" "}
              {a.finished === null
                ? few.toLowerCase()
                : `${a.finished} of ${report.students} students finished`}
            </p>
          </div>
        ))}
        <AssignmentForm
          packs={packs}
          report={report}
          onCreate={(body) => change(() => createAssignment(body))}
        />
      </section>

      <h2 className="sectionTitle">{SUBJECT_NAMES[subject]} skills</h2>
      <ul className="skillList" aria-label="Class skills">
        {skills.map((s) => (
          <li key={s.skill_id} className="skillRow">
            <div className="skillInfo">
              <strong>{s.name}</strong>
              {s.mastery !== null ? (
                <MasteryBar value={s.mastery} label={`${s.name}: average mastery`} />
              ) : null}
              <p className="muted small">
                {s.mastery !== null
                  ? `${percent(s.mastery)} average mastery · ${percent(s.accuracy)} right · ` +
                    `${s.mastered} of ${s.students} students mastered it`
                  : s.students === 0
                    ? "Nobody has tried this yet"
                    : `${few} have tried this`}
              </p>
            </div>
          </li>
        ))}
      </ul>

      <div className="actions">
        <button className="button" onClick={reload}>
          Refresh
        </button>
        <button className="button" onClick={() => void logout()}>
          Log out
        </button>
      </div>
    </div>
  );
}

function Login({ onDone }: { onDone: () => void }) {
  const [code, setCode] = useState("");
  const [error, setError] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await teacherLogin(code);
      onDone();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <form className="panel practiceSetup" onSubmit={(e) => void submit(e)}>
      <h2>For teachers</h2>
      <p className="muted">
        Assign practice and see how the class is doing. To get the code, run{" "}
        <code>stem-tutor teacher-code</code> on the computer that runs the tutor.
      </p>
      <label className="field">
        <span>Teacher code</span>
        <input
          className="input"
          value={code}
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          placeholder="xxxx-xxxx-xxxx"
          onChange={(e) => setCode(e.target.value)}
        />
      </label>
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
      <button className="button primary" disabled={!code.trim()}>
        Open
      </button>
    </form>
  );
}

function AssignmentForm(props: {
  packs: Pack[];
  report: ClassReport;
  onCreate: (body: NewAssignment) => Promise<boolean>;
}) {
  const [packId, setPackId] = useState("");
  const [skipped, setSkipped] = useState<string[]>([]);
  const [title, setTitle] = useState("");
  const [goal, setGoal] = useState(3);
  const [due, setDue] = useState("");
  const pack = props.packs.find((p) => p.id === packId);
  const skills = props.report.skills.filter((s) => s.pack === packId && s.has_questions);
  const chosen = skills.map((s) => s.skill_id).filter((id) => !skipped.includes(id));

  function choose(id: string) {
    setPackId(id);
    setSkipped([]);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!pack) return;
    const body = { title: title.trim() || pack.name, skill_ids: chosen, goal, due: due || null };
    if (!(await props.onCreate(body))) return;
    choose("");
    setTitle("");
    setDue("");
  }

  return (
    <form className="assignmentForm" onSubmit={(e) => void submit(e)}>
      <label className="field">
        <span>Assign a curriculum pack</span>
        <select className="select" value={packId} onChange={(e) => choose(e.target.value)}>
          <option value="">Choose a pack…</option>
          {props.packs.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </label>
      {pack ? (
        <>
          <fieldset className="skillChoices">
            <legend>Skills</legend>
            {skills.map((s) => (
              <label key={s.skill_id}>
                <input
                  type="checkbox"
                  checked={!skipped.includes(s.skill_id)}
                  onChange={(e) =>
                    setSkipped((prev) =>
                      e.target.checked
                        ? prev.filter((id) => id !== s.skill_id)
                        : [...prev, s.skill_id],
                    )
                  }
                />
                {s.name}
              </label>
            ))}
          </fieldset>
          <label className="field">
            <span>Title</span>
            <input
              className="input"
              value={title}
              maxLength={100}
              placeholder={pack.name}
              onChange={(e) => setTitle(e.target.value)}
            />
          </label>
          <div className="fieldRow">
            <label className="field">
              <span>Right answers in each skill</span>
              <select
                className="select"
                value={goal}
                onChange={(e) => setGoal(Number(e.target.value))}
              >
                {[1, 3, 5, 10].map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Due (optional)</span>
              <input
                type="date"
                className="input"
                value={due}
                onChange={(e) => setDue(e.target.value)}
              />
            </label>
          </div>
          <button className="button primary" disabled={chosen.length === 0}>
            Assign to the class
          </button>
        </>
      ) : null}
    </form>
  );
}
