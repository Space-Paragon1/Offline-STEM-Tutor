import type { SkillStatus } from "../api";

type Props = { value: number; label: string; status?: SkillStatus };

/** Probability that a skill is known (0–1), drawn as a bar. */
export function MasteryBar({ value, label, status = "learning" }: Props) {
  const pct = Math.round(value * 100);
  return (
    <div
      className={`mastery ${status}`}
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={pct}
    >
      <span style={{ width: `${pct}%` }} />
    </div>
  );
}
