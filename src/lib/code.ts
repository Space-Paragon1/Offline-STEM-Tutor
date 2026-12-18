import { createContext } from "react";

/** Whether the backend can run code (from /v1/health). */
export const CodeRunnerContext = createContext(false);

export const RUNNABLE = new Set(["python", "py", "python3"]);

export type HastNode = { type: string; value?: string; children?: HastNode[]; properties?: object };

/** The plain text inside a highlighted block (rehype-highlight wraps tokens in spans). */
export function hastText(node: HastNode | undefined): string {
  if (!node) return "";
  if (node.type === "text") return node.value ?? "";
  return (node.children ?? []).map(hastText).join("");
}

export function languageOf(node: HastNode | undefined): string | null {
  const code = node?.children?.find((c) => c.type === "element");
  const classes = (code?.properties as { className?: unknown } | undefined)?.className;
  const list = Array.isArray(classes) ? classes.map(String) : [];
  const lang = list.find((c) => c.startsWith("language-"));
  return lang ? lang.slice("language-".length) : null;
}
