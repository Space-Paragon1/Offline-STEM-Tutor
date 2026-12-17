export function formatLatency(ms: number): string {
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
}

export function routeLabel(route: string): string {
  if (route.startsWith("tool:")) return `Exact tool · ${route.slice(5)}`;
  if (route === "llm") return "Local model";
  if (route === "stopped") return "Stopped";
  return "Notice";
}
