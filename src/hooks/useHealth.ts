import { useCallback, useEffect, useState } from "react";
import { getHealth, HealthResponse } from "../api";

/** Polls /v1/health: quickly while the model loads or the backend is down, then stops. */
export function useHealth() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [offline, setOffline] = useState(false);
  const [generation, setGeneration] = useState(0);

  useEffect(() => {
    let timer: number | undefined;
    let cancelled = false;

    function poll() {
      getHealth()
        .then((h) => {
          if (cancelled) return;
          setHealth(h);
          setOffline(false);
          if (!h.llm.ready && !h.llm.error) timer = window.setTimeout(poll, 3000);
        })
        .catch(() => {
          if (cancelled) return;
          setOffline(true);
          timer = window.setTimeout(poll, 5000);
        });
    }

    poll();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [generation]);

  /** Fetch health again now (e.g. after documents change). */
  const refresh = useCallback(() => setGeneration((g) => g + 1), []);

  return { health, offline, refresh };
}

export function statusText(health: HealthResponse | null, offline: boolean): string {
  if (offline) return "Backend offline";
  if (!health) return "Connecting…";
  if (health.llm.ready) return `${health.llm.model ?? health.llm.provider} ready`;
  if (health.llm.error) return "Model unavailable · tools still work";
  return "Loading model…";
}
