import { useCallback, useEffect, useState } from "react";
import { getProgress, Progress, resetProgress, SkillStatus, Subject } from "../api";
import { formatDue, percent } from "../lib/format";
import { MasteryBar } from "./MasteryBar";

type Props = {
  subject: Subject;
  /** Start practice for one skill, or null for the smart mix. */
  onPractice: (skillId: string | null) => void;
};

const STATUS_LABEL: Record<SkillStatus, string> = {
  new: "New",
  learning: "Learning",
  due: "Review due",
  mastered: "Mastered",
};

export function ProgressView({ subject, onPractice }: Props) {
  const [progress, setProgress] = useState<Progress | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setProgress(await getProgress(subject));
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  }, [subject]);

  useEffect(() => {
    let cancelled = false;
    getProgress(subject)
      .then((p) => {
        if (!cancelled) setProgress(p);
      })
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [subject]);

  async function reset() {
    if (!window.confirm("Reset all progress for every subject? This can't be undone.")) return;
    await resetProgress();
    await load();
  }

  if (error) {
    return (
      <p className="error" role="alert">
        {error}
      </p>
    );
  }
  if (!progress) return <p className="muted">Loading progress…</p>;

  const total = progress.skills.length;
  return (
    <div className="progressView">
      <div className="stats">
        <Stat label="Mastered" value={`${progress.mastered_count} / ${total}`} />
        <Stat label="Due for review" value={String(progress.due_count)} />
        <Stat label="Accuracy" value={percent(progress.accuracy)} />
        <Stat
          label="Streak"
          value={`${progress.streak_days} ${progress.streak_days === 1 ? "day" : "days"}`}
        />
      </div>

      <div className="panel suggestion">
        <div>
          <p className="eyebrow">Suggested next</p>
          <p>{progress.suggestion.reason}</p>
        </div>
        {progress.suggestion.skill_id || progress.due_count > 0 ? (
          <button
            className="button primary"
            onClick={() => onPractice(progress.suggestion.skill_id)}
          >
            Start
          </button>
        ) : null}
      </div>

      <ul className="skillList" aria-label="Skills">
        {progress.skills.map((s) => (
          <li key={s.skill_id} className="skillRow">
            <div className="skillInfo">
              <div className="skillName">
                <strong>{s.name}</strong>
                <span className={`statusPill ${s.status}`}>{STATUS_LABEL[s.status]}</span>
              </div>
              <MasteryBar value={s.mastery} label={`${s.name} mastery`} status={s.status} />
              <p className="muted small">
                {percent(s.mastery)} mastery ·{" "}
                {s.attempts === 0 ? "no attempts yet" : `${s.correct}/${s.attempts} correct`} ·{" "}
                {formatDue(s.due)}
              </p>
            </div>
            <button
              className="button"
              onClick={() => onPractice(s.skill_id)}
              disabled={!s.has_questions}
              aria-label={`Practise ${s.name}`}
            >
              Practise
            </button>
          </li>
        ))}
      </ul>

      {progress.attempts > 0 ? (
        <button className="linkButton danger" onClick={() => void reset()}>
          Reset progress
        </button>
      ) : null}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="stat">
      <span className="statValue">{value}</span>
      <span className="statLabel">{label}</span>
    </div>
  );
}
