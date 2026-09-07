import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import type { Me } from "../App";
import { Badge, ErrorNotice, useLoad } from "../components/common";

/** How many estimates the home screen shows before it offers the rest. The list
 * is what you came back for, not what you have to scroll past to reach anything
 * else — five is enough to recognise the one you want. */
const VISIBLE = 5;

/** Home, in the prototype's shape: the eyebrow, the greeting, the library line
 * with the live item count, the primary actions, then MY ESTIMATES. Every
 * element is database-driven — the count comes from the platform rail, the
 * rows from /api/estimates. */
export default function Home({ me }: { me: Me }) {
  const nav = useNavigate();
  const [reloadKey, setReloadKey] = useState(0);
  // an Administrator may list everyone's estimates — the API has allowed it
  // since Phase 2 and nothing offered it; the list they open on is still their own
  const isAdmin = me.roles.includes("ADMIN");
  const [scope, setScope] = useState<"mine" | "all">("mine");
  const [data] = useLoad<any>(
    () => api.get(`/api/estimates${scope === "all" ? "?scope=all" : ""}`), [scope, reloadKey],
  );
  const [platforms] = useLoad<any>(() => api.get("/api/scope-items/platforms"), []);
  const [name, setName] = useState("");
  const [client, setClient] = useState("");
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [confirming, setConfirming] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);

  const itemCount = useMemo(
    () => platforms?.platforms?.reduce((s: number, p: any) => s + (p.item_count ?? 0), 0) ?? null,
    [platforms],
  );

  /** NOTHING IS WRITTEN HERE. THE BUTTON OPENS A WORKSPACE, NOT A ROW.
   *
   * Two wrong versions preceded this one. The first wrote the estimate the
   * moment the button was pressed, so the list filled with estimates nobody had
   * built. The second tried to stop that by refusing to open the workspace until
   * a name had been typed — which fixed the symptom by taking away the button,
   * and was never what was asked for.
   *
   * The rule is the one the workspace has always applied to its own contents:
   * you build, you press Save, and that is when it is stored. So this navigates
   * to an unsaved workspace and writes nothing at all. Whatever was typed here
   * travels with it and lands in the name and client fields, ready to be changed.
   *
   * Import is the one path that does commit on arrival, and deliberately:
   * choosing a worksheet to import is not browsing, and the file has to be
   * uploaded into a revision that exists. Walking out of it without importing
   * takes the estimate back (Workspace.leave). */
  const open = (importing = false) => {
    const q = new URLSearchParams();
    if (name.trim()) q.set("name", name.trim());
    if (client.trim()) q.set("client", client.trim());
    if (importing) q.set("import", "1");
    nav(`/estimates/new?${q.toString()}`);
  };

  const remove = async (est: any) => {
    setError(null);
    setDeleting(est.estimate_id);
    try {
      await api.del(`/api/estimates/${est.estimate_id}`);
      setNotice(`“${est.estimate_name}” deleted.`);
      setConfirming(null);
      setReloadKey((k) => k + 1);
    } catch (e) {
      setError(e);
    } finally {
      setDeleting(null);
    }
  };

  const all: any[] = data?.estimates ?? [];
  const shown = expanded ? all : all.slice(0, VISIBLE);

  return (
    <div className="home">
      <div className="eyebrow">SCOPE &amp; ESTIMATION</div>
      <div className="hero">Your estimates, built from scope Zennify already knows how to deliver.</div>
      <p className="library-line">
        {itemCount != null ? `${itemCount} Scope Items in the shared library. ` : ""}
        Build a new estimate, import a Scope Definition Worksheet, or reopen one of yours.
      </p>
      <ErrorNotice error={error} onDismiss={() => setError(null)} />
      {notice && (
        <div className="notice" data-testid="notice" onClick={() => setNotice(null)}>{notice}</div>
      )}
      {/* Building estimates is what signing in buys: no role is asked for here.
          ADMIN is the one role that adds anything, and it adds the console. */}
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
        <button className="primary" onClick={() => open()} data-testid="new-estimate">
          New estimate
        </button>
        <button className="secondary" onClick={() => open(true)} data-testid="import-sdw">
          Import SDW…
        </button>
      </div>

      <div className="saved-under">
        {scope === "mine" ? <>MY ESTIMATES · SAVED UNDER {me.email.toUpperCase()}</> : <>ALL ESTIMATES · EVERY OWNER</>}
        {isAdmin && (
          <span className="segmented" style={{ marginLeft: "12px" }}>
            <button className={scope === "mine" ? "active" : ""} data-testid="scope-mine" onClick={() => setScope("mine")}>Mine</button>
            <button className={scope === "all" ? "active" : ""} data-testid="scope-all" onClick={() => setScope("all")}>All estimates</button>
          </span>
        )}
        {all.length > VISIBLE && (
          <span className="count" data-testid="estimate-count">
            {expanded ? `all ${all.length}` : `${VISIBLE} most recent of ${all.length}`}
          </span>
        )}
      </div>
      {data && all.length === 0 && (
        <div className="empty">
          Nothing saved yet. An estimate appears here once it has scope on it and you have pressed
          Save — opening one and leaving it empty does not put it on this list.
        </div>
      )}
      <div className={expanded ? "est-list scrolling" : "est-list"} data-testid="est-list">
        {shown.map((e: any) => (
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
            {confirming === e.estimate_id ? (
              /* deleting is permanent, so it is asked once, in place, and names
                 what is going: the row you are looking at */
              <div className="confirm-inline">
                <span className="small">Delete permanently?</span>
                <button
                  className="danger-outline"
                  disabled={deleting === e.estimate_id}
                  data-testid={`confirm-delete-${e.estimate_name}`}
                  onClick={() => remove(e)}
                >
                  {deleting === e.estimate_id ? "Deleting…" : "Delete"}
                </button>
                <button className="linklike" onClick={() => setConfirming(null)}>Keep</button>
              </div>
            ) : (
              <>
                <button className="secondary" onClick={() => nav(`/estimates/${e.estimate_id}`)}
                        data-testid={`open-${e.estimate_name}`}>
                  Open
                </button>
                <button
                  className="linklike danger"
                  data-testid={`delete-${e.estimate_name}`}
                  onClick={() => setConfirming(e.estimate_id)}
                >
                  Delete
                </button>
              </>
            )}
          </div>
        ))}
      </div>
      {all.length > VISIBLE && (
        <button className="linklike more" data-testid="show-more-estimates" onClick={() => setExpanded(!expanded)}>
          {expanded ? "Show fewer" : `Show all ${all.length} estimates`}
        </button>
      )}

      <div className="foot">
        HOURS ONLY IN VERSION 1 · EVERY LINE CARRIES A FROZEN 13-FIELD SNAPSHOT AND ITS CAPABILITY AND
        OFFERING ATTRIBUTION · SAVED REVISIONS ARE NEVER EDITED
      </div>
    </div>
  );
}
