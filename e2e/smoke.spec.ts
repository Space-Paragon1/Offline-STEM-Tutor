import { expect, test } from "@playwright/test";
import { API, ask, open, pretendNoModel } from "./helpers";

test("asks a question, then finds the chat again after a reload and renames it", async ({
  page,
}) => {
  await open(page);
  await page.getByRole("radio", { name: "Math" }).click();
  await ask(page, "Solve x^2 - 7x + 12 = 0");
  await expect(page.getByText(/Exact tool · solve_equation/)).toBeVisible();
  await expect(page.locator(".katex").first()).toBeVisible();

  await page.reload();
  const chat = page.getByRole("button", { name: /^Solve x\^2 - 7x/ });
  await chat.hover();
  await page.getByRole("button", { name: 'Rename "Solve x^2 - 7x + 12 = 0"' }).click();
  await page.getByLabel("Chat title").fill("Quadratics homework");
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: /^Quadratics homework/ }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Quadratics homework");
  await expect(page.getByText(/Exact tool · solve_equation/)).toBeVisible();
});

test("offers the subject whose tools can answer", async ({ page }) => {
  await open(page);
  await page.getByRole("radio", { name: "Computer Science" }).click();
  await ask(page, "Balance C3H8 + O2 -> CO2 + H2O");
  await page.getByRole("button", { name: "Get the exact answer in Chemistry" }).click();
  await expect(page.getByText(/Exact tool · balance/)).toBeVisible();
  await expect(page.getByRole("radio", { name: "Chemistry" })).toBeChecked();
});

test("solves a physics problem with its working", async ({ page }) => {
  await open(page);
  await page.getByRole("radio", { name: "Physics" }).click();
  await ask(page, "A 1000 kg car goes from rest to 72 km/h in 10 s. What force is needed?");
  await expect(page.getByText(/Exact tool · physics/)).toBeVisible();
  await expect(page.getByText("2000 N").first()).toBeVisible();
});

test("hints climb to the exact solution", async ({ page }) => {
  await open(page);
  await page.getByRole("radio", { name: "Chemistry" }).click();
  await page.getByLabel("Mode", { exact: true }).selectOption("hints");
  await ask(page, "What is the molar mass of H2O?");
  await expect(page.getByText("Hint 1 of 4")).toBeVisible();
  await page.getByRole("button", { name: "Another hint" }).click();
  await expect(page.getByText("Hint 2 of 4")).toBeVisible();
  await page.getByRole("button", { name: "Show the solution" }).click();
  await expect(page.getByText(/Exact tool · molar_mass/)).toBeVisible();
  await expect(page.getByText(/18\.01/).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Another hint" })).toBeHidden();
});

test("uploads a document, cites it, and stops citing it when it is switched off", async ({
  page,
}) => {
  await open(page);
  await page.getByRole("button", { name: /^Library/ }).click();
  await page.getByTestId("library-file-input").setInputFiles({
    name: "axolotl.md",
    mimeType: "text/markdown",
    buffer: Buffer.from("Axolotls regrow lost limbs because blastema cells form at the wound."),
  });
  const box = page.getByLabel("Search axolotl.md");
  await expect(box).toBeChecked();
  await expect(page.getByLabel("Search intro-cs - recursion.md")).toBeVisible();
  await page.keyboard.press("Escape");

  await ask(page, "How do axolotls regrow limbs?");
  await page.getByText(/1 source/).click();
  await expect(page.getByRole("link", { name: "axolotl.md" })).toBeVisible();

  await page.getByRole("button", { name: /^Library/ }).click();
  await box.click();
  await expect(box).not.toBeChecked();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: /^New chat (Ctrl|⌘)/ }).click();
  await ask(page, "How do axolotls regrow limbs?");
  await expect(page.getByRole("link", { name: "axolotl.md" })).toHaveCount(0);
});

test("shows how an answer was made", async ({ page }) => {
  await open(page);
  await ask(page, "What stops a recursive function?");
  await page.getByText("How this was answered").click();
  await expect(page.getByText(/Searched your library/)).toBeVisible();
  await page.getByText("Passages found").click();
  await expect(page.getByText(/recursion\.md p/).first()).toBeVisible();
  await page.getByText(/Exact prompt/).click();
  await expect(page.getByLabel("Prompt sent to the model")).toContainText(
    "What stops a recursive function?",
  );
});

test("practises a question written by the model", async ({ page }) => {
  await open(page);
  await page.getByRole("button", { name: "Practice" }).click();
  await page.getByLabel("What to practise").selectOption("write:");
  await page.getByLabel("Topic", { exact: true }).fill("hash collisions");
  await page.getByRole("combobox", { name: "Questions", exact: true }).selectOption("1");
  await page.getByRole("button", { name: "Start practice" }).click();
  await page.getByText("The right answer").click();
  await page.getByRole("button", { name: "Check answer" }).click();
  await expect(page.getByText("✓ Correct")).toBeVisible();
  await expect(page.getByText("doesn't change your mastery")).toBeVisible();
  await page.getByRole("button", { name: "See results" }).click();
  await expect(page.getByRole("heading", { name: "1 of 1 correct" })).toBeVisible();
});

test("first run sets up a model", async ({ page }) => {
  await pretendNoModel(page);
  await page.goto("/");
  const dialog = page.getByRole("dialog", { name: "Set up your tutor" });
  await dialog.getByRole("button", { name: "Download Small model" }).click();
  await expect(dialog.getByRole("progressbar")).toBeVisible();
  await expect(dialog.getByText("Small model is installed and in use.")).toBeVisible();
  await dialog.getByRole("button", { name: "Start learning" }).click();
  await expect(page.getByText("small.gguf ready")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "What are we learning today?" })).toBeVisible();
  await expect(dialog).toBeHidden();
});

test("draws a molecule", async ({ page, request }) => {
  const tools = (await (await request.get(`${API}/v1/tools`)).json()) as { name: string }[];
  test.skip(!tools.some((t) => t.name === "structure"), "needs the [structures] extra");
  await open(page);
  await page.getByRole("radio", { name: "Chemistry" }).click();
  await ask(page, "Draw the structure of aspirin");
  const drawing = page.getByRole("img", { name: /Skeletal structure of aspirin/ });
  await expect(drawing).toBeVisible();
  expect(await drawing.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
});
