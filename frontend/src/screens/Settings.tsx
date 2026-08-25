import type { Me } from "../App";

export default function Settings({ me }: { me: Me }) {
  return (
    <div>
      <h1>Settings</h1>
      <div className="card">
        <p><b>Signed in as</b> {me.email}</p>
        <p>
          <b>Roles (read-only)</b>:{" "}
          {me.roles.length ? me.roles.join(", ") : "none assigned — an Administrator assigns roles"}
        </p>
        <p className="muted small">
          Identity comes from your Zennify Google Workspace account through the Identity-Aware Proxy; the application
          holds no passwords.
        </p>
      </div>
    </div>
  );
}
