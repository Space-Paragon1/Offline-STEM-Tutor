import { KeyboardEvent, useRef } from "react";
import type { Subject } from "../api";
import { SUBJECT_NAMES, SUBJECTS } from "../lib/subjects";

type Props = { value: Subject; onChange: (s: Subject) => void; disabled: boolean };

/** A radio group: Tab reaches the chosen subject, arrow keys move between them. */
export function SubjectPicker({ value, onChange, disabled }: Props) {
  const group = useRef<HTMLDivElement>(null);

  function onKeyDown(e: KeyboardEvent) {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const next = (SUBJECTS.indexOf(value) + step + SUBJECTS.length) % SUBJECTS.length;
    onChange(SUBJECTS[next]);
    group.current?.querySelectorAll("button")[next]?.focus();
  }

  return (
    <div
      ref={group}
      className="segmented"
      role="radiogroup"
      aria-label="Subject"
      onKeyDown={onKeyDown}
    >
      {SUBJECTS.map((s) => (
        <button
          key={s}
          role="radio"
          aria-checked={value === s}
          tabIndex={value === s ? 0 : -1}
          className={value === s ? "on" : ""}
          onClick={() => onChange(s)}
          disabled={disabled}
        >
          {SUBJECT_NAMES[s]}
        </button>
      ))}
    </div>
  );
}
