import { useEffect, useState } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { ApiError, api, devUser, setDevUser } from "./api";
import Admin from "./screens/Admin";
import AdminHome from "./screens/AdminHome";
import Audit from "./screens/Audit";
import CapabilityReview from "./screens/CapabilityReview";
import DataQuality from "./screens/DataQuality";
import GsimAdmin from "./screens/GsimAdmin";
import Home from "./screens/MyEstimates";
import OfferingReview from "./screens/OfferingReview";
import PatternChanges from "./screens/PatternChanges";
import Results from "./screens/Results";
import ScopeCatalogue from "./screens/ScopeCatalogue";
import ScopeItemMaintenance from "./screens/ScopeItemMaintenance";
import Sync from "./screens/Sync";
import Workspace from "./screens/Workspace";

export type Me = { user_id: string; email: string; display_name: string | null; roles: string[] };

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
export const ADMIN_AREAS: Array<{ to: string; label: string; blurb: string; roles: string[] }> = [
  {
    to: "/admin/gsim",
    label: "Scope Item Administration",
    blurb: "Add a Scope Item to the shared library, and review and publish the candidates others proposed.",
    roles: ["ADMIN"],
  },
  {
    to: "/admin/scope-items",
    label: "Scope Item Maintenance",
    blurb: "Map an existing Scope Item by hand, retire one that should no longer be offered, or delete one permanently.",
    roles: ["ADMIN"],
  },
  {
    to: "/admin/capability",
    label: "Capability Mapping Review",
    blurb: "Approve the Platform→L3 bridges, the Group→L4 bridges and each item's own narrowing.",
    roles: ["ADMIN"],
  },
  {
    to: "/admin/offering",
    label: "Offering Mapping Review",
    blurb: "Approve the commercial exceptions and classifications that deviate from the catalogue.",
    roles: ["ADMIN"],
  },
  {
    to: "/admin/patterns",
    label: "Pattern changes",
    blurb: "What the collective store noticed: hours that moved under live estimates, tiers and quantities drifting, override trends.",
    roles: ["ADMIN"],
  },
  {
    to: "/data-quality",
    label: "Data Quality",
    blurb: "The gaps the database can see: items without a capability, without an offering, blanks in the source.",
    roles: ["ADMIN"],
  },
  {
    to: "/sync",
    label: "Reference Synchronisation",
    blurb: "Load a new Capability Catalogue release and read its impact before anything moves.",
    roles: ["ADMIN"],
  },
  {
    to: "/audit",
    label: "Audit",
    blurb: "Every governed action, who took it and when.",
    roles: ["ADMIN"],
  },
  {
    to: "/admin/access",
    label: "Access administration",
    blurb: "Grant and revoke the eight roles. Every change is recorded against you.",
    roles: ["ADMIN"],
  },
];

export function areasFor(me: Me) {
  return ADMIN_AREAS.filter((a) => a.roles.some((r) => me.roles.includes(r)));
}

/** Adding a Scope Item to the shared library is the admin layer's, not an
 * estimator's — the same rule the API enforces (identity.GOVERNED). */
export const LIBRARY_ROLES = ["ADMIN"];
export const canUseLibrary = (me: Me) => LIBRARY_ROLES.some((r) => me.roles.includes(r));

const ENTERED = "estimator-entered";
const SIGN_OUT = "/?gcp-iap-mode=CLEAR_LOGIN_COOKIE";

/** Signing out has to land you back at the front door, not at a shell you are
 * no longer signed in to. The Identity-Aware Proxy clears its own cookie; what
 * it cannot know is that this tab already walked through the door, so the door
 * is closed here first. The development identity stub goes with it, so signing
 * out means the same thing locally as it does behind the proxy. */
export function signOut() {
  try {
    window.sessionStorage.removeItem(ENTERED);
  } catch {
    /* a private window had nothing to clear */
  }
  setDevUser(null);
  window.location.assign(SIGN_OUT);
}

