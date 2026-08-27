import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import "./styles.css";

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

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter basename={APP_BASE}>
      <App />
    </BrowserRouter>
  </React.StrictMode>,
);
