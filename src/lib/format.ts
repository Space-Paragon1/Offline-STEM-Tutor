export function formatLatency(ms: number): string {
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
}

export function formatSize(bytes: number): string {
  if (bytes < 1000) return `${bytes} B`;
  if (bytes < 1e6) return `${(bytes / 1e3).toFixed(0)} KB`;
  if (bytes < 1e9) return `${(bytes / 1e6).toFixed(1)} MB`;
  return `${(bytes / 1e9).toFixed(1)} GB`;
}

export type TutoringStep = {
  kind: "hint" | "socratic";
  step: number;
  total: number;
  final: boolean;
};

/** Reads "hint:2/5" or "socratic:1/4". The last step is the full solution. */
export function parseStep(route: string | null | undefined): TutoringStep | null {
  const m = /^(hint|socratic):(\d+)\/(\d+)$/.exec(route ?? "");
  if (!m) return null;
  const [step, total] = [Number(m[2]), Number(m[3])];
  return { kind: m[1] as TutoringStep["kind"], step, total, final: step >= total };
}

export function routeLabel(route: string): string {
  if (route.startsWith("tool:")) return `Exact tool · ${route.slice(5)}`;
  if (route === "llm") return "Local model";
  const step = parseStep(route);
  if (step) {
    if (step.kind === "hint") {
      return step.final ? "Full solution" : `Hint ${step.step} of ${step.total - 1}`;
    }
    return step.final ? "Socratic · full answer" : `Socratic · round ${step.step}`;
  }
  if (route === "stopped") return "Stopped";
  if (route === "refused") return "Safety";
  return "Notice";
}

export function percent(x: number | null | undefined): string {
  return x == null ? "–" : `${Math.round(x * 100)}%`;
}

/** A calendar day such as "2030-01-31", which has no time zone. */
export function formatDueDate(day: string, now = new Date()): string {
  const [y, m, d] = day.split("-").map(Number);
  const end = new Date(y, m - 1, d + 1);
  const text = new Date(y, m - 1, d).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
  });
  return end <= now ? `Was due ${text}` : `Due ${text}`;
}

const DAY_MS = 86_400_000;

/** When a skill is next due for review, in words. */
export function formatDue(iso: string | null, now = Date.now()): string {
  if (!iso) return "Not started";
  const ms = new Date(iso).getTime() - now;
  if (ms <= 0) return "Due now";
  const days = Math.ceil(ms / DAY_MS);
  if (days <= 1) return "Review tomorrow";
  if (days < 60) return `Review in ${days} days`;
  return `Review in ${Math.round(days / 30)} months`;
}
