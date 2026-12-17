/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
}

// Side-effect import that registers the \ce{} chemistry macro with KaTeX.
declare module "katex/contrib/mhchem";
