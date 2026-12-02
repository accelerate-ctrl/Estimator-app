/** Entry point of the artifact build: the same application, opened inside the
 * Claude app. There is no front door here. A person reaches this page already
 * signed in to Claude, and who they are in the Estimator is the account that
 * authorised their "Estimator app" connector. */
import React, { useEffect, useState } from "react";
import ReactDOM from "react-dom/client";
import { MemoryRouter, useLocation } from "react-router-dom";
import App from "../App";
import { dialogs } from "../components/common";
import "../styles.css";
import "./artifact.css";
import { SERVER, resetWatches, setMcp, toApiError } from "./api";
import ClaudeDock from "./ClaudeDock";
import { confirmInPage, promptInPage } from "./dialogs";

dialogs.confirm = (m) => confirmInPage(m);
dialogs.prompt = (m) => promptInPage(m);

// A framed page may be refused a change to its own address; the screens that
// tidy the address (Results) must not fail because of it.
for (const name of ["replaceState", "pushState"] as const) {
  const real = window.history[name].bind(window.history);
  window.history[name] = ((...args: Parameters<History["replaceState"]>) => {
    try { real(...args); } catch { /* the address stays as it was */ }
  }) as History["replaceState"];
}

function RouteWatch() {
  const { pathname } = useLocation();
  useEffect(() => { resetWatches(); window.scrollTo(0, 0); }, [pathname]);
  return null;
}

type Phase = { state: "connecting" } | { state: "ready" } | { state: "absent" } | { state: "failed"; message: string };

function Root() {
  const [phase, setPhase] = useState<Phase>({ state: "connecting" });
  const [sample, setSample] = useState<any>(null);

  const connect = async () => {
    setPhase({ state: "connecting" });
    const claude = (window as any).claude;
    const mcp = claude?.use ? await claude.use("mcp") : null;
    if (!mcp) { setPhase({ state: "absent" }); return; }
    setMcp(mcp);
    try {
      await mcp.callTool(SERVER, "whoami", {});
      setPhase({ state: "ready" });
      claude.use("sample").then((s: any) => setSample(() => s)).catch(() => {});
    } catch (e) {
      setPhase({ state: "failed", message: toApiError(e).message });
    }
  };
  useEffect(() => { void connect(); }, []);

  if (phase.state === "ready") {
    return (
      <MemoryRouter>
        <RouteWatch />
        <App />
        <ClaudeDock sample={sample} />
      </MemoryRouter>
    );
  }
  return (
    <div className="cx-gate">
      <div className="cx-card">
        <h2>Zennify Estimator</h2>
        {phase.state === "connecting" && <p>Connecting to the Estimator. Claude may ask you to allow this page to use the Estimator app connector.</p>}
        {phase.state === "absent" && <p>This page works inside Claude with the Estimator app connector. Open it in Claude, with the connector added in Settings → Connectors.</p>}
        {phase.state === "failed" && (<>
          <p className="error-notice">{phase.message}</p>
          <button className="primary-btn" onClick={() => void connect()}>Try again</button>
        </>)}
      </div>
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(<React.StrictMode><Root /></React.StrictMode>);
