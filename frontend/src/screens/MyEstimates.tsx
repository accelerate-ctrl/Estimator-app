import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import type { Me } from "../App";
import { Badge, ErrorNotice, useLoad } from "../components/common";

export default function MyEstimates({ me }: { me: Me }) {
  const nav = useNavigate();
  const canWrite = ["ESTIMATOR", "GSIM_STEWARD", "ADMIN"].some((r) => me.roles.includes(r));
  const [data, reload] = useLoad<any>(() => api.get("/api/estimates"), []);
  const [name, setName] = useState("");
  const [client, setClient] = useState("");
  const [error, setError] = useState<any>(null);

  const create = async () => {
    try {
      const created = await api.post("/api/estimates", { estimate_name: name || "Untitled estimate", client_name: client || null });
      nav(`/estimates/${created.estimate_id}`);
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div>
      <h1>My Estimates</h1>
      <ErrorNotice error={error} onDismiss={() => setError(null)} />
      {canWrite && (
        <div className="card" style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
          <input placeholder="Estimate name" value={name} onChange={(e) => setName(e.target.value)} data-testid="new-estimate-name" />
          <input placeholder="Client" value={client} onChange={(e) => setClient(e.target.value)} data-testid="new-estimate-client" />
          <button className="primary" onClick={create} data-testid="new-estimate">
            New Estimate
          </button>
        </div>
      )}
      <table className="grid">
        <thead>
          <tr>
            <th>Name</th><th>Client</th><th>Latest revision</th><th>Status</th><th>Scope hours</th><th>Updated</th><th></th>
          </tr>
        </thead>
        <tbody>
          {data?.estimates.map((e: any) => (
            <tr key={e.estimate_id} data-testid={`estimate-${e.estimate_name}`}>
              <td>{e.estimate_name}</td>
              <td>{e.client_name}</td>
              <td>{e.latest_revision_no}</td>
              <td><Badge status={e.latest_revision_status} /></td>
              <td>{e.scope_hours ?? "—"}</td>
              <td className="small muted">{new Date(e.updated_at).toLocaleString()}</td>
              <td>
                <button className="secondary" onClick={() => nav(`/estimates/${e.estimate_id}`)}>Open</button>
              </td>
            </tr>
          ))}
          {data && data.estimates.length === 0 && (
            <tr><td colSpan={7} className="muted">No estimates yet — create one to open the workspace.</td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
