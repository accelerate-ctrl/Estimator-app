import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import type { Me } from "../App";
import { Badge, ErrorNotice, useLoad } from "../components/common";

/** Home, in the prototype's shape: the eyebrow, the greeting, the library line
 * with the live item count, the primary actions, then MY ESTIMATES. Every
 * element is database-driven — the count comes from the platform rail, the
 * rows from /api/estimates. */
export default function Home({ me }: { me: Me }) {
  const nav = useNavigate();
  const canWrite = ["ESTIMATOR", "GSIM_STEWARD", "ADMIN"].some((r) => me.roles.includes(r));
  // an approver may list every estimate, which is how a submitted one reaches
  // them; the list they open on is still their own
  const canApprove = ["ESTIMATE_APPROVER", "ADMIN"].some((r) => me.roles.includes(r));
  const [scope, setScope] = useState<"mine" | "all">("mine");
  const [data] = useLoad<any>(() => api.get(`/api/estimates${scope === "all" ? "?scope=all" : ""}`), [scope]);
  const [platforms] = useLoad<any>(() => api.get("/api/scope-items/platforms"), []);
  const [name, setName] = useState("");
  const [client, setClient] = useState("");
  const [error, setError] = useState<any>(null);

  const itemCount = useMemo(
    () => platforms?.platforms?.reduce((s: number, p: any) => s + (p.item_count ?? 0), 0) ?? null,
    [platforms],
  );

  const create = async (importing = false) => {
    try {
      const created = await api.post("/api/estimates", {
        estimate_name: name || (importing ? "Imported estimate" : "Untitled estimate"),
        client_name: client || null,
      });
      nav(`/estimates/${created.estimate_id}${importing ? "?import=1" : ""}`);
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div className="home">
      <div className="eyebrow">SCOPE &amp; ESTIMATION</div>
      <div className="hero">Your estimates, built from scope Zennify already knows how to deliver.</div>
      <p className="library-line">
        {itemCount != null ? `${itemCount} Scope Items in the shared library. ` : ""}
        Build a new estimate, import a Scope Definition Worksheet, or reopen one of yours.
      </p>
      <ErrorNotice error={error} onDismiss={() => setError(null)} />
      {canWrite ? (
        <div className="actions">
          <input
            placeholder="Estimate name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            data-testid="new-estimate-name"
          />
          <input
            className="client"
            placeholder="Client"
            value={client}
            onChange={(e) => setClient(e.target.value)}
            data-testid="new-estimate-client"
          />
          <button className="primary" onClick={() => create()} data-testid="new-estimate">
            New estimate
          </button>
          <button className="secondary" onClick={() => create(true)} data-testid="import-sdw">
            Import SDW…
          </button>
        </div>
      ) : (
        <div className="actions">
          <span className="muted small">
            Your account holds no Estimator role yet, so estimates are read-only. An Administrator grants roles.
          </span>
        </div>
      )}

      <div className="saved-under">
        {scope === "mine" ? <>MY ESTIMATES · SAVED UNDER {me.email.toUpperCase()}</> : <>ALL ESTIMATES · FOR APPROVAL</>}
        {canApprove && (
          <span className="segmented" style={{ marginLeft: "12px" }}>
            <button className={scope === "mine" ? "active" : ""} data-testid="scope-mine" onClick={() => setScope("mine")}>Mine</button>
            <button className={scope === "all" ? "active" : ""} data-testid="scope-all" onClick={() => setScope("all")}>All estimates</button>
          </span>
        )}
      </div>
      {data && data.estimates.length === 0 && (
        <div className="empty">Nothing saved yet. Estimates you save appear here and stay under your name.</div>
      )}
      <div className="est-list">
        {data?.estimates.map((e: any) => (
          <div key={e.estimate_id} className="est-row" data-testid={`estimate-${e.estimate_name}`}>
            <div className="grow">
              <div className="name">{e.estimate_name}</div>
              <div className="sub">
                {e.client_name || "No client"} · {new Date(e.updated_at).toLocaleString()}
                {scope === "all" && <> · {e.owner_user_id}</>}
              </div>
            </div>
            <div className="stat">
              <span>Revision {e.latest_revision_no}</span>
              <Badge status={e.latest_revision_status} />
              <span className={e.calculation_stale ? "warn" : ""} data-testid={`list-hours-${e.estimate_name}`}>
                {e.scope_hours != null
                  ? `${e.scope_hours} h${e.calculation_stale ? " · lines changed since" : ""}`
                  : "not calculated"}
              </span>
            </div>
            <button className="secondary" onClick={() => nav(`/estimates/${e.estimate_id}`)}>
              Open
            </button>
          </div>
        ))}
      </div>

      <div className="foot">
        HOURS ONLY IN VERSION 1 · EVERY LINE CARRIES A FROZEN 13-FIELD SNAPSHOT AND ITS CAPABILITY AND
        OFFERING ATTRIBUTION · SAVED REVISIONS ARE NEVER EDITED
      </div>
    </div>
  );
}
