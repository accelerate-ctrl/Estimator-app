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
  // MY ESTIMATES IS ALWAYS YOURS — for an Administrator and for the workspace
  // owner too. There used to be an "All estimates" switch here for every
  // Administrator; everyone's estimates are now the workspace owner's to read,
  // in the Admin Console only (PLAN.md §28), and the API refuses scope=all.
  const [data] = useLoad<any>(() => api.get("/api/estimates"), [reloadKey]);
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
        MY ESTIMATES · SAVED UNDER {me.email.toUpperCase()}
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
      {all.length > 0 && (
        <div className="est-head" aria-hidden="true">
          <div className="grow">Estimate</div>
          <div className="stat cols">
            <span>Status</span><span className="r">Scope hours</span><span className="r">Weeks</span>
            <span className="r">Saved estimate</span><span>Contingency</span><span>State</span>
          </div>
          <div className="est-actions" />
        </div>
      )}
      <div className={expanded ? "est-list scrolling" : "est-list"} data-testid="est-list">
        {shown.map((e: any) => (
          <div key={e.estimate_id} className="est-row" data-testid={`estimate-${e.estimate_name}`}>
            <div className="grow">
              <div className="name">{e.estimate_name}</div>
              <div className="sub">
                {e.client_name || "No client"} · Revision {e.latest_revision_no} · {new Date(e.updated_at).toLocaleString()}
              </div>
            </div>
            {/* each estimate as it was saved (document 12 §9.4), in the columns of the heading above: revision,
                status, scope hours, weeks, the figure with contingency when it was saved ticked and without when
                it was not, the contingency state, and the estimate's state. A column with nothing to show holds a dash. */}
            <div className="stat cols">
              <span><Badge status={e.latest_revision_status} /></span>
              <span className={`r ${e.calculation_stale ? "warn" : ""}`} data-testid={`list-hours-${e.estimate_name}`}
                    title={e.calculation_stale ? "The lines changed since this was calculated" : undefined}>
                {e.scope_hours != null ? `${e.scope_hours} h` : "not calculated"}
                {e.calculation_stale && <small className="stale-note">lines changed</small>}
              </span>
              {e.total_weeks != null
                ? <span className="r" data-testid={`list-weeks-${e.estimate_name}`}>{e.total_weeks} {e.total_weeks === 1 ? "week" : "weeks"}</span>
                : <span className="r muted">–</span>}
              {e.price != null
                ? <span className="r price" data-testid={`list-price-${e.estimate_name}`}>
                    {Number(e.price).toLocaleString("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2 })}
                  </span>
                : <span className="r muted">–</span>}
              {e.price != null
                ? <span className="small muted" data-testid={`list-contingency-${e.estimate_name}`}>
                    contingency {e.include_contingency
                      ? `included · ${(Number(e.contingency_pct) * 100).toLocaleString("en-US", { maximumFractionDigits: 2 })} %`
                      : "not included"}
                  </span>
                : <span className="muted">–</span>}
              <span>
                {e.to_complete && (e.gates_failing ?? []).every((g: string) => g === "G5") ? (
                  <span className="okbadge chk" data-testid={`list-state-${e.estimate_name}`}
                        title="The scope is complete; the adjusting factors are chosen when the full estimate is calculated">Factors to choose</span>
                ) : e.to_complete ? (
                  <span className="okbadge fix" data-testid={`list-state-${e.estimate_name}`}
                        title={`No full estimate until the scope is complete (${(e.gates_failing ?? []).join(", ")})`}>Scope to complete</span>
                ) : e.adjusted ? (
                  <span className="okbadge chk" data-testid={`list-state-${e.estimate_name}`}>Staffing adjusted</span>
                ) : e.price != null ? (
                  <span className="okbadge ok" data-testid={`list-state-${e.estimate_name}`}>As the rules produced it</span>
                ) : null}
                {e.rules_outdated && (
                  <span className="badge stale" title="Calculated on rules or a rate card no longer in force; calculate again to update" data-testid={`list-rules-updated-${e.estimate_name}`}>rules updated</span>
                )}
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
        EVERY LINE CARRIES A FROZEN 13-FIELD SNAPSHOT AND ITS CAPABILITY AND OFFERING ATTRIBUTION · EVERY
        CALCULATION IS A FULL ESTIMATE ON THE PUBLISHED RULES AND RATE CARD · SAVED REVISIONS ARE NEVER EDITED
      </div>
    </div>
  );
}