export default function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [entered, setEntered] = useState<boolean>(() => {
    try {
      return window.sessionStorage.getItem(ENTERED) === "1";
    } catch {
      return false;
    }
  });
  const [release, setRelease] = useState<any>(null);
  const [authError, setAuthError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    setAuthError(null);
    try {
      const who = await api.get("/api/me");
      setMe(who);
      setRelease(await api.get("/api/reference/release"));
    } catch (e) {
      setAuthError(e as ApiError);
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => {
    load();
  }, []);

  if (loading) return <div className="landing loading">Loading…</div>;
  // Identity-Aware Proxy authenticates before any request reaches the app, so
  // an authenticated user never sees this: the landing appears only when the
  // proxy identity is missing or refused.
  if (authError || !me) return <Landing error={authError} onRetry={load} />;
  // the proxy has authenticated; the workspace still opens through its own
  // front door, so who you are signed in as is never a mystery. A deep link
  // (a shared estimate, a review queue) goes straight through — the door is
  // the front of the application, not a toll on every URL.
  if (!entered && window.location.pathname === "/")
    return (
      <Landing
        error={null}
        onRetry={load}
        me={me}
        onEnter={() => {
          try {
            window.sessionStorage.setItem(ENTERED, "1");
          } catch {
            /* a private window simply asks again next time */
          }
          setEntered(true);
        }}
      />
    );

  return (
    <div>
      <Topbar me={me} release={release} />
      <Routes>
        <Route path="/" element={<Home me={me} />} />
        <Route path="/catalogue" element={<Framed><ScopeCatalogue /></Framed>} />
        <Route path="/estimates/:estimateId" element={<Workspace me={me} />} />
        <Route path="/estimates/:estimateId/results/:revisionId" element={<Framed><Results /></Framed>} />
        <Route path="/admin" element={<Framed><AdminHome me={me} /></Framed>} />
        {/* every governed screen is guarded by the same list the menu reads */}
        <Route path="/admin/gsim" element={<Guard me={me} to="/admin/gsim"><GsimAdmin /></Guard>} />
        <Route path="/admin/scope-items" element={<Guard me={me} to="/admin/scope-items"><ScopeItemMaintenance /></Guard>} />
        <Route path="/admin/capability" element={<Guard me={me} to="/admin/capability"><CapabilityReview /></Guard>} />
        <Route path="/admin/offering" element={<Guard me={me} to="/admin/offering"><OfferingReview /></Guard>} />
        <Route path="/admin/patterns" element={<Guard me={me} to="/admin/patterns"><PatternChanges /></Guard>} />
        <Route path="/data-quality" element={<Guard me={me} to="/data-quality"><DataQuality /></Guard>} />
        <Route path="/sync" element={<Guard me={me} to="/sync"><Sync /></Guard>} />
        <Route path="/audit" element={<Guard me={me} to="/audit"><Audit /></Guard>} />
        <Route path="/admin/access" element={<Guard me={me} to="/admin/access"><Admin me={me} /></Guard>} />
        <Route path="*" element={<Navigate to="/" />} />
      </Routes>
    </div>
  );
}

function Framed({ children }: { children: React.ReactNode }) {
  return <div className="content">{children}</div>;
}

/** A governed screen renders only for a role that holds it. Someone without it
 * is told so plainly and sent back — never shown the screen with its actions
 * failing one by one against the API. The API refuses them independently; this
 * is the interface keeping the same promise. */
function Guard({ me, to, children }: { me: Me; to: string; children: React.ReactNode }) {
  const area = ADMIN_AREAS.find((a) => a.to === to)!;
  const allowed = area.roles.some((r) => me.roles.includes(r));
  if (allowed) return <div className="content">{children}</div>;
  return (
    <div className="content">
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
    </div>
  );
}

/** The navigation bar.
 *
 * One bar, always in the same place, carrying every destination the account can
 * reach: the wordmark goes home, the links name where they go and light up
 * where you are, and the account menu holds who you are and the way out. An
 * account that is not an Administrator sees no Admin Console link, because
 * there is nothing behind it for them.
 */
