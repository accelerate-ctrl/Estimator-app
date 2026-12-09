import { useEffect, useState, type ReactNode } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { ApiError, api, devUser, setDevUser } from "./api";
import AdminShell from "./console/AdminShell";
import Admin from "./screens/Admin";
import Analytics from "./screens/Analytics";
import Audit from "./screens/Audit";
import CapabilityReview from "./screens/CapabilityReview";
import DataQuality from "./screens/DataQuality";
import Home from "./screens/MyEstimates";
import OfferingReview from "./screens/OfferingReview";
import OfferingRules from "./screens/console/OfferingRules";
import PatternChanges from "./screens/PatternChanges";
import Results from "./screens/Results";
import ScopeCatalogue from "./screens/ScopeCatalogue";
import ScopeItemMaintenance from "./screens/ScopeItemMaintenance";
import Sync from "./screens/Sync";
import Workspace from "./screens/Workspace";
import Candidates from "./screens/console/Candidates";
import Connector from "./screens/console/Connector";
import DatabaseAccess from "./screens/console/DatabaseAccess";
import Platforms from "./screens/console/Platforms";
import DatabaseConsole from "./screens/console/DatabaseConsole";
import Estimates from "./screens/console/Estimates";
import EstimatingHistory from "./screens/console/EstimatingHistory";
import EstimatingRateCard from "./screens/console/EstimatingRateCard";
import EstimatingRules from "./screens/console/EstimatingRules";
import Files from "./screens/console/Files";
import Health from "./screens/console/Health";
import ImportScopeItems from "./screens/console/ImportScopeItems";
import Jobs from "./screens/console/Jobs";
import Overview from "./screens/console/Overview";

export type Me = { user_id: string; email: string; display_name: string | null; roles: string[]; is_owner?: boolean };

/** The admin layer. Everything governed lives behind one entry point and one
 * rule: **you are an Administrator, or you are not in it**. The finer role
 * codes still exist in the database and are recorded on accounts — they are the
 * vocabulary for delegating parts of this layer in version 2 — but today only
 * ADMIN opens anything here, which is what the API enforces too
 * (backend/app/identity.py, GOVERNED).
 *
 * This list is the single source of truth: the Admin Console link in the bar,
 * the cards on /admin and the route guards all read it, so a screen can never
 * be reachable without being listed here. */
export const SECTIONS = ["Scope library", "Linkage", "Data", "Estimates", "Estimating", "Access", "System"] as const;
export type Section = (typeof SECTIONS)[number];
/** ownerOnly: the workspace owner alone (ESTIMATOR_OWNER_EMAIL), whatever roles an account holds. */
export type Area = { to: string; label: string; blurb: string; roles: string[]; section: Section; icon: string; ownerOnly?: boolean };

