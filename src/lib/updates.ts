import { Channel, invoke } from "@tauri-apps/api/core";

export const RELEASES_URL = "https://github.com/Space-Paragon1/Offline-STEM-Tutor/releases";

/** The newest version, or null when this is it. See src-tauri/src/updates.rs. */
export function checkForUpdate(): Promise<string | null> {
  return invoke("check_for_update");
}

/** Resolves only if something is wrong: the app restarts when it is done. */
export function installUpdate(onProgress: (percent: number) => void): Promise<void> {
  return invoke("install_update", { onProgress: new Channel<number>(onProgress) });
}
