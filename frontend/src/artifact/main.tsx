/** Entry point of the artifact build: the same application, opened inside the
 * Claude app. There is no front door here. A person reaches this page already
 * signed in to Claude, and who they are in the Estimator is the account that
 * authorised their "Estimator app" connector. */
import React, { useEffect, useState } from "react";
import ReactDOM from "react-dom/client";
import { MemoryRouter, useLocation, useNavigate } from "react-router-dom";
import App from "../App";
import { dialogs, files } from "../components/common";
import "../styles.css";
import "./artifact.css";
import "./redesign/redesign.css";
import "./redesign/workspace.css";
import RHome from "./redesign/Home";
import RStudio from "./redesign/Studio";
import RFullEstimate from "./redesign/FullEstimate";
import RLibrary from "./redesign/Library";
import { NAMES, api, fetchFile, findServer, learnTools, probe, resetWatches, setMcp, toApiError, type Reach } from "./api";
import ClaudeDock from "./ClaudeDock";
import RefineLayer from "./refine/RefineLayer";
import { confirmInPage, promptInPage } from "./dialogs";

dialogs.confirm = (m) => confirmInPage(m);
dialogs.prompt = (m) => promptInPage(m);

// A framed page may not start a download. A file is fetched through the connector and handed to
// the Claude app, which asks the person where to save it.
function say(text: string) {
  const note = document.createElement("div");
  note.className = "cx-toast"; note.setAttribute("role", "status"); note.textContent = text;
  document.body.append(note); window.setTimeout(() => note.remove(), 6000);
}
async function saveFile(filename: string, data: Uint8Array | string) {
  const downloads = await (window as any).claude?.use?.("downloads");
  if (!downloads) { say("Saving files is not available in this view."); return; }
  try { await downloads.save({ filename, data }); }
  catch (e: any) { if (e?.code !== "declined") say(`The file could not be saved${e?.code ? ` (${e.code})` : ""}.`); }
}
const viaConnector = (url: string) => { void fetchFile(url).then((f) => saveFile(f.filename, f.data)).catch((e) => say(toApiError(e).message)); };
files.download = viaConnector;
files.openCsv = viaConnector;
files.saveText = (name, text) => { void saveFile(name, text); };

// A framed page may be refused a change to its own address; the screens that
// tidy the address (Results) must not fail because of it.
for (const name of ["replaceState", "pushState"] as const) {
  const real = window.history[name].bind(window.history);
  window.history[name] = ((...args: Parameters<History["replaceState"]>) => {
    try { real(...args); } catch { /* the address stays as it was */ }
  }) as History["replaceState"];
}

/** In the window of the installed desktop app: its own icon and a working size. Both are the same on
 * every load, as the window is rebuilt when its options change. */
function asDesktopApp(desktop: any) {
  const c = document.createElement("canvas"); c.width = c.height = 256;
  const g = c.getContext("2d");
  if (g) {
    g.fillStyle = "#185f60"; g.beginPath(); g.roundRect(0, 0, 256, 256, 56); g.fill();
    g.fillStyle = "#ffffff"; g.font = "700 150px 'DM Sans', system-ui, sans-serif"; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText("Z", 128, 136);
    g.fillStyle = "#27bbaf"; g.fillRect(64, 200, 128, 12);
    desktop.app.dock.setIcon(c.toDataURL("image/png")).catch(() => {});
  }
  desktop.window?.setOptions?.({ width: 1440, height: 900, minWidth: 1100, minHeight: 700 }).catch(() => {});
}

/** Where the connected backend has no pass-through yet, the controls that need it are taken off the
 * screens: Analytics, and the buttons that upload, export, download or delete. They have no hook of
 * their own in the application's markup, so they are found by their words as the screens draw. */
function hideWhatCannotWork(can: Reach) {
  document.body.classList.toggle("no-passthrough", !can.passthrough);
  if (can.passthrough) return;
  const words = /^(Import SDW…|Importing…|Export to Excel|Download CSV|Delete)$/;
  const sweep = () => document.querySelectorAll<HTMLElement>("#root button").forEach((b) => { if (!b.hidden && words.test((b.textContent ?? "").trim())) b.hidden = true; });
  sweep(); new MutationObserver(sweep).observe(document.getElementById("root")!, { childList: true, subtree: true });
}

/* A link out of the page that asks for a new tab opens nothing in the Claude desktop app; a plain link is
 * followed by the viewer itself, in the app and in a browser alike. So the request for a new tab is taken off
 * a link as it is clicked. The screens are shared with the web build, where the new tab is right. */
document.addEventListener("click", (e) => {
  const a = (e.target as HTMLElement | null)?.closest?.('a[target="_blank"]') as HTMLAnchorElement | null;
  if (a && /^https?:/i.test(a.getAttribute("href") ?? "")) a.removeAttribute("target");
}, true);

