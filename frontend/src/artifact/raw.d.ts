// Vite's `?raw` import: a file's text as a string (used to carry the PDF reader's worker inside the one-file artifact).
declare module "*?raw" {
  const text: string;
  export default text;
}
