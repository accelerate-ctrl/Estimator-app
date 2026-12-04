import path from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig, normalizePath, type Plugin } from "vite";

/** The artifact build: the same screens, published as a page inside Claude.
 *
 * Two things differ from the web build and both are done here, so no screen
 * knows which build it is in:
 *   - every import of src/api.ts resolves to src/artifact/api.ts, which answers
 *     the same calls through the connector;
 *   - the brand files are addressed relative to the page, because an artifact is
 *     not served from the root of a site.
 * scripts/inline_artifact.mjs then folds the output into one HTML document.
 */
// Both are kept in the form the bundler itself uses for a module's id (forward slashes). On Windows a path
// with backslashes names the same file but a different module, so the page was built with two copies of the
// connector client: the gate connected one, the screens asked the other, which had no connector, and the
// application fell through to the web sign-in screen. scripts/inline_artifact.mjs refuses such a build.
const real = normalizePath(path.resolve(__dirname, "src/api.ts"));
const swap = normalizePath(path.resolve(__dirname, "src/artifact/api.ts"));

const connectorApi: Plugin = {
  name: "connector-api",
  enforce: "pre",
  async resolveId(source, importer, options) {
    if (!importer || !/(^|\/)api$/.test(source)) return null;
    const found = await this.resolve(source, importer, { ...options, skipSelf: true });
    return found && normalizePath(found.id) === real ? swap : null;
  },
};

const relativeBrand: Plugin = {
  name: "relative-brand",
  transform(code, id) {
    if (/\.tsx$/.test(id) && code.includes('"/brand/')) return code.split('"/brand/').join('"./brand/');
    return null;
  },
};

export default defineConfig({
  base: "./",
  plugins: [connectorApi, relativeBrand, react()],
  build: {
    outDir: "dist-artifact",
    modulePreload: false,
    cssCodeSplit: false,
    rollupOptions: { input: path.resolve(__dirname, "artifact.html"), output: { inlineDynamicImports: true } },
  },
});