function RouteWatch() {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  useEffect(() => { resetWatches(); window.scrollTo(0, 0); }, [pathname]);
  // the address bar is not this application's here, so going to a screen by its path is offered
  // to the page itself (the Claude panel and the end-to-end walk both use it)
  useEffect(() => { (window as any).estimatorGo = (to: string) => navigate(to); (window as any).estimatorPath = pathname; }, [navigate, pathname]);
  return null;
}

/** The loading screen is part of the page's own HTML (artifact.html), so it is on screen before this script
 * has loaded. Here it is told which real start-up step is running, and taken away when start-up ends. */
function loading(stage: number | null, line?: string) {
  const el = document.getElementById("zl"); if (!el) return;
  if (stage === null) { el.classList.add("zl-out"); window.setTimeout(() => { if (el.classList.contains("zl-out")) el.hidden = true; }, 500); return; }
  el.hidden = false; el.classList.remove("zl-out");
  const status = document.getElementById("zl-status"); if (status && line) status.textContent = line;
  Array.from(document.getElementById("zl-steps")?.children ?? []).forEach((li, k) => { li.className = k < stage ? "done" : k === stage ? "on" : ""; });
}

type Phase = { state: "connecting" } | { state: "ready" } | { state: "absent" } | { state: "failed"; message: string };

function Root() {
  const [phase, setPhase] = useState<Phase>({ state: "connecting" });
  const [sample, setSample] = useState<any>(null);
  const [reach, setReach] = useState<Reach>({ passthrough: true, store: true });

  const connect = async () => {
    setPhase({ state: "connecting" }); loading(0, "Connecting to the Estimator");
    const claude = (window as any).claude;
    const mcp = claude?.use ? await claude.use("mcp") : null;
    if (!mcp) { setPhase({ state: "absent" }); return; }
    setMcp(mcp);
    try {
      await findServer(); await learnTools(); loading(1, "Reading your account and roles");
      // the application's own first question, asked here: a page that cannot say who the person is stops at
      // this card with the reason, and never falls through to the web build's sign-in screen
      const who: any = await api.get("/api/me");
      if (!who || typeof who !== "object" || !(who.email || who.user_id)) {
        const got = who === undefined ? "nothing" : typeof who === "string" ? `text: ${who.slice(0, 160)}` : JSON.stringify(who)?.slice(0, 160);
        setPhase({ state: "failed", message: `The connector answered, but not with an account (received ${got}). Reconnect the ${NAMES.join(" or ")} connector in Claude under Settings → Connectors, then try again.` });
        return;
      }
      // what this Estimator can serve decides what is drawn: a control that cannot work is not shown
      loading(2, "Loading the scope library and rules");
      const can = await probe(); setReach(can); hideWhatCannotWork(can);
      setPhase({ state: "ready" });
      claude.use("sample").then((s: any) => setSample(() => s)).catch(() => {});
      claude.use("desktop").then((d: any) => { if (d?.app) asDesktopApp(d); }).catch(() => {});
    } catch (e) {
      const err = toApiError(e); setPhase({ state: "failed", message: `${err.message} [${err.code}${(e as any)?.code ? ` · ${(e as any).code}` : ""}]` });
    }
  };
  useEffect(() => { void connect(); }, []);
  useEffect(() => { if (phase.state !== "connecting") loading(null); }, [phase]);

  if (phase.state === "ready") {
    return (
      <MemoryRouter>
        <RouteWatch />
        <App screens={{ home: (me) => <RHome me={me} />, workspace: (me) => <RStudio me={me} />, results: (me) => <RFullEstimate me={me} />, catalogue: (me) => <RLibrary me={me} /> }} />
        <RefineLayer />
        <ClaudeDock sample={sample} canRefine={reach.store} />
      </MemoryRouter>
    );
  }
  return (
    <div className="cx-gate">
      <div className="cx-card">
        <h2>Zennify Estimator</h2>
        {phase.state === "connecting" && <p>Connecting to the Estimator. Claude may ask you to allow this page to use the {NAMES.join(" or ")} connector.</p>}
        {phase.state === "absent" && (<>
          <p>Claude did not give this page a way to reach connectors. The page needs the connector named {NAMES.join(" or ")}: open the page inside Claude (not as a downloaded file), signed in to an account that has that connector, and allow it when Claude asks.</p>
          <button className="primary-btn" onClick={() => void connect()}>Try again</button>
        </>)}
        {phase.state === "failed" && (<>
          <p className="error-notice">{phase.message}</p>
          <button className="primary-btn" onClick={() => void connect()}>Try again</button>
        </>)}
      </div>
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(<React.StrictMode><Root /></React.StrictMode>);
