// Fold dist-artifact/ into one HTML document: the script, the stylesheet, the
// fonts and the wordmark all inside it. An artifact published as one document
// loads nothing else, which is the form with the fewest ways to fail.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const dist = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "dist-artifact");
const MIME = { ".png": "image/png", ".woff2": "font/woff2", ".svg": "image/svg+xml" };
// the sign-in screen's artwork: that screen is never shown here
const SKIP = /landing-/;

const dataUri = (file) => {
  const full = path.join(dist, "brand", file);
  if (SKIP.test(file) || !fs.existsSync(full)) return null;
  return `data:${MIME[path.extname(file)]};base64,${fs.readFileSync(full).toString("base64")}`;
};
const inlineBrand = (text) => text.replace(/(?:\.\.?\/)+brand\/([A-Za-z0-9._-]+)/g, (m, file) => dataUri(file) ?? m);

let html = fs.readFileSync(path.join(dist, "artifact.html"), "utf8");
html = html.replace(/<link rel="stylesheet"[^>]*href="\.\/([^"]+)"[^>]*>/g, (_m, href) =>
  `<style>${inlineBrand(fs.readFileSync(path.join(dist, href), "utf8"))}</style>`);
html = html.replace(/<script type="module"[^>]*src="\.\/([^"]+)"[^>]*><\/script>/g, (_m, src) =>
  `<script type="module">${inlineBrand(fs.readFileSync(path.join(dist, src), "utf8")).replace(/<\/script/gi, "<\\/script")}</script>`);
if (/(src|href)="\.\//.test(html)) throw new Error("something in the page still points at a separate file");
// One copy of the connector client, or the gate and the screens would not share a connector (vite.artifact.config.ts).
const copies = html.split("The request did not reach the Estimator").length - 1;
if (copies !== 1) throw new Error(`the connector client is in the page ${copies} times; it must be there exactly once`);
const out = path.join(dist, "index.html");
fs.writeFileSync(out, html.startsWith("<!doctype") ? "<!DOCTYPE html>" + html.slice("<!doctype html>".length) : html);
console.log(`${out}: ${(fs.statSync(out).size / 1024).toFixed(0)} KB`);
