import ReactMarkdown from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import "katex/dist/katex.min.css";
import "katex/contrib/mhchem"; // \ce{H2SO4} chemistry notation inside $…$
import { API_BASE_URL, type Citation } from "../api";
import { remarkCitations } from "../lib/citations";
import { CodeBlock } from "./CodeBlock";

const remarkPlugins = [remarkGfm, remarkMath];
const rehypePlugins = [[rehypeKatex, { throwOnError: false }], rehypeHighlight] as const;

/** Shows drawings from this app's own backend. Any other image is reduced to its
 * description: loading it would contact a server the student never chose. */
function LocalImage({ src, alt }: { src?: string; alt?: string }) {
  if (typeof src === "string" && src.startsWith("/v1/")) {
    return <img className="figure" src={`${API_BASE_URL}${src}`} alt={alt ?? ""} />;
  }
  return <em>[image{alt ? `: ${alt}` : ""}]</em>;
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const components = { pre: CodeBlock as any, img: LocalImage as any };

const NO_CITATIONS: Citation[] = [];

/** Renders model output: GitHub-flavoured Markdown, LaTeX math ($…$), highlighted code
 * (runnable for Python when the backend allows it), and links to the sources it cites. */
export function Markdown({
  children,
  citations = NO_CITATIONS,
}: {
  children: string;
  citations?: Citation[];
}) {
  return (
    <div className="prose">
      <ReactMarkdown
        remarkPlugins={[...remarkPlugins, [remarkCitations, { citations }]]}
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        rehypePlugins={rehypePlugins as any}
        components={components}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
