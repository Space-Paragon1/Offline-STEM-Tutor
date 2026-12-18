export function formatLatency(ms: number): string {
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
}

export function routeLabel(route: string): string {
  if (route.startsWith("tool:")) return `Exact tool · ${route.slice(5)}`;
  if (route === "llm") return "Local model";
  if (route === "stopped") return "Stopped";
  return "Notice";
}

export function percent(x: number | null | undefined): string {
  return x == null ? "–" : `${Math.round(x * 100)}%`;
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
