import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App, { type ScreenOverrides } from "./App";
import "./styles.css";
import "./artifact/redesign/redesign.css";
import "./artifact/redesign/workspace.css";
import RHome from "./artifact/redesign/Home";
import RStudio from "./artifact/redesign/Studio";
import RFullEstimate from "./artifact/redesign/FullEstimate";
import RLibrary from "./artifact/redesign/Library";

/** The workspace lives under /app, and the front door lives at the root.
 *
 * Not a cosmetic choice. The Identity-Aware Proxy is attached to a backend
 * service, and the load balancer picks a backend service by path — so the only
 * way a person can see anything before authenticating is for that page to have
 * a path the proxy is not on. The root is that path (frontend/public/welcome.html);
 * everything the application itself is has to be somewhere else, and /app is it.
 *
 * The basename keeps that invisible to the rest of the code: every <Link to="/">
 * and navigate("/catalogue") in this application still reads as it always did
 * and resolves under /app.
 */
export const APP_BASE = "/app";

/** The back/forward cache would happily re-show the workspace after a sign-out:
 * the page was never unloaded, so nothing is re-fetched and the proxy is never
 * asked again. The shell is served no-store, which is enough for Chrome and
 * Firefox; this is the belt to that pair of braces, for anything that restores
 * the document anyway. A restored page reloads, the reload meets the proxy, and
 * the proxy — with its cookie cleared — sends the browser to Google. */
window.addEventListener("pageshow", (e) => {
  if ((e as PageTransitionEvent).persisted) window.location.reload();
});

/** Which screens a person works in: the redesigned ones the Claude artifact draws, or the classic ones.
 *
 * Both are the same application over the same routes; only My estimates, the workspace, the full estimate and the
 * Scope catalogue differ. The redesigned screens are what a person sees after signing in (the owner, PLAN.md §67).
 * "Use the classic screens" in the account menu returns to the earlier ones, kept in this browser; the acceptance
 * suite of the classic screens runs with that choice made. VITE_ESTIMATOR_SCREENS=classic makes them a build's default. */
const SCREENS_KEY = "estimator.screens";
function chosenScreens(): "classic" | "new" {
  let kept: string | null = null;
  try { kept = window.localStorage.getItem(SCREENS_KEY); } catch { /* storage refused: the default */ }
  if (kept === "new" || kept === "classic") return kept;
  return (import.meta as any).env?.VITE_ESTIMATOR_SCREENS === "classic" ? "classic" : "new";
}
const NEW_SCREENS = chosenScreens() === "new";
function switchScreens(e: React.MouseEvent) {
  e.preventDefault();
  try { window.localStorage.setItem(SCREENS_KEY, NEW_SCREENS ? "classic" : "new"); } catch { return; }
  window.location.assign(`${APP_BASE}/`);
}
const menu = (
  <a href={`${APP_BASE}/`} role="menuitem" data-testid="screens-switch" onClick={switchScreens}>
    {NEW_SCREENS ? "Use the classic screens" : "Use the new screens"}
  </a>
);
const screens: ScreenOverrides = NEW_SCREENS
  ? { menu, home: (me) => <RHome me={me} />, workspace: (me) => <RStudio me={me} />, results: (me) => <RFullEstimate me={me} />, catalogue: (me) => <RLibrary me={me} /> }
  : { menu };

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter basename={APP_BASE}>
      <App screens={screens} />
    </BrowserRouter>
  </React.StrictMode>,
);