function Topbar({ me, release }: { me: Me; release: any }) {
  const nav = useNavigate();
  const { pathname } = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const admin = areasFor(me).length > 0;

  const links: Array<{ to: string; label: string; match: (p: string) => boolean }> = [
    { to: "/", label: "My estimates", match: (p) => p === "/" || p.startsWith("/estimates") },
    { to: "/catalogue", label: "Scope catalogue", match: (p) => p.startsWith("/catalogue") },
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
                ? "Administrator — the governed screens are open to you."
                : me.roles.includes("ESTIMATOR")
                  ? "Estimator — your estimates are private to you."
                  : "No role assigned yet. An Administrator grants roles."}
            </div>
            <Link to="/" role="menuitem" onClick={() => setMenuOpen(false)}>My estimates</Link>
            <Link to="/catalogue" role="menuitem" onClick={() => setMenuOpen(false)}>Scope catalogue</Link>
            {admin && <Link to="/admin" role="menuitem" onClick={() => setMenuOpen(false)}>Admin Console</Link>}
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
 * the right. The Identity-Aware Proxy performs the actual sign-in before the
 * application loads, so this appears only when that identity is missing or
 * refused — the button simply retries. */
function Landing({ error, onRetry, me, onEnter }: {
  error: ApiError | null;
  onRetry: () => void;
  me?: Me;
  onEnter?: () => void;
}) {
  const denied = error && error.status === 403;
  const isLocal = ["localhost", "127.0.0.1"].includes(window.location.hostname);
  const [stub, setStub] = useState(devUser() ?? "");
  const initial = (me?.display_name || me?.email || "Z").trim().charAt(0).toUpperCase();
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
          <div className="eyebrow">INTERNAL TOOL · SCOPE &amp; ESTIMATION</div>
          <h1>
            Scope it once,<br />
            estimate it <em>the same way every time.</em>
          </h1>
          <p className="lede">
            Pick Scope Items from the shared library or import a Scope Definition Worksheet. Version 1
            resolves hours by role and by platform from the governed catalogue, keeps the capability and
            offering trace on every line, and exports the full estimate to Excel.
          </p>
          <div className="chips">
            <span>Shared scope library</span>
            <span>SDW import</span>
            <span>Excel export</span>
          </div>
        </div>
        <div className="foot">
          Version 1 resolves hours only. Rates, timeline, revenue and margin arrive with version 2; the
          columns exist and stay empty until then.
        </div>
      </div>

      <div className="gate">
        <div className="col">
          <div className="card-l">
            {me && onEnter ? (
              <div data-testid="signed-in">
                <h2>Signed in</h2>
                <p className="sub">Estimates you build are stored under your address and are private to you.</p>
                <div className="account">
                  <span className="avatar">{initial}</span>
                  <span className="who">
                    <b>{me.display_name || me.email.split("@")[0]}</b>
                    <span className="addr">{me.email}</span>
                  </span>
                  <GoogleMark size={16} />
                </div>
                <p>
                  <button className="google-btn primary-btn" onClick={onEnter} data-testid="enter-app">
                    Continue to the Estimator
                  </button>
                </p>
                <p className="restricted">
                  {me.roles.length
                    ? <>Your roles: <b>{me.roles.map((r) => r.replaceAll("_", " ").toLowerCase()).join(", ")}</b>.</>
                    : <>Signing in is all you need to build estimates. The admin console is the one thing
                        an Administrator has to grant.</>}
                </p>
                <p className="restricted">
                  Not you?{" "}
                  <a href={SIGN_OUT} data-testid="sign-out-landing"
                     onClick={(e) => { e.preventDefault(); signOut(); }}>
                    Sign out of the workspace
                  </a>.
                </p>
              </div>
            ) : (
            <>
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
            <button className="google-btn" onClick={onRetry}>
              <GoogleMark />
              Sign in with Google
            </button>
            <div className="split">
              <span className="rule" />
              <span className="label">ZENNIFY WORKSPACE</span>
              <span className="rule" />
            </div>
            <p className="restricted">
              Access is limited to <b>@zennify.com</b> accounts.
            </p>
            </>
            )}
            {isLocal && !me && (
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
            SIGN-IN IS PERFORMED BY THE IDENTITY-AWARE PROXY BEFORE THE APPLICATION LOADS · THIS PANEL
            APPEARS ONLY WHEN THAT IDENTITY IS MISSING OR REFUSED
          </div>
        </div>
      </div>
    </div>
  );
}
