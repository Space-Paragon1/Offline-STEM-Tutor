import { useCallback, useEffect, useRef, useState } from "react";
import { getHealth, HealthResponse, IS_DESKTOP } from "../api";

/** How long the desktop app's own backend may take to start before we call it offline. */
const STARTUP_MS = 60_000;

/** Polls /v1/health: quickly while the model loads or the backend is down, then stops. */
export function useHealth() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [offline, setOffline] = useState(false);
  const connected = useRef(false);
  const [generation, setGeneration] = useState(0);

  useEffect(() => {
    let timer: number | undefined;
    let cancelled = false;
    const startedAt = Date.now();

    function poll() {
      getHealth()
        .then((h) => {
          if (cancelled) return;
          connected.current = true;
          setHealth(h);
          setOffline(false);
          if (!h.llm.ready && !h.llm.error) timer = window.setTimeout(poll, 3000);
        })
        .catch(() => {
          if (cancelled) return;
          if (IS_DESKTOP && !connected.current && Date.now() - startedAt < STARTUP_MS) {
            timer = window.setTimeout(poll, 500);
            return;
          }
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
