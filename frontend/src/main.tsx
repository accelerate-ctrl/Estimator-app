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

/** The screens of the application are the redesigned ones the Claude artifact draws (PLAN.md §67, §68).
 *
 * The earlier screens are no longer offered to anyone: nothing in the application leads to them. They are still in
 * the build for one reason, which is temporary: fifty-six acceptance criteria are written against them, and each is
 * to be moved to the redesigned screens or withdrawn by the owner (PLAN.md §68.3). Until then the acceptance suite,
 * and only it, asks for them with the key below. When the last criterion has moved, this key, the earlier Home,
 * Workspace, Results and ScopeCatalogue screens and this comment go together. */
const SCREENS_KEY = "estimator.screens";
function earlierScreens(): boolean {
  try { return window.localStorage.getItem(SCREENS_KEY) === "classic"; } catch { return false; }
}
const screens: ScreenOverrides = earlierScreens()
  ? {}
  : { home: (me) => <RHome me={me} />, workspace: (me) => <RStudio me={me} />, results: (me) => <RFullEstimate me={me} />, catalogue: (me) => <RLibrary me={me} /> };

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter basename={APP_BASE}>
      <App screens={screens} />
    </BrowserRouter>
  </React.StrictMode>,
);