export const ADMIN_AREAS: Area[] = [
  // ---- Scope library ----
  { to: "/admin/candidates", section: "Scope library", icon: "◇", label: "Candidates",
    blurb: "Review and publish the Scope Items people proposed — one at a time or many at once — and add one yourself.",
    roles: ["ADMIN"] },
  { to: "/admin/scope-items", section: "Scope library", icon: "▤", label: "Scope Items",
    blurb: "Map an existing Scope Item by hand, retire one that should no longer be offered, or delete one permanently.",
    roles: ["ADMIN"] },
  { to: "/admin/scope-items/import", section: "Scope library", icon: "⇪", label: "Import from spreadsheet",
    blurb: "Upload a spreadsheet of Scope Items; columns are matched to the master's fields and every row waits for review.",
    roles: ["ADMIN"] },
  // ---- Linkage ----
  { to: "/admin/capability", section: "Linkage", icon: "⇄", label: "Capability Mapping Review",
    blurb: "Approve the Platform→L3 bridges, the Group→L4 bridges and each item's own narrowing.",
    roles: ["ADMIN"] },
  { to: "/admin/offering", section: "Linkage", icon: "◈", label: "Offering Mapping Review",
    blurb: "One decision per Scope Item — productised, enabling, a gap, or a delivery service — the business rulings, the auto-approved queue and what a later reference proposes.",
    roles: ["ADMIN"] },
  // ---- Data ----
  { to: "/admin/data-quality", section: "Data", icon: "◔", label: "Data Quality",
    blurb: "The gaps the database can see: items without a capability, without an offering, blanks in the source.",
    roles: ["ADMIN"] },
  { to: "/admin/patterns", section: "Data", icon: "∿", label: "Pattern changes",
    blurb: "What the collective store noticed: hours that moved under live estimates, tiers and quantities drifting, override trends.",
    roles: ["ADMIN"] },
  { to: "/admin/sync", section: "Data", icon: "↻", label: "Reference Synchronisation",
    blurb: "Load a new Capability Catalogue release and read its impact before anything moves.",
    roles: ["ADMIN"] },
  // ---- Estimates ----
  // EVERYONE'S ESTIMATES ARE THE WORKSPACE OWNER'S TO READ, and only here
  // (PLAN.md §28). An Administrator who is not the owner sees neither entry;
  // the API refuses them independently.
  { to: "/admin/estimates", section: "Estimates", icon: "≡", label: "All estimates",
    blurb: "Everyone's estimates, to read. Only the workspace owner sees this; nothing here changes an estimate.",
    roles: ["ADMIN"], ownerOnly: true },
  { to: "/admin/files", section: "Estimates", icon: "▣", label: "Files",
    blurb: "Every export and worksheet upload, with a fresh download link on request.",
    roles: ["ADMIN"], ownerOnly: true },
  // ---- Estimating (version 2, handoff_v2/docs/12 §6) ----
  { to: "/admin/estimating/rules", section: "Estimating", icon: "ƒ", label: "Rules",
    blurb: "The rule set every calculation runs on: the workbook's parameters, versioned; edit a draft, preview the impact, publish with a note.",
    roles: ["ADMIN"] },
  { to: "/admin/estimating/rate-card", section: "Estimating", icon: "$", label: "Rate card",
    blurb: "The Professional Services rate card prices and costs come from; upload a new export or edit a draft, then publish.",
    roles: ["ADMIN"] },
  { to: "/admin/estimating/history", section: "Estimating", icon: "⏲", label: "History",
    blurb: "Every published rule set and rate card, with its note, its diff and the estimates it recalculated.",
    roles: ["ADMIN"] },
  // ---- Access ----
  { to: "/admin/access", section: "Access", icon: "☺", label: "Users & roles",
    blurb: "Register accounts, grant and revoke the roles. Every change is recorded against you.",
    roles: ["ADMIN"] },
  { to: "/admin/platforms", section: "Access", icon: "⬡", label: "Platforms",
    blurb: "The GTM platform registry: which GSIM Platform stands for which canonical platform, and so which offerings its items may link to.",
    roles: ["ADMIN"] },
  { to: "/admin/database/access", section: "Access", icon: "⚿", label: "Database access",
    blurb: "Who can log in to the database directly, and the requests to add or remove someone.",
    roles: ["ADMIN"] },
  // ---- System ----
  { to: "/admin/audit", section: "System", icon: "☰", label: "Audit",
    blurb: "Every governed action, who took it, when, and through which channel.",
    roles: ["ADMIN"] },
  { to: "/admin/jobs", section: "System", icon: "⚙", label: "Jobs",
    blurb: "The register of every scheduled and triggered run; run the nightly statistics now.",
    roles: ["ADMIN"] },
  { to: "/admin/health", section: "System", icon: "♥", label: "Health",
    blurb: "The checks: database, migrations, storage, sources, release, version, connector.",
    roles: ["ADMIN"] },
  { to: "/admin/database/console", section: "System", icon: "▥", label: "Database console",
    blurb: "Ask the database a read-only question.",
    roles: ["ADMIN"] },
  { to: "/admin/connector", section: "System", icon: "✦", label: "Connector",
    blurb: "What the Claude connector exposes, how to add it, and how much it is used.",
    roles: ["ADMIN"] },
];

export function areasFor(me: Me) {
  return ADMIN_AREAS.filter((a) => a.roles.some((r) => me.roles.includes(r))
    && (!a.ownerOnly || me.is_owner === true));
}

/** Adding a Scope Item to the shared library is the admin layer's, not an
 * estimator's — the same rule the API enforces (identity.GOVERNED). */
export const LIBRARY_ROLES = ["ADMIN"];
export const canUseLibrary = (me: Me) => LIBRARY_ROLES.some((r) => me.roles.includes(r));

