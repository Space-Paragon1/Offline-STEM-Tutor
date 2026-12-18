import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { RunResult } from "../api";
import { CodeRunnerContext } from "../lib/code";
import { jsonResponse, mockFetch } from "../test/mockBackend";
import { Markdown } from "./Markdown";

const result = (over: Partial<RunResult> = {}): RunResult => ({
  status: "ok",
  stdout: "",
  stderr: "",
  exit_code: 0,
  duration_ms: 31,
  truncated: false,
  error: null,
  explanation: null,
  ...over,
});

function show(markdown: string, canRun = true) {
  return render(
    <CodeRunnerContext.Provider value={canRun}>
      <Markdown>{markdown}</Markdown>
    </CodeRunnerContext.Provider>,
  );
}

const PY = "```python\nname = input()\nprint('Hi ' + name)\n```";

afterEach(() => vi.restoreAllMocks());

describe("CodeBlock", () => {
  it("runs Python with input and shows the output", async () => {
    const { calls } = mockFetch({
      "POST /v1/run": () => jsonResponse(result({ stdout: "Hi Ada\n" })),
    });
    const user = userEvent.setup();
    show(PY);

    await user.type(screen.getByLabelText("Input for input(), one value per line"), "Ada");
    await user.click(screen.getByRole("button", { name: "▶ Run" }));

    expect(await screen.findByText("Ran in 31 ms")).toBeInTheDocument();
    expect(screen.getByText("Hi Ada")).toBeInTheDocument();
    expect(calls[0].body).toEqual({ code: "name = input()\nprint('Hi ' + name)", stdin: "Ada" });
  });

  it("explains an error and runs edited code", async () => {
    const { calls } = mockFetch({
      "POST /v1/run": () =>
        jsonResponse(
          result({
            status: "error",
            exit_code: 1,
            stderr: "ZeroDivisionError: division by zero",
            error: { type: "ZeroDivisionError", message: "division by zero", line: 1 },
            explanation: "The program divided by zero on line 1. Check `n` first.",
          }),
        ),
    });
    const user = userEvent.setup();
    show("```py\nprint(1 / 0)\n```");

    await user.click(screen.getByRole("button", { name: "Edit" }));
    const editor = screen.getByLabelText("Code");
    await user.clear(editor);
    await user.type(editor, "print(2 / 0){Control>}{Enter}{/Control}");

    expect(await screen.findByText("ZeroDivisionError on line 1")).toBeInTheDocument();
    expect(screen.getByText("n", { selector: ".runHint code" })).toBeInTheDocument();
    expect(calls[0].body).toEqual({ code: "print(2 / 0)", stdin: "" });

    await user.click(screen.getByRole("button", { name: "Reset" }));
    expect(screen.getByLabelText("Code")).toHaveValue("print(1 / 0)");
  });

  it("has no Run button when the runner is off or the code isn't Python", () => {
    show(PY, false);
    expect(screen.queryByLabelText(/Input for input/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "▶ Run" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copy" })).toBeInTheDocument();
  });

  it("only offers Run for Python", () => {
    show("```js\nconsole.log(1)\n```");
    expect(screen.getByText("js")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "▶ Run" })).not.toBeInTheDocument();
  });
});

describe("CodeBlock while an answer streams", () => {
  it("keeps showing new code as it arrives", () => {
    const { rerender } = show("```python\npri");
    rerender(
      <CodeRunnerContext.Provider value={true}>
        <Markdown>{"```python\nprint('done')\n```"}</Markdown>
      </CodeRunnerContext.Provider>,
    );
    expect(screen.getByText("'done'")).toBeInTheDocument();
  });
});
