import { useEffect, useState } from "react";
import { AssignedSkill, Assignment, listAssignments } from "../api";
import { formatDueDate } from "../lib/format";

/** What the teacher assigned, with the student's own progress. Empty: shows nothing. */
export function AssignmentList({ onPractice }: { onPractice: (skill: AssignedSkill) => void }) {
  const [assignments, setAssignments] = useState<Assignment[]>([]);

  useEffect(() => {
    let cancelled = false;
    listAssignments()
      .then((list) => !cancelled && setAssignments(list))
      .catch(() => undefined); // practice works without them
    return () => {
      cancelled = true;
    };
  }, []);

  if (assignments.length === 0) return null;
  return (
    <section className="panel assignments" aria-labelledby="assigned-title">
      <h2 id="assigned-title">From your teacher</h2>
      {assignments.map((a) => (
        <div key={a.id} className="assignment">
          <div className="skillName">
            <strong>{a.title}</strong>
            {a.done ? (
              <span className="statusPill mastered">Done</span>
            ) : a.due ? (
              <span className="muted small">{formatDueDate(a.due)}</span>
            ) : null}
          </div>
          <ul aria-label={a.title}>
            {a.skills.map((s) => (
              <li key={s.skill_id}>
                <span>{s.name}</span>
                <span className="muted small">
                  {s.correct >= s.goal ? "✓ " : ""}
                  {s.correct} of {s.goal} right
                </span>
                <button
                  className="button small"
                  onClick={() => onPractice(s)}
                  aria-label={`Practise ${s.name} for ${a.title}`}
                >
                  Practise
                </button>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}
