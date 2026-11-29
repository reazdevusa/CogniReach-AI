// Ambient declaration for plain (non-module) CSS side-effect imports.
// Next's bundled global.d.ts only declares `*.module.css`; this covers
// `import './globals.css'` when the editor/TS runs with
// `noUncheckedSideEffectImports` enabled.
declare module "*.css";
