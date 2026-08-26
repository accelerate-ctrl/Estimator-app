import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import type { Me } from "../App";
import { Badge, ErrorNotice, useLoad } from "../components/common";

/** Home, in the prototype's shape: the hero greeting, the library line with
 * the live item count, the primary actions, then MY ESTIMATES as cards. The
 * data behind every element is the database - the count comes from the
 * platform rail, the cards from /api/estimates. */
export default function Home({ me }: { me: Me }) {
  const nav = useNavigate();
  const canWrite = ["ESTIMATOR", "GSIM_STEWARD", "ADMIN"].some((r) => me.roles.includes(r));
  const [data] = useLoad<any>(() => api.get("/api/estimates"), []);
  const [platforms] = useLoad<any>(() => api.get("/api/scope-items/platforms"), []);
  const [name, setName] = useState("");
  const [client, setClient] = useState("");
  const [error, setError] = useState<any>(null);

  const itemCount = useMemo(
    () => platforms?.platforms?.reduce((s: number, p: any) => s + (p.item_count ?? 0), 0) ?? null,
    [platforms],
  );

  const create = async () => {
    try {
      const created = await api.post("/api/estimates", {
        estimate_name: name || "Untitled estimate",
        client_name: client || null,
      });
      nav(`/estimates/${created.estimate_id}`);
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div className="home">
      <div className="hero">Your estimates, built from scope Zennify already knows how to deliver.</div>
      <p className="library-line">
        {itemCount != null ? `${itemCount} scope items in the shared library. ` : ""}
        Build a new estimate, import a Scope Definition Worksheet inside the workspace, or reopen one of yours.
      </p>
      <ErrorNotice error={error} onDismiss={() => setError(null)} />
      {canWrite && (
        <div className="actions">
          <input
            placeholder="Estimate name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            data-testid="new-estimate-name"
          />
          <input
            placeholder="Client"
            value={client}
            onChange={(e) => setClient(e.target.value)}
            data-testid="new-estimate-client"
          />
          <button className="primary" onClick={create} data-testid="new-estimate">
            Build a new estimate
          </button>
        </div>
      )}
      <div className="saved-under">MY ESTIMATES · SAVED UNDER {me.email.toUpperCase()}</div>
      {data && data.estimates.length === 0 && (
        <p className="muted">No estimates yet — name one above to open the workspace.</p>
      )}
      <div className="est-grid">
        {data?.estimates.map((e: any) => (
          <div
            key={e.estimate_id}
            className="est-card"
            data-testid={`estimate-${e.estimate_name}`}
            onClick={() => nav(`/estimates/${e.estimate_id}`)}
          >
            <div className="name">{e.estimate_name}</div>
            <div className="sub">
              {e.client_name || "No client"} · {new Date(e.updated_at).toLocaleString()}
            </div>
            <div className="stat">
              <span>Revision {e.latest_revision_no}</span>
              <Badge status={e.latest_revision_status} />
              <span>{e.scope_hours != null ? `${e.scope_hours} h` : "not calculated"}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
