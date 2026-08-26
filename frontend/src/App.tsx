import { useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { ApiError, api, devUser, setDevUser } from "./api";
import Audit from "./screens/Audit";
import CapabilityReview from "./screens/CapabilityReview";
import DataQuality from "./screens/DataQuality";
import GsimAdmin from "./screens/GsimAdmin";
import MyEstimates from "./screens/MyEstimates";
import OfferingReview from "./screens/OfferingReview";
import Results from "./screens/Results";
import ScopeCatalogue from "./screens/ScopeCatalogue";
import Settings from "./screens/Settings";
import Sync from "./screens/Sync";
import Workspace from "./screens/Workspace";

export type Me = { user_id: string; email: string; display_name: string | null; roles: string[] };

const NAV: Array<{ to: string; label: string; roles?: string[] }> = [
  { to: "/", label: "My Estimates" },
  { to: "/catalogue", label: "Scope Catalogue" },
  { to: "/admin/gsim", label: "GSIM Administration", roles: ["GSIM_STEWARD", "ADMIN"] },
  { to: "/admin/capability", label: "Capability Mapping Review", roles: ["CAPABILITY_MAPPING_REVIEWER", "GSIM_STEWARD", "ADMIN"] },
  { to: "/admin/offering", label: "Offering Mapping Review", roles: ["OFFERING_MAPPING_REVIEWER", "ADMIN"] },
  { to: "/data-quality", label: "Data Quality", roles: ["GSIM_STEWARD", "ADMIN"] },
  { to: "/sync", label: "Reference Synchronisation", roles: ["ADMIN"] },
  { to: "/audit", label: "Audit", roles: ["AUDITOR", "ADMIN"] },
  { to: "/settings", label: "Settings" },
];

export default function App() {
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

  if (loading) return <div className="signin">Loading…</div>;
  if (authError || !me) return <SignIn error={authError} onRetry={load} />;

  const visible = NAV.filter((n) => !n.roles || n.roles.some((r) => me.roles.includes(r)));
  return (
    <div className="shell">
      <nav className="nav">
        <div className="brand">Zennify Estimator</div>
        {visible.map((n) => (
          <NavLink key={n.to} to={n.to} end={n.to === "/"} className={({ isActive }) => (isActive ? "active" : "")}>
            <span className="label">{n.label}</span>
          </NavLink>
        ))}
      </nav>
      <div className="main">
        <div className="header">
          <span className="muted">{me.email}</span>
          <span className="release" data-testid="release-badge">
            Catalogue {release?.release_label ?? "…"}
          </span>
        </div>
        <div className="content">
          <Routes>
            <Route path="/" element={<MyEstimates me={me} />} />
            <Route path="/catalogue" element={<ScopeCatalogue />} />
            <Route path="/estimates/:estimateId" element={<Workspace me={me} />} />
            <Route path="/estimates/:estimateId/results/:revisionId" element={<Results />} />
            <Route path="/admin/gsim" element={<GsimAdmin />} />
            <Route path="/admin/capability" element={<CapabilityReview />} />
            <Route path="/admin/offering" element={<OfferingReview />} />
            <Route path="/data-quality" element={<DataQuality />} />
            <Route path="/sync" element={<Sync />} />
            <Route path="/audit" element={<Audit />} />
            <Route path="/settings" element={<Settings me={me} />} />
            <Route path="*" element={<Navigate to="/" />} />
          </Routes>
        </div>
      </div>
    </div>
  );
}

function SignIn({ error, onRetry }: { error: ApiError | null; onRetry: () => void }) {
  const denied = error && error.status === 403;
  const isLocal = ["localhost", "127.0.0.1"].includes(window.location.hostname);
  const [stub, setStub] = useState(devUser() ?? "");
  return (
    <div className="signin">
      <div className="panel">
        <h1>Zennify Estimator</h1>
        {denied ? (
          <div data-testid="access-denied">
            <p className="error-notice">{error!.message}</p>
            <p className="muted small">
              Access is restricted to the Estimator Workspace group. Contact your administrator for access.
            </p>
          </div>
        ) : error ? (
          // any other failure: name it, or signing in again just loops back here
          <div data-testid="signin-error">
            <p className="error-notice">{error.message}</p>
            <p className="muted small">
              {error.code ? `${error.code} — s` : "S"}igning in again will not clear this; it needs an
              administrator.
            </p>
          </div>
        ) : (
          <p className="muted">Sign in with your Zennify Google Workspace account.</p>
        )}
        <p>
          <button className="primary" onClick={onRetry}>
            Sign in with Google Workspace
          </button>
        </p>
        {isLocal && (
          <div className="small muted" style={{ borderTop: "1px solid var(--line)", paddingTop: "0.8rem" }}>
            <p>Local development identity stub (same header contract as the proxy):</p>
            <input
              placeholder="you@zennify.com"
              value={stub}
              onChange={(e) => setStub(e.target.value)}
              data-testid="dev-stub-email"
            />{" "}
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
    </div>
  );
}
