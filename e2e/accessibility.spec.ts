import AxeBuilder from "@axe-core/playwright";
import { expect, Page, test } from "@playwright/test";
import { API, ask, open, pretendNoModel } from "./helpers";

/** WCAG 2.0, 2.1 and 2.2, levels A and AA, as far as they can be checked automatically. */
async function check(page: Page, where: string) {
  // Colours fade in; measure them once they have settled.
  await page.evaluate(() =>
    Promise.all(
      document
        .getAnimations()
        .filter((a) => a.effect?.getComputedTiming().endTime !== Infinity) // spinners
        .map((a) => a.finished),
    ),
  );
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  const problems = violations.flatMap((v) =>
    v.nodes.map((n) => `${where}: ${v.id} at ${n.target.join(" ")}: ${n.failureSummary}`),
  );
  expect.soft(problems).toEqual([]);
}

for (const colorScheme of ["light", "dark"] as const) {
  test.describe(`${colorScheme} mode`, () => {
    test.use({ colorScheme });

    test("chat", async ({ page }) => {
      await open(page);
      await check(page, "empty chat");
      await page.getByRole("radio", { name: "Math" }).click();
      await ask(page, "Solve x^2 - 5x + 6 = 0");
      await page.getByText("How this was answered").click();
      await expect(page.getByText(/Looked for an exact tool/)).toBeVisible();
      await check(page, "math answer");
      await page.getByLabel("Mode", { exact: true }).selectOption("hints");
      await ask(page, "Why does the discriminant tell you how many solutions there are?");
      await page
        .getByText(/^\d+ sources?$/)
        .last()
        .click();
      await check(page, "hint with sources");
      await page
        .getByRole("button", { name: /^Solve x\^2/ })
        .first()
        .hover();
      await check(page, "chat actions");
    });

    test("updates in the desktop app", async ({ page }) => {
      await page.addInitScript((api) => {
        const invoke = async (command: string) => {
          if (command === "check_for_update") return "9.9.9";
          throw new Error("no space left");
        };
        Object.assign(window, {
          __STEM_TUTOR_API__: api,
          __STEM_TUTOR_UPDATES__: true,
          __TAURI_INTERNALS__: { invoke, transformCallback: () => 1 },
        });
      }, API);
      await open(page);
      await page.getByRole("button", { name: "Update to 9.9.9" }).click();
      await check(page, "new version");
      await page.getByRole("button", { name: "Install and restart" }).click();
      await expect(page.getByRole("alert")).toContainText("no space left");
      await check(page, "failed update");
    });

    test("classroom", async ({ page }) => {
      await page.route(`${API}/v1/health`, async (route) => {
        const res = await route.fetch();
        await route.fulfill({ response: res, json: { ...(await res.json()), classroom: true } });
      });
      const recursion = { skill_id: "recursion", name: "Recursion", subject: "cs" };
      await page.route(`${API}/v1/assignments`, (route) => {
        const skills = [{ ...recursion, correct: 1, goal: 3 }];
        const due = "2030-01-31";
        return route.fulfill({ json: [{ id: "a", title: "Week 1", due, done: false, skills }] });
      });
      let loggedIn = false;
      await page.route(`${API}/v1/teacher/login`, (route) => {
        loggedIn = true;
        return route.fulfill({ status: 204 });
      });
      await page.route(`${API}/v1/teacher/class`, (route) => {
        if (!loggedIn) return route.fulfill({ status: 401, json: { detail: "" } });
        const totals = { students: 4, mastered: 1, mastery: 0.6, accuracy: 0.75 };
        const skill = { ...recursion, pack: "intro-cs", has_questions: true, ...totals };
        const base = { id: "a", title: "Week 1", goal: 3, due: "2030-01-31" };
        const assignments = [{ ...base, skills: ["Recursion"], finished: 2 }];
        const numbers = { students: 5, answers: 42, min_group: 3, active_days: 30 };
        return route.fulfill({ json: { ...numbers, skills: [skill], assignments } });
      });
      await open(page);
      await page.getByRole("button", { name: "Practice" }).click();
      await expect(page.getByText("1 of 3 right")).toBeVisible();
      await check(page, "assignments");
      await page.getByRole("button", { name: "Teacher" }).click();
      await page.getByLabel("Teacher code").fill("abcd-efgh-ijkl");
      await check(page, "teacher login");
      await page.keyboard.press("Enter");
      await page.getByLabel("Assign a curriculum pack").selectOption("intro-cs");
      await expect(page.getByRole("checkbox", { name: "Recursion" })).toBeChecked();
      await check(page, "class");
    });

    test("cited answer", async ({ page }) => {
      const answer = "The base case stops the calls. [Source 1]";
      const citation = { source: "notes.md", page: 0, chunk_id: "n", snippet: "", score: 1 };
      const events = {
        start: { route: "llm", citations: [citation], conversation_id: null },
        token: { text: "The base case stops the calls." },
        done: { answer, route: "llm", latency_ms: 5, trace_id: null, conversation_id: null },
      };
      const body = Object.entries(events)
        .map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`)
        .join("");
      await page.route(`${API}/v1/ask/stream`, (route) =>
        route.fulfill({ contentType: "text/event-stream", body }),
      );
      await open(page);
      await ask(page, "What stops a recursive function?");
      const link = page.getByRole("link", { name: "Source 1: notes.md" });
      await expect(link).toHaveAttribute("href", /notes\.md\/file$/);
      await check(page, "cited answer");
    });

    test("practice and progress", async ({ page }) => {
      await open(page);
      await page.getByRole("button", { name: "Practice" }).click();
      await check(page, "practice setup");
      await page.getByRole("button", { name: "Start practice" }).click();
      await expect(page.getByText(/Question 1 of/)).toBeVisible();
      await check(page, "question");
      const text = page.getByLabel("Your answer");
      if (await text.count()) await text.fill("1");
      else await page.locator(".option").last().click();
      await page.getByRole("button", { name: "Check answer" }).click();
      await expect(page.locator(".feedback")).toBeVisible();
      await check(page, "feedback");
      await page.getByRole("button", { name: "Progress" }).click();
      await expect(page.getByText(/day streak|streak/i).first()).toBeVisible();
      await check(page, "progress");
    });

    test("dialogs", async ({ page }) => {
      await open(page);
      await page.getByRole("button", { name: /^Library/ }).click();
      await expect(page.getByLabel(/^Search intro-cs/).first()).toBeVisible();
      await check(page, "library");
    });

    test("model setup", async ({ page }) => {
      await pretendNoModel(page);
      await page.goto("/");
      await expect(page.getByRole("button", { name: "Download Small model" })).toBeVisible();
      await check(page, "setup");
      await page.getByRole("button", { name: "Skip for now" }).click();
      await expect(page.getByText(/No language model yet/)).toBeVisible();
      await check(page, "model reminder");
    });
  });
}

test("everything works from the keyboard", async ({ page }) => {
  await open(page);
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();

  await page.getByRole("radio", { name: "Computer Science" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("radio", { name: "Chemistry" })).toBeFocused();
  await expect(page.getByRole("radio", { name: "Chemistry" })).toBeChecked();

  const library = page.getByRole("button", { name: /^Library/ });
  await library.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Library" });
  await expect(dialog).toBeFocused();
  await expect(dialog.getByRole("checkbox").first()).toBeVisible();
  for (let i = 0; i < 30; i++) {
    await page.keyboard.press("Tab");
    expect(await dialog.evaluate((d) => d.contains(document.activeElement))).toBe(true);
  }
  await page.keyboard.press("Escape");
  await expect(library).toBeFocused();
});

test("nothing is cut off on a narrow screen", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 }); // WCAG 1.4.10: 400% zoom
  await open(page);
  // Fonts differ between systems, so leave room for one that is a little wider.
  const overflow = () =>
    page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
  expect(await overflow()).toBeLessThanOrEqual(0);
  const wider = await page.addStyleTag({ content: "* { letter-spacing: 0.05em !important }" });
  expect(await overflow()).toBeLessThanOrEqual(0);
  await wider.evaluate((style) => (style as HTMLElement).remove());
  await expect(page.getByRole("button", { name: "Send" })).toBeInViewport();

  // The sidebar becomes a drawer, so everything is still reachable.
  await page.getByRole("button", { name: "Menu" }).click();
  await check(page, "menu");
  await page.getByRole("button", { name: "Practice" }).click();
  await expect(page.getByRole("heading", { name: "Practice", level: 2 })).toBeVisible();
  await expect(page.getByRole("button", { name: "Library" })).toBeHidden();
});
