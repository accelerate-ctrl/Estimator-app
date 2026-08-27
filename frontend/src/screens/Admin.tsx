import { useState } from "react";
import { api } from "../api";
import { Breadcrumbs, type Me } from "../App";
import { ErrorNotice, Notice, useLoad } from "../components/common";

/** Access administration (PRD-NFR-003, TRD-SEC-002): the Administrator's own
 * screen. Identity is the Identity-Aware Proxy's; this decides what a
 * signed-in Zennify account may do — including who belongs to the group that
 * may add a Scope Item to the library. Every change is audited. */
export default function Admin({ me }: { me: Me }) {
  const [users, reloadUsers] = useLoad<any>(() => api.get("/api/admin/users"), []);
  const [roles] = useLoad<any>(() => api.get("/api/admin/roles"), []);
  const [email, setEmail] = useState("");
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const act = async (fn: () => Promise<any>, message: string) => {
    setError(null);
    try {
      await fn();
      setNotice(message);
      reloadUsers();
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Access administration" }]} />
      <h1>Access administration</h1>
      <p className="small muted">
        Sign-in is Google Workspace through the Identity-Aware Proxy; roles decide what an account may do here.
        <b> GSIM Steward</b> is the group that may publish a Scope Item into the library;
        <b> Estimator</b> may propose one.
      </p>
      <ErrorNotice error={error} onDismiss={() => setError(null)} />
      <Notice text={notice} onDismiss={() => setNotice(null)} />

      <div className="card">
        <div className="eyebrow quiet">REGISTER AN ACCOUNT</div>
        <div className="inline-fields">
          <input
            placeholder="name@zennify.com"
            value={email}
            data-testid="admin-new-user"
            onChange={(e) => setEmail(e.target.value)}
            style={{ minWidth: "260px" }}
          />
          <button
            className="primary compact"
            data-testid="admin-add-user"
            onClick={() => act(() => api.post("/api/admin/users", { email }), `${email} registered.`).then(() => setEmail(""))}
          >
            Register
          </button>
          <span className="small muted">
            Registering in advance is optional — signing in registers the account. Roles can be set either way.
          </span>
        </div>
      </div>

      <div className="tablewrap">
        <table className="grid">
          <thead>
            <tr><th>Account</th><th>Status</th><th>Roles</th><th>Grant</th></tr>
          </thead>
          <tbody>
            {users?.users.map((u: any) => (
              <tr key={u.user_id} data-testid={`user-${u.email}`}>
                <td>
                  <b>{u.email}</b>
                  {u.email === me.email && <span className="pill quiet" style={{ marginLeft: 6 }}>YOU</span>}
                </td>
                <td>
                  <button
                    className="linklike"
                    onClick={() => act(
                      () => api.post(`/api/admin/users/${u.user_id}/active`, { is_active: !u.is_active }),
                      `${u.email} ${u.is_active ? "deactivated" : "reactivated"}.`,
                    )}
                  >
                    {u.is_active ? "active" : "deactivated"}
                  </button>
                </td>
                <td>
                  <div className="rolechips">
                    {u.roles.length === 0 &&
                      <span className="muted small">none — builds estimates, no Admin Console</span>}
                    {u.roles.map((r: string) => (
                      <button
                        key={r}
                        className="pill role"
                        title="Revoke this role"
                        data-testid={`revoke-${u.email}-${r}`}
                        onClick={() => act(
                          () => api.del(`/api/admin/users/${u.user_id}/roles/${r}`),
                          `${r} revoked from ${u.email}.`,
                        )}
                      >
                        {r.replaceAll("_", " ")} ×
                      </button>
                    ))}
                  </div>
                </td>
                <td>
                  <select
                    value=""
                    data-testid={`grant-${u.email}`}
                    onChange={(e) =>
                      e.target.value &&
                      act(
                        () => api.post(`/api/admin/users/${u.user_id}/roles`, { role_code: e.target.value }),
                        `${e.target.value} granted to ${u.email}.`,
                      )
                    }
                  >
                    <option value="">add a role…</option>
                    {roles?.roles
                      .filter((r: any) => !u.roles.includes(r.role_code))
                      .map((r: any) => (
                        <option key={r.role_code} value={r.role_code}>
                          {r.role_code.replaceAll("_", " ")}
                        </option>
                      ))}
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="eyebrow quiet section">WHAT EACH ROLE MAY DO</div>
      <div className="tablewrap">
        <table className="grid">
          <thead><tr><th>Role</th><th>Permits</th></tr></thead>
          <tbody>
            {roles?.roles.map((r: any) => (
              <tr key={r.role_code}>
                <td><b>{r.role_code.replaceAll("_", " ")}</b></td>
                <td>{r.description}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small muted">
        The last active Administrator cannot be removed or deactivated — the workspace would lose control of its own
        access.
      </p>
    </div>
  );
}
