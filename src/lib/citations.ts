import type { Citation } from "../api";
import { documentUrl } from "../api";

// The same pattern as CITATION_RE in backend/stem_tutor/core/citing.py.
const CITATION = /\[Sources?\s+(\d+(?:\s*(?:,|and|&)\s*(?:Source\s+)?\d+)*)\]/gi;

type Node = {
  type: string;
  value?: string;
  children?: Node[];
  url?: string;
  data?: { hProperties: Record<string, unknown> };
};

export function sourceName(c: Citation): string {
  return c.page > 0 ? `${c.source}, p. ${c.page}` : c.source;
}

function link(number: number, citation: Citation): Node {
  const name = sourceName(citation);
  return {
    type: "link",
    url: documentUrl(citation.source, citation.page),
    data: {
      hProperties: {
        className: "cite",
        target: "_blank",
        rel: "noreferrer",
        title: name,
        ariaLabel: `Source ${number}: ${name}`,
      },
    },
    children: [{ type: "text", value: String(number) }],
  };
}

function split(text: string, citations: Citation[]): Node[] {
  const out: Node[] = [];
  let from = 0;
  for (const match of text.matchAll(CITATION)) {
    const numbers = (match[1].match(/\d+/g) ?? []).map(Number).filter((n) => citations[n - 1]);
    if (!numbers.length) continue; // not one of this answer's sources: leave the text
    out.push({ type: "text", value: text.slice(from, match.index).trimEnd() });
    out.push(...numbers.map((n) => link(n, citations[n - 1])));
    from = match.index + match[0].length;
  }
  out.push({ type: "text", value: text.slice(from) });
  return out;
}

/** A remark plugin that turns "[Source 2]" into a link to that source. Code and math are
 * other kinds of node, so they are never touched. */
export function remarkCitations({ citations }: { citations: Citation[] }) {
  const visit = (node: Node) => {
    if (!node.children || node.type === "link") return;
    node.children = node.children.flatMap((child) => {
      if (child.type === "text") return split(child.value ?? "", citations);
      visit(child);
      return [child];
    });
  };
  return visit;
}
