import { useEffect, useState } from "react";
import { Link, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { ApiError, api, devUser, setDevUser } from "./api";
import Audit from "./screens/Audit";
import CapabilityReview from "./screens/CapabilityReview";
import DataQuality from "./screens/DataQuality";
import GsimAdmin from "./screens/GsimAdmin";
import Home from "./screens/MyEstimates";
import OfferingReview from "./screens/OfferingReview";
import Results from "./screens/Results";
import ScopeCatalogue from "./screens/ScopeCatalogue";
import Settings from "./screens/Settings";
import Sync from "./screens/Sync";
import Workspace from "./screens/Workspace";

export type Me = { user_id: string; email: string; display_name: string | null; roles: string[] };

/* Governance screens live behind a menu rather than a permanent rail: the
 * prototype's day-to-day surface is home -> build -> results, and the
 * governed screens are reviewer/steward territory. */
const GOVERNANCE: Array<{ to: string; label: string; roles?: string[] }> = [
  { to: "/catalogue", label: "Scope Catalogue (read-only)" },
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

  if (loading) return <div className="landing">Loading…</div>;
  // Identity-Aware Proxy authenticates before any request reaches the app, so
  // an authenticated user never sees this: the landing appears only when the
  // proxy identity is missing or refused.
  if (authError || !me) return <Landing error={authError} onRetry={load} />;

  return (
    <div>
      <Topbar me={me} release={release} />
      <div className="content">
        <Routes>
          <Route path="/" element={<Home me={me} />} />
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
  );
}

function Topbar({ me, release }: { me: Me; release: any }) {
  const nav = useNavigate();
  const visible = GOVERNANCE.filter((n) => !n.roles || n.roles.some((r) => me.roles.includes(r)));
  return (
    <div className="topbar">
      <span className="brand" onClick={() => nav("/")}>Zennify Estimator</span>
      <span className="release" data-testid="release-badge">Catalogue {release?.release_label ?? "…"}</span>
      <span className="spacer" />
      <span className="who">{me.email}</span>
      <details className="gov">
        <summary>Governance ▾</summary>
        <div className="menu">
          {visible.map((n) => (
            <Link key={n.to} to={n.to}>{n.label}</Link>
          ))}
        </div>
      </details>
    </div>
  );
}

function Landing({ error, onRetry }: { error: ApiError | null; onRetry: () => void }) {
  const denied = error && error.status === 403;
  const isLocal = ["localhost", "127.0.0.1"].includes(window.location.hostname);
  const [stub, setStub] = useState(devUser() ?? "");
  return (
    <div className="landing">
      <div className="card-l">
        <div className="wordmark">Zennify Estimator</div>
        <p className="tagline">Your estimates, built from scope Zennify already knows how to deliver.</p>
        {denied ? (
          <div data-testid="access-denied">
            <p className="error-notice">{error!.message}</p>
            <p className="muted small">
              Access is restricted to the Estimator Workspace group. Contact your administrator for access.
            </p>
          </div>
        ) : error ? (
          <div data-testid="signin-error">
            <p className="error-notice">{error.message}</p>
            <p className="muted small">
              {error.code ? `${error.code} — s` : "S"}igning in again will not clear this; it needs an
              administrator.
            </p>
          </div>
        ) : null}
        <p>
          <button className="google-btn" onClick={onRetry}>
            Continue with Google Workspace
          </button>
        </p>
        <p className="restricted">This workspace is restricted to @zennify.com accounts.</p>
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
