import { Link } from "react-router-dom";
import { api } from "../api";
import { ADMIN_AREAS, areasFor, type Me } from "../App";
import { useLoad } from "../components/common";

/** The admin layer's one entry point.
 *
 * Everything governed lives here and nowhere else: adding a Scope Item to the
 * shared library, the two mapping review queues, Data Quality, Reference
 * Synchronisation, Audit and Access administration. An account sees only the
 * areas its roles hold, and the areas it does not hold are named as such rather
 * than hidden without explanation — so a Steward can tell the difference between
 * "there is nothing here" and "this is not mine".
 */
export default function AdminHome({ me }: { me: Me }) {
  const mine = areasFor(me);
  const rest = ADMIN_AREAS.filter((a) => !mine.includes(a));
  // the review queue length, where the account may read it at all
  const [pending] = useLoad<any>(
    () => (mine.some((a) => a.to === "/admin/capability")
      ? api.get("/api/mapping/pending").catch(() => null)
      : Promise.resolve(null)),
    [me.user_id],
  );
  const queue = pending?.pending?.length ?? null;

  return (
    <div className="adminhome">
      <Link className="backlink" to="/" data-testid="admin-back">← My estimates</Link>
      <div className="eyebrow">ADMINISTRATION</div>
      <h1>Governed screens</h1>
      <p className="lede">
        The catalogue, the linkage between it and the Global Scope Item Master, and who may change either. Nothing
        here appears anywhere else in the application, and nothing here is open to an account without the role for
        it. Signed in as <b>{me.email}</b> holding{" "}
        <b>{me.roles.length ? me.roles.map((r) => r.replaceAll("_", " ").toLowerCase()).join(", ") : "no roles"}</b>.
      </p>

      {mine.length === 0 && (
        <div className="empty" data-testid="admin-nothing">
          Your account holds no governed role, so there is nothing to administer. An Administrator grants roles under
          Access administration.
        </div>
      )}

      <div className="admin-grid">
        {mine.map((a) => (
          <Link key={a.to} className="admin-card" to={a.to} data-testid={`admin-card-${a.to}`}>
            <div className="t">{a.label}</div>
            <div className="b">{a.blurb}</div>
            {a.to === "/admin/capability" && queue != null && (
              <div className="q">{queue} row{queue === 1 ? "" : "s"} awaiting a decision</div>
            )}
          </Link>
        ))}
      </div>

      {rest.length > 0 && (
        <>
          <div className="eyebrow quiet" style={{ marginTop: "1.6rem" }}>NOT OPEN TO YOUR ACCOUNT</div>
          <div className="admin-grid muted-grid">
            {rest.map((a) => (
              <div key={a.to} className="admin-card locked" data-testid={`admin-locked-${a.to}`}>
                <div className="t">{a.label}</div>
                <div className="b">
                  Needs {a.roles.map((r) => r.replaceAll("_", " ").toLowerCase()).join(" or ")}.
                </div>
              </div>
            ))}
          </div>
        </>
      )}

      <div className="foot">
        IDENTITY COMES FROM YOUR ZENNIFY GOOGLE ACCOUNT THROUGH THE IDENTITY-AWARE PROXY · THE APPLICATION HOLDS NO
        PASSWORDS · EVERY GOVERNED ACTION IS RECORDED AGAINST THE ACCOUNT THAT TOOK IT
      </div>
    </div>
  );
}
