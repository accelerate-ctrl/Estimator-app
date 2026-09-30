import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { api } from "../api";
import { ADMIN_AREAS, SECTIONS, areasFor, type Me } from "../App";
import { ago } from "./components";

/** The Admin Console's shell (PLAN.md §19, Part C): a dark sidebar with the
 * sections, a status strip with the facts an Administrator wants at a glance,
 * and the screen. It sits under the application's one top bar, so the way
 * back to the estimator and the account menu are where they always are.
 *
 * ADMIN_AREAS is still the single source of truth: the sidebar, the overview's
 * screen grid and the guard all read it. An account that is not an
 * Administrator gets the same two answers it always did — "nothing to
 * administer" on the index, "not open to your account" on a screen — and the
 * API refuses independently. */
export default function AdminShell({ me }: { me: Me }) {
  const location = useLocation();
  const mine = areasFor(me);
  // an owner-only screen (PLAN.md §28), reached by its address by an
  // Administrator who is not the workspace owner
  const here = ADMIN_AREAS.find((a) => location.pathname === a.to || location.pathname.startsWith(a.to + "/"));
  const deniedArea = here?.ownerOnly && !mine.some((a) => a.to === here.to) ? here : null;
  // DARK BY DEFAULT, and remembered per browser. localStorage throws in a
  // private window and returns nothing on a fresh one, so every access is
  // guarded and the fallback is the default rather than a crash.
  const [theme, setTheme] = useState<"dark" | "light">(() => {
    try {
      return window.localStorage.getItem("estimator-console-theme") === "light" ? "light" : "dark";
    } catch {
      return "dark";
    }
  });
  useEffect(() => {
    try {
      window.localStorage.setItem("estimator-console-theme", theme);
    } catch {
      /* a preference we could not save is not worth an error */
    }
  }, [theme]);
  const [status, setStatus] = useState<any>(null);
  const [collapsed, setCollapsed] = useState(false);

  useEffect(() => {
    if (!mine.length) return;
    let live = true;
    const load = () => api.get("/api/admin/overview").then((d) => live && setStatus(d)).catch(() => live && setStatus({ error: true }));
    load();
    const t = setInterval(load, 60_000);
    return () => { live = false; clearInterval(t); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [me.user_id, location.pathname]);

  if (!mine.length) {
    const isIndex = location.pathname.replace(/\/$/, "") === "/admin";
    const area = ADMIN_AREAS.find((a) => location.pathname === a.to || location.pathname.startsWith(a.to + "/"));
    return (
      <div className="content">
        {isIndex || !area ? (
          <div className="admin-denied" data-testid="admin-nothing">
            <div className="eyebrow">ADMIN CONSOLE</div>
            <h1>Nothing to administer</h1>
            <p>
              Your account holds no governed role, so there is nothing here for it. Building estimates needs no role at
              all; the console is the <b>Administrator</b>'s, and an Administrator grants the role under Access.
            </p>
            <Link className="primary-btn" to="/">← Back to my estimates</Link>
          </div>
        ) : (
          <div className="admin-denied" data-testid="admin-denied">
            <div className="eyebrow">ADMIN CONSOLE</div>
            <h1>{area.label} is not open to your account</h1>
            <p>
              The whole administration layer is the <b>Administrator</b>'s. Your account holds{" "}
              {me.roles.length
                ? <b>{me.roles.map((r) => r.replaceAll("_", " ").toLowerCase()).join(", ")}</b>
                : <b>no roles</b>}
              , which does not include it.
            </p>
            <p className="muted small">
              An Administrator grants the role under Access administration; the first one is granted at deployment.
            </p>
            <Link className="primary-btn" to="/">← Back to my estimates</Link>
          </div>
        )}
      </div>
    );
  }

  const jobs: any[] = status?.jobs ?? [];
  const job = (name: string) => jobs.find((j) => j.job_name === name);
  const tone = (j: any) => !j || j.status === "NEVER_RUN" ? "quiet" : j.status === "SUCCEEDED" ? "good" : j.status === "RUNNING" ? "wait" : "bad";
  const attention = status?.attention?.length ?? 0;

  return (
    <div className={`console ${collapsed ? "collapsed" : ""}`} data-theme={theme} data-testid="admin-shell">
      <aside className="console-side" aria-label="Admin Console">
        <div className="side-head">
          <span className="eyebrow">ADMIN CONSOLE</span>
          <button className="linklike" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? "Expand navigation" : "Collapse navigation"} data-testid="side-toggle">
            {collapsed ? "»" : "«"}
          </button>
        </div>
        <NavLink to="/admin" end className={({ isActive }) => `side-link ${isActive ? "active" : ""}`} data-testid="side-/admin">
          <span className="ic">◫</span><span className="lbl">Overview{attention ? <span className="badge-n" data-testid="side-attention">{attention}</span> : null}</span>
        </NavLink>
        {SECTIONS.map((section) => {
          const areas = mine.filter((a) => a.section === section);
          if (!areas.length) return null;
          return (
            <div className="side-section" key={section}>
              <div className="side-title">{section}</div>
              {areas.map((a) => (
                <NavLink key={a.to} to={a.to} end={a.to === "/admin/scope-items"} className={({ isActive }) => `side-link ${isActive ? "active" : ""}`}
                         data-testid={`side-${a.to}`}>
                  <span className="ic">{a.icon}</span><span className="lbl">{a.label}</span>
                </NavLink>
              ))}
            </div>
          );
        })}
        <div className="side-foot">
          <div className="who">{me.email}</div>
          <button className="theme-toggle" data-testid="theme-toggle"
                  aria-pressed={theme === "dark"}
                  title={theme === "dark" ? "Switch to the light theme" : "Switch to the dark theme"}
                  onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
            <span className="ic">{theme === "dark" ? "☾" : "☀"}</span>
            <span className="label">{theme === "dark" ? "Dark" : "Light"}</span>
          </button>
          <Link to="/" className="side-link back" data-testid="side-back">← Back to the estimator</Link>
        </div>
      </aside>

      <div className="console-main">
        <div className="status-strip" data-testid="status-strip">
          <span className={`env ${status?.environment ?? ""}`}>{status?.environment ?? me.roles.length ? status?.environment ?? "…" : ""}</span>
          <span className="fact">v{status?.version ?? "…"}</span>
          <span className="fact">catalogue {status?.release?.label ?? "…"}</span>
          {status?.instance && <span className="fact" title={status.instance}>db {status.instance.split(":").at(-1)}</span>}
          <span className={`fact job ${tone(job("catalogue-sync"))}`} title={job("catalogue-sync")?.schedule}>
            sync {job("catalogue-sync")?.last_run ? ago(job("catalogue-sync").last_run.started_at) : "never"}
          </span>
          <span className={`fact job ${tone(job("insight-nightly"))}`} title={job("insight-nightly")?.schedule}>
            nightly {job("insight-nightly")?.last_run ? ago(job("insight-nightly").last_run.started_at) : "never"}
          </span>
          <span className="spacer" />
          {status?.error && <span className="fact bad">overview unavailable</span>}
          <Link to="/admin/health" className="fact link">health</Link>
        </div>
        <div className="console-content">
          {deniedArea ? (
            // an Administrator who opens an owner-only screen by its address
            // is told so plainly, instead of meeting the API's 403 mid-screen
            <div className="admin-denied" data-testid="admin-owner-only">
              <div className="eyebrow">ADMIN CONSOLE</div>
              <h1>{deniedArea.label} is the workspace owner's</h1>
              <p>
                Everyone's estimates — and the screens that show them — are read by the workspace owner alone.
                Your own estimates are always under <b>My estimates</b>.
              </p>
              <Link className="primary-btn" to="/admin">← Back to the console</Link>
            </div>
          ) : <Outlet />}
        </div>
      </div>
    </div>
  );
}
