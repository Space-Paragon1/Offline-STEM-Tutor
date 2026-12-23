import { useCallback, useEffect, useState } from "react";
import { checkForUpdate, installUpdate } from "../lib/updates";

const KEY = "stem-tutor-check-updates";

export type UpdateStatus =
  | { name: "idle" | "checking" | "current" }
  | { name: "available"; version: string }
  | { name: "installing"; version: string; percent: number }
  | { name: "failed"; message: string };

/** Looks for a new version when the app starts, unless the student switched that off. */
export function useUpdates() {
  const supported = window.__STEM_TUTOR_UPDATES__ === true;
  const [automatic, setAutomatic] = useState(() => localStorage.getItem(KEY) !== "no");
  const [status, setStatus] = useState<UpdateStatus>({ name: "idle" });

  useEffect(() => {
    if (!supported || localStorage.getItem(KEY) === "no") return;
    checkForUpdate()
      .then((version) => {
        // Unless the student has done something in the meantime.
        if (version) setStatus((s) => (s.name === "idle" ? { name: "available", version } : s));
      })
      // Most likely offline, which is normal here.
      .catch(() => undefined);
  }, [supported]);

  const check = useCallback(async () => {
    setStatus({ name: "checking" });
    try {
      const version = await checkForUpdate();
      setStatus(version ? { name: "available", version } : { name: "current" });
    } catch {
      setStatus({
        name: "failed",
        message: "Couldn't look for updates. Check your internet connection and try again.",
      });
    }
  }, []);

  const install = useCallback(async (version: string) => {
    setStatus({ name: "installing", version, percent: 0 });
    try {
      await installUpdate((percent) => setStatus({ name: "installing", version, percent }));
    } catch (e) {
      setStatus({ name: "failed", message: `The update wasn't installed. (${String(e)})` });
    }
  }, []);

  const changeAutomatic = useCallback((on: boolean) => {
    localStorage.setItem(KEY, on ? "yes" : "no");
    setAutomatic(on);
  }, []);

  return { supported, status, automatic, check, install, changeAutomatic };
}

export type Updates = ReturnType<typeof useUpdates>;
