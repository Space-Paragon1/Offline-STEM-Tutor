/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
}

interface Window {
  /** Set by the desktop app before the page loads; see src-tauri/src/lib.rs. */
  __STEM_TUTOR_API__?: string;
  /** Set when this build can update itself. */
  __STEM_TUTOR_UPDATES__?: boolean;
}

// Side-effect import that registers the \ce{} chemistry macro with KaTeX.
declare module "katex/contrib/mhchem";