/* Sign-in and sign-out, now that this application owns the session.
 *
 * Three versions were built against the Identity-Aware Proxy and none of them
 * could do what was asked, for one reason: the proxy owned the session. It
 * chose where the browser went after signing out, and it started the round trip
 * to Google, so it decided whether an address was ever offered. v1.4.1 tried to
 * remember "signed out" here, which the proxy never let us render; v1.5.0
 * guessed at a Google endpoint and got 400; v1.6.0 moved the front door onto a
 * backend the proxy is not attached to, which fixed the address but not the
 * session.
 *
 * From v1.8.0 this application signs people in itself (backend/app/modules/auth.py),
 * with the product owner's approval to change TRD-SEC-001. Both controls are now
 * ordinary links to our own endpoints, and both do exactly what they say:
 *
 *   /auth/login    starts the round trip with prompt=select_account, so Google
 *                  asks which address every time, and hd=zennify.com so the
 *                  Zennify ones are offered first.
 *   /auth/logout   deletes this application's session cookie and lands on the
 *                  welcome page. It asks Google nothing: the person's Google
 *                  account is still theirs and still signed in elsewhere, which
 *                  is what "end the app session only" means.
 *
 * Locally there is no Google and no session cookie: the stub identity header is
 * the whole contract, so sign-out clears it and returns to the same front door
 * through the same address.
 */
const SIGN_IN = "/auth/login";
const SIGN_OUT = "/auth/logout";

export function signOut() {
  setDevUser(null);                       // locally, the stub header is the session
  // replace, not assign: the workspace must not be left sitting one Back press
  // behind the front door. It is not the whole answer — the shell is served
  // no-store and reloads out of the back/forward cache (main.tsx), so an older
  // entry cannot render it either — but leaving the address in history at all
  // is an invitation this does not need to extend.
  window.location.replace(SIGN_OUT);
}

/** Screens a build may draw in place of the shared ones, and an entry of its own for the account menu. The artifact
 * build always draws them; the web build draws them for a person who has chosen the new screens (main.tsx). */
export type ScreenOverrides = { home?: (me: Me) => ReactNode; workspace?: (me: Me) => ReactNode; results?: (me: Me) => ReactNode; catalogue?: (me: Me) => ReactNode; catalogueLabel?: string; menu?: ReactNode };

