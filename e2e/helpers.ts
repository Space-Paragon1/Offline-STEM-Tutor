import { expect, Page } from "@playwright/test";

export const API = "http://127.0.0.1:8124";

export async function open(page: Page) {
  await page.goto("/");
  await expect(page.getByText("fake ready")).toBeVisible();
}

export async function ask(page: Page, question: string) {
  await page.getByLabel("Your question").fill(question);
  await page.keyboard.press("Enter");
  await expect(page.getByText("Answer ready.")).toBeAttached();
}

/** Makes the app look like a first run: llama.cpp is configured but has no model. */
export async function pretendNoModel(page: Page) {
  const model = {
    id: "small",
    name: "Small model",
    filename: "small.gguf",
    description: "Fast.",
    license: "MIT",
    size_bytes: 500_000_000,
    min_ram_gb: 2,
    installed: false,
    active: false,
    recommended: true,
    partial_bytes: 0,
  };
  const overview = {
    provider: "llama_cpp",
    can_download: true,
    can_switch: true,
    runtime_installed: true,
    ram_gb: 8,
    models_dir: "/models",
    models: [model],
    download: null as null | Record<string, unknown>,
  };
  let polls = 0;
  await page.route(`${API}/v1/health`, async (route) => {
    const res = await route.fetch();
    const ready = overview.models[0].active;
    const llm = {
      provider: "llama_cpp",
      ready,
      error: ready ? null : "Model file not found",
      model: "small.gguf",
    };
    await route.fulfill({ response: res, json: { ...(await res.json()), llm } });
  });
  await page.route(`${API}/v1/models`, (route) => {
    if (overview.download) {
      const done = ++polls >= 3;
      overview.download = {
        model_id: "small",
        status: done ? "done" : "downloading",
        received_bytes: done ? 500_000_000 : polls * 150_000_000,
        total_bytes: 500_000_000,
        error: null,
      };
      overview.models = [{ ...model, installed: done, active: done }];
    }
    return route.fulfill({ json: overview });
  });
  await page.route(`${API}/v1/models/download`, (route) => {
    overview.download = {
      model_id: "small",
      status: "downloading",
      received_bytes: 0,
      total_bytes: 500_000_000,
      error: null,
    };
    return route.fulfill({ status: 202, json: overview });
  });
}
