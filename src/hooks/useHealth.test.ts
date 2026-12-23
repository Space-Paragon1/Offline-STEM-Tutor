import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const load = async () => {
  vi.resetModules();
  return await import("./useHealth");
};

beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("refused"));
});
afterEach(() => {
  vi.useRealTimers();
  Reflect.deleteProperty(window, "__TAURI_INTERNALS__");
  Reflect.deleteProperty(window, "__STEM_TUTOR_API__");
});

it("says the backend is offline at once in a browser", async () => {
  const { useHealth, statusText } = await load();
  const { result } = renderHook(() => useHealth());
  await act(() => vi.advanceTimersByTimeAsync(10));
  expect(statusText(result.current.health, result.current.offline)).toBe("Backend offline");
});

it("gives the desktop app's own backend time to start, at the address it was given", async () => {
  Object.assign(window, { __TAURI_INTERNALS__: {}, __STEM_TUTOR_API__: "http://127.0.0.1:5001" });
  const { useHealth, statusText } = await load();
  const { result } = renderHook(() => useHealth());
  await act(() => vi.advanceTimersByTimeAsync(30_000));
  expect(statusText(result.current.health, result.current.offline)).toBe("Connecting…");
  expect(vi.mocked(fetch).mock.calls[0][0]).toBe("http://127.0.0.1:5001/v1/health");
  await act(() => vi.advanceTimersByTimeAsync(31_000));
  expect(statusText(result.current.health, result.current.offline)).toBe("Backend offline");
});
