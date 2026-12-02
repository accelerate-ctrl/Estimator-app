import { useState } from "react";
import { api } from "../api";
import { Breadcrumbs, type Me } from "../App";
import { ErrorNotice, Notice, useLoad, dialogs } from "../components/common";

/** Access administration (PRD-NFR-003, TRD-SEC-002): the Administrator's own
 * screen. Identity is the session this application signed at Google sign-in;
 * this decides what a signed-in Zennify account may do — today, whether it is
 * an Administrator. Every change is audited. */
export default function Admin({ me }: { me: Me }) {
  const [users, reloadUsers] = useLoad<any>(() => api.get("/api/admin/users"), []);
  const [roles] = useLoad<any>(() => api.get("/api/admin/roles"), []);
  const [email, setEmail] = useState("");
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);

  /** Run a write, show its outcome, and SAY WHETHER IT WORKED.
   *
   * It used to return void, which read as success to every caller: the Register
   * button did `act(...).then(() => setEmail(""))` and so cleared the address on
   * a refusal too, leaving the Administrator to retype it beside an error saying
   * it had failed. */
  const act = async (fn: () => Promise<any>, message: string): Promise<boolean> => {
    setError(null);
    try {
      await fn();
      setNotice(message);
      reloadUsers();
      return true;
    } catch (e) {
      setError(e);
      return false;
    }
  };

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Access administration" }]} />
      <h1>Access administration</h1>
      <p className="small muted">
        Sign-in is your Zennify Google account; this application signs you in and holds no passwords.
        Every signed-in account builds its own estimates. <b>Administrator</b> is the one role that adds
        anything — the Admin Console, the shared library and every review — and it never reaches into
        another person's estimate. The other role codes are recorded for a later version and open nothing today.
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
            // Cleared only on success. `act` swallows the error and resolves
            // either way, so `.then(() => setEmail(""))` wiped the address on a
            // refusal too — the Administrator had to retype it next to an error
            // telling them it had failed.
            onClick={async () => {
              if (await act(() => api.post("/api/admin/users", { email }), `${email} registered.`)) setEmail("");
            }}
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
            <tr>
              <th>Account</th><th>Status</th><th>Roles</th><th>Grant</th>
              {me.is_owner && <th>Remove</th>}
            </tr>
          </thead>
          <tbody>
            {users?.users.map((u: any) => (
              <tr key={u.user_id} data-testid={`user-${u.email}`}>
                <td>
                  <b>{u.email}</b>
                  {u.email === me.email && <span className="pill quiet" style={{ marginLeft: 6 }}>YOU</span>}
                  {u.is_owner && (
                    <span className="pill owner" style={{ marginLeft: 6 }} data-testid={`owner-${u.email}`}>
                      WORKSPACE OWNER
                    </span>
                  )}
                </td>
                <td>
                  <button
                    className="linklike"
                    // the owner cannot be deactivated, here or at the API; the
                    // control says so rather than offering an act that is refused
                    disabled={u.is_owner}
                    title={u.is_owner ? "The workspace owner's account cannot be deactivated." : undefined}
                    data-testid={`active-${u.email}`}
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
                    {u.roles.map((r: string) => {
                      // the owner's ADMIN is theirs by configuration: it is
                      // restored on their next request even if it were removed
                      const fixed = u.is_owner && r === "ADMIN";
                      return (
                        <button
                          key={r}
                          className={fixed ? "pill role fixed" : "pill role"}
                          disabled={fixed}
                          title={fixed
                            ? "The workspace owner's Administrator role is set in the deployment and cannot be revoked here."
                            : "Revoke this role"}
                          data-testid={`revoke-${u.email}-${r}`}
                          onClick={() => act(
                            () => api.del(`/api/admin/users/${u.user_id}/roles/${r}`),
                            `${r} revoked from ${u.email}.`,
                          )}
                        >
                          {r.replaceAll("_", " ")}{fixed ? "" : " ×"}
                        </button>
                      );
                    })}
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
                {me.is_owner && (
                  <td>
                    {/* Deleting an account is the owner's alone and only for one
                        that owns nothing — an address registered by mistake. The
                        API refuses the rest; this asks first because it cannot
                        be undone. */}
                    {u.is_owner || u.email === me.email ? (
                      <span className="muted small">—</span>
                    ) : (
                      <button
                        className="linklike danger"
                        data-testid={`delete-${u.email}`}
                        onClick={async () => {
                          if (!await dialogs.confirm(
                            `Delete ${u.email}? This removes the account and its roles. ` +
                            "It is refused if the account holds estimates or library proposals — " +
                            "deactivate those instead.")) return;
                          act(() => api.del(`/api/admin/users/${u.user_id}`), `${u.email} deleted.`);
                        }}
                      >
                        delete
                      </button>
                    )}
                  </td>
                )}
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
        access. The workspace owner is named in the deployment, not here: their Administrator role cannot be revoked
        and their account cannot be deactivated, and their standing is restored on their next request whatever else
        happens. Deleting an account outright is the owner's alone, and only for an account that holds no estimates
        and no library proposals; anything else is deactivated, so the work it left behind still names someone.
      </p>
    </div>
  );
}