export default function App({ screens }: { screens?: ScreenOverrides } = {}) {
  const [me, setMe] = useState<Me | null>(null);
  const [release, setRelease] = useState<any>(null);
  const [authError, setAuthError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    setAuthError(null);
    try {
      const who = await api.get("/api/me");
      setMe(who);
    } catch (e) {
      setAuthError(e as ApiError);
      setLoading(false);
      return;
    }
    // THE RELEASE IS NOT PART OF SIGNING IN. It feeds the "Catalogue vX" badge
    // in the top bar and nothing else, and it used to share the try above — so
    // a transient 500 on that one endpoint set authError and threw a fully
    // signed-in person out to the sign-in screen, which then told them
    // "Signing in again will not clear this; it needs an administrator." The
    // Landing's button runs a full Google round trip, which cannot fix a broken
    // release endpoint. The badge is allowed to be missing; the session is not.
    try {
      setRelease(await api.get("/api/reference/release"));
    } catch {
      setRelease(null);
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => {
    load();
  }, []);

  if (loading) return <div className="landing loading">Loading…</div>;
  // Behind the proxy you only reach this when identity is missing or refused;
  // locally it is the development front door. Being signed in means being in —
  // there is no "continue" step between being known and being able to work.
  if (authError || !me) return <Landing error={authError} onRetry={load} />;

  return (
    <div>
      <Topbar me={me} release={release} catalogueLabel={screens?.catalogueLabel} menu={screens?.menu} />
      <Routes>
        <Route path="/" element={screens?.home ? screens.home(me) : <Home me={me} />} />
        <Route path="/catalogue" element={screens?.catalogue ? screens.catalogue(me) : <Framed><ScopeCatalogue /></Framed>} />
        <Route path="/analytics" element={<Framed><Analytics me={me} /></Framed>} />
        <Route path="/estimates/:estimateId" element={screens?.workspace ? screens.workspace(me) : <Workspace me={me} />} />
        <Route path="/estimates/:estimateId/results/:revisionId" element={screens?.results ? screens.results(me) : <Framed><Results me={me} /></Framed>} />
        {/* the console: one shell, every governed screen inside it, guarded by
            the same list the sidebar reads */}
        <Route path="/admin" element={<AdminShell me={me} />}>
          <Route index element={<Overview me={me} />} />
          <Route path="candidates" element={<Candidates />} />
          <Route path="scope-items" element={<ScopeItemMaintenance />} />
          <Route path="scope-items/import" element={<ImportScopeItems />} />
          <Route path="capability" element={<CapabilityReview />} />
          <Route path="offering" element={<OfferingReview />} />
          <Route path="offering/rules" element={<OfferingRules />} />
          <Route path="data-quality" element={<DataQuality />} />
          <Route path="patterns" element={<PatternChanges />} />
          <Route path="sync" element={<Sync />} />
          <Route path="estimates" element={<Estimates />} />
          <Route path="estimating/rules" element={<EstimatingRules />} />
          <Route path="estimating/rate-card" element={<EstimatingRateCard />} />
          <Route path="estimating/history" element={<EstimatingHistory />} />
          <Route path="files" element={<Files />} />
          <Route path="access" element={<Admin me={me} />} />
          <Route path="database/access" element={<DatabaseAccess />} />
          <Route path="platforms" element={<Platforms />} />
          <Route path="audit" element={<Audit />} />
          <Route path="jobs" element={<Jobs />} />
          <Route path="health" element={<Health />} />
          <Route path="database/console" element={<DatabaseConsole />} />
          <Route path="connector" element={<Connector />} />
        </Route>
        {/* the addresses the console's screens had before they moved under it */}
        <Route path="/admin/gsim" element={<Navigate to="/admin/candidates" replace />} />
        <Route path="/data-quality" element={<Navigate to="/admin/data-quality" replace />} />
        <Route path="/sync" element={<Navigate to="/admin/sync" replace />} />
        <Route path="/audit" element={<Navigate to="/admin/audit" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </div>
  );
}

function Framed({ children }: { children: React.ReactNode }) {
  return <div className="content">{children}</div>;
}

/** The navigation bar.
 *
 * One bar, always in the same place, carrying every destination the account can
 * reach: the wordmark goes home, the links name where they go and light up
 * where you are, and the account menu holds who you are and the way out. An
 * account that is not an Administrator sees no Admin Console link, because
 * there is nothing behind it for them.
 */
function Topbar({ me, release, catalogueLabel = "Scope catalogue", menu }: { me: Me; release: any; catalogueLabel?: string; menu?: ReactNode }) {
  const nav = useNavigate();
  const { pathname } = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const admin = areasFor(me).length > 0;

  const links: Array<{ to: string; label: string; match: (p: string) => boolean }> = [
    { to: "/", label: "My estimates", match: (p) => p === "/" || p.startsWith("/estimates") },
    { to: "/catalogue", label: catalogueLabel, match: (p) => p.startsWith("/catalogue") },
    { to: "/analytics", label: "Analytics", match: (p) => p.startsWith("/analytics") },
  ];
  if (admin) links.push({ to: "/admin", label: "Admin Console", match: (p) => p.startsWith("/admin") || ["/data-quality", "/sync", "/audit"].includes(p) });

  // a click anywhere else closes the account menu
  useEffect(() => {
    if (!menuOpen) return;
    const close = () => setMenuOpen(false);
    window.addEventListener("click", close);
    return () => window.removeEventListener("click", close);
  }, [menuOpen]);

  return (
    <nav className="topbar" aria-label="Primary">
      <button className="brand" onClick={() => nav("/")} aria-label="Zennify Estimator — home">
        <img src="/brand/zennify-wordmark-light.png" alt="Zennify" />
      </button>
      <span className="divider" />
      <span className="wordmark-sm">ESTIMATOR</span>

      <div className="navlinks">
        {links.map((l) => (
          <Link
            key={l.to}
            to={l.to}
            className={l.match(pathname) ? "navlink active" : "navlink"}
            aria-current={l.match(pathname) ? "page" : undefined}
            data-testid={`nav-${l.to === "/" ? "estimates" : l.to.replace(/\//g, "")}`}
          >
            {l.label}
          </Link>
        ))}
      </div>

      <span className="spacer" />
      <span className="release" data-testid="release-badge">Catalogue {release?.release_label ?? "…"}</span>

      <div className="account" onClick={(e) => e.stopPropagation()}>
        <button
          className={menuOpen ? "account-btn open" : "account-btn"}
          onClick={() => setMenuOpen(!menuOpen)}
          aria-haspopup="menu"
          aria-expanded={menuOpen}
          data-testid="account-menu"
        >
          <span className="avatar">{(me.display_name || me.email).trim().charAt(0).toUpperCase()}</span>
          <span className="addr">{me.email}</span>
          <span className="caret">▾</span>
        </button>
        {menuOpen && (
          <div className="menu" role="menu">
            <div className="who">
              <b>{me.display_name || me.email.split("@")[0]}</b>
              <span>{me.email}</span>
            </div>
            <div className="roles">
              {admin
                ? "Administrator — the Admin Console is open to you, and your estimates are your own."
                : "Your estimates are private to you. The Admin Console is the only thing a role opens."}
            </div>
            <Link to="/" role="menuitem" onClick={() => setMenuOpen(false)}>My estimates</Link>
            <Link to="/catalogue" role="menuitem" onClick={() => setMenuOpen(false)}>{catalogueLabel}</Link>
            <Link to="/analytics" role="menuitem" onClick={() => setMenuOpen(false)}>Analytics</Link>
            {admin && <Link to="/admin" role="menuitem" onClick={() => setMenuOpen(false)}>Admin Console</Link>}
            {menu}
            <a
              className="out"
              href={SIGN_OUT}
              role="menuitem"
              data-testid="sign-out"
              onClick={(e) => { e.preventDefault(); signOut(); }}
            >
              Sign out
            </a>
          </div>
        )}
      </div>
    </nav>
  );
}

/** Where you are, how to get back one step, and every step back to home — one
 * line, every screen. The arrow is history-aware (it undoes the last move, which
 * is what people mean by "back"); the trail is structural (it names the parents,
 * which is what they mean by "up"). Both, because they answer different
 * questions and a screen with only the second one strands you. */
export function BackLink({ to, label = "Back" }: { to?: string; label?: string }) {
  const nav = useNavigate();
  return (
    <button
      type="button"
      className="backbtn"
      data-testid="back"
      aria-label={label}
      onClick={() => (to ? nav(to) : window.history.length > 1 ? nav(-1) : nav("/"))}
    >
      <span aria-hidden="true">←</span> {label}
    </button>
  );
}

export function Breadcrumbs({ trail, back }: { trail: Array<{ label: string; to?: string }>; back?: string }) {
  return (
    <nav className="crumbs" aria-label="Breadcrumb" data-testid="breadcrumbs">
      <BackLink to={back} />
      <span className="sep" aria-hidden="true">/</span>
      <Link to="/">My estimates</Link>
      {trail.map((c, i) => (
        <span key={i}>
          <span className="sep" aria-hidden="true">/</span>
          {c.to ? <Link to={c.to}>{c.label}</Link> : <span aria-current="page">{c.label}</span>}
        </span>
      ))}
    </nav>
  );
}

function GoogleMark({ size = 19 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
      <path fill="#EA4335" d="M24 9.5c3.5 0 6.6 1.2 9 3.6l6.7-6.7C35.6 2.6 30.2 0 24 0 14.6 0 6.5 5.4 2.6 13.2l7.8 6.1C12.3 13.2 17.7 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.5 24.5c0-1.6-.15-3.2-.44-4.7H24v9h12.7c-.55 3-2.2 5.5-4.7 7.2l7.6 5.9c4.4-4.1 6.9-10.2 6.9-17.4z" />
      <path fill="#FBBC05" d="M10.4 28.7c-.5-1.5-.8-3-.8-4.7s.3-3.2.8-4.7l-7.8-6.1C1 16.4 0 20.1 0 24s1 7.6 2.6 10.8l7.8-6.1z" />
      <path fill="#34A853" d="M24 48c6.5 0 11.9-2.1 15.9-5.8l-7.6-5.9c-2.1 1.4-4.8 2.3-8.3 2.3-6.3 0-11.7-3.7-13.6-9.8l-7.8 6.1C6.5 42.6 14.6 48 24 48z" />
    </svg>
  );
}

/** The prototype's sign-in screen: the pitch on the left, the account gate on
 * the right. This application performs the sign-in itself (/auth/login, a
 * Google round trip, a session cookie it signs), so this appears only when
 * that session is missing or refused; the button starts the round trip. */
function Landing({ error, onRetry }: { error: ApiError | null; onRetry: () => void }) {
  const denied = error && error.status === 403;
  const isLocal = ["localhost", "127.0.0.1"].includes(window.location.hostname);
  const [stub, setStub] = useState(devUser() ?? "");
  return (
    <div className="landing">
      <div className="pitch">
        <img className="art art-main" src="/brand/landing-illustration.png" alt="" aria-hidden="true" />
        <img className="art art-swoosh" src="/brand/landing-swoosh.png" alt="" aria-hidden="true" />
        <div className="mark">
          <img className="zen" src="/brand/zennify-wordmark-dark.png" alt="Zennify" />
          <span className="bar" />
          <span className="est">ESTIMATOR</span>
        </div>
        <div className="middle">
          <div className="eyebrow">INTERNAL TOOL &middot; SCOPE &amp; ESTIMATION</div>
          <h1>
            Scope it once,<br />
            estimate it <em>the same way every time.</em>
          </h1>
          <p className="lede">
            Pick Scope Items from the shared library or import a Scope Definition Worksheet. The estimator
            resolves hours by role and by platform from the governed catalogue, keeps the capability and
            offering trace on every line, turns the scope into a timeline, a staffing plan, revenue and
            margin by the governed rule set and rate card, and exports the full estimate to Excel.
          </p>
          <div className="chips">
            <span>Shared scope library</span>
            <span>SDW import</span>
            <span>Excel export</span>
            <span>Full estimate</span>
            <span>Live analytics</span>
          </div>
        </div>
        <div className="foot">
          Every calculation is a full estimate: eight phases, a staffing plan by week, revenue with
          contingency, cost and margin, from the rule set and rate card published in the Admin Console.
        </div>
      </div>

      <div className="gate">
        <div className="col">
          <div className="card-l">
            <h2>Sign in</h2>
            <p className="sub">Use your Zennify Google account. Estimates are stored under your address.</p>
            {denied ? (
              <div data-testid="access-denied" style={{ marginBottom: "14px" }}>
                <p className="error-notice">{error!.message}</p>
                <p className="muted small">
                  Access is restricted to the Estimator Workspace group. Contact your administrator for access.
                </p>
              </div>
            ) : error ? (
              <div data-testid="signin-error" style={{ marginBottom: "14px" }}>
                <p className="error-notice">{error.message}</p>
                <p className="muted small">
                  {error.code ? `${error.code} — s` : "S"}igning in again will not clear this; it needs an
                  administrator.
                </p>
              </div>
            ) : null}
            {/* Behind the proxy this panel is only ever reached with an
                identity that was refused, so the way forward is never "try the
                same account again": a refused account has to be put down before
                another can be picked up, and only the proxy can do that. So the
                button clears the proxy's cookie — which returns to the welcome
                page, where signing in offers the account chooser again. With no
                identity at all it is simply the way back to the front door.
                Locally there is neither proxy nor Google, and the same button
                asks the application again with whatever stub identity is set. */}
            <button className="google-btn primary-btn" data-testid="sign-in"
                    onClick={() => (isLocal ? onRetry() : window.location.assign(SIGN_IN))}>
              <GoogleMark />
              {denied ? "Sign in with a different account" : "Sign in with Google"}
            </button>
            <div className="split">
              <span className="rule" />
              <span className="label">ZENNIFY WORKSPACE</span>
              <span className="rule" />
            </div>
            <p className="restricted">
              Access is limited to <b>@zennify.com</b> accounts. Signing in is all you need to build
              estimates; the Admin Console is the one thing an Administrator has to grant.
            </p>
            {isLocal && (
              <div className="stub">
                <span className="muted small">Local development identity (the same header contract as the proxy):</span>
                <input
                  placeholder="you@zennify.com"
                  value={stub}
                  onChange={(e) => setStub(e.target.value)}
                  data-testid="dev-stub-email"
                />
                <button
                  className="secondary"
                  onClick={() => {
                    setDevUser(stub || null);
                    onRetry();
                  }}
                >
                  Use identity
                </button>
              </div>
            )}
          </div>
          <div className="note">
            THE FRONT DOOR IS THIS SITE'S ROOT ADDRESS · SIGNING IN GOES THROUGH GOOGLE AND ASKS
            WHICH ADDRESS TO USE · THIS PANEL APPEARS ONLY WHEN THE SESSION IS MISSING OR REFUSED
          </div>
        </div>
      </div>
    </div>
  );
}
