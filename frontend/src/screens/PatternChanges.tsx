import { useState } from "react";
import { api } from "../api";
import { Breadcrumbs } from "../App";
import { Badge, ErrorNotice, Notice, TIER_LABELS, useLoad } from "../components/common";
import { Pager, paged } from "../components/Pager";

/** The pattern-change queue (TRD-INT-023).
 *
 * The nightly job watches the collective store and records when an item's
 * pattern moves: the master hours changed under estimates already built on them,
 * estimators are choosing a different tier, the typical quantity moved, an
 * override trend emerged, what an item is scoped alongside changed. It never
 * changes the GSIM — it queues the evidence here, and a person decides.
 *
 * Reviewing says "seen, and acted on if it needed it". Dismissing says "noise".
 * Either way the record and its evidence stay, so the next person can see what
 * was decided and why the item stopped appearing.
 */
const TYPE_LABEL: Record<string, string> = {
  GSIM_HOURS_CHANGED: "Master hours changed",
  GSIM_ITEM_ADDED: "Item added",
  GSIM_ITEM_RETIRED: "Item retired",
  TIER_SHIFT: "Complexity tier shifted",
  QUANTITY_SHIFT: "Typical quantity shifted",
  OVERRIDE_TREND: "Override trend",
  COOCCURRENCE_SHIFT: "Scoped-alongside shifted",
};

/** The job writes evidence as jsonb keyed by what it measured. Rendering it as
 * labelled figures rather than raw JSON is the difference between a queue a
 * steward uses and one they ignore. */
function Evidence({ evidence }: { evidence: Record<string, any> }) {
  const entries = Object.entries(evidence ?? {});
  if (!entries.length) return <span className="muted small">no figures — the record is the fact itself</span>;
  /* tier shares arrive as a bare triple in tier order; three unlabelled numbers
     are not evidence a steward can act on, so each is named */
  const show = (k: string, v: any) =>
    Array.isArray(v)
      ? k.startsWith("tier_shares") && v.length === 3
        ? v.map((x, i) => `${TIER_LABELS[i + 1]} ${x}`).join(" / ")
        : v.join(" / ")
      : String(v);
  return (
    <div className="evidence">
      {entries.map(([k, v]) => (
        <span key={k} className="fact">
          <i>{k.replaceAll("_", " ")}</i>
          <b>{show(k, v)}</b>
        </span>
      ))}
    </div>
  );
}

export default function PatternChanges() {
  const [status, setStatus] = useState<string>("OPEN");
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [data, , loadError] = useLoad<any>(
    () => api.get(`/api/pattern-changes?status=${status}`), [status, reloadKey],
  );

  const decide = async (id: number, decision: "REVIEWED" | "DISMISSED") => {
    setError(null);
    try {
      await api.post(`/api/pattern-changes/${id}/decision`, { decision });
      setNotice(decision === "REVIEWED"
        ? "Marked reviewed. The record and its evidence stay in the queue's history."
        : "Dismissed as noise. The job will not re-queue this item for the same evidence.");
      setReloadKey((k) => k + 1);
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div className="patterns">
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Pattern changes" }]} />
      <h1>Pattern changes</h1>
      <p className="lede">
        What the collective store has noticed about the library. The nightly job compares each Scope Item's recent
        use against its longer history and against the master, and queues what moved — with its evidence. It never
        changes the GSIM; that is a decision, and this is where it is made.
      </p>
      <ErrorNotice error={error ?? loadError} onDismiss={() => setError(null)} />
      <Notice text={notice} onDismiss={() => setNotice(null)} />

      <div className="segmented">
        {(["OPEN", "REVIEWED", "DISMISSED"] as const).map((s) => (
          <button key={s} className={status === s ? "active" : ""} onClick={() => { setStatus(s); setOffset(0); }}
                  data-testid={`pc-filter-${s}`}>
            {s === "OPEN" ? "Open" : s === "REVIEWED" ? "Reviewed" : "Dismissed"}
            {data && <span className="count"> {data[s.toLowerCase()]}</span>}
          </button>
        ))}
      </div>

      {data && data.changes.length === 0 && (
        <div className="empty" data-testid="pattern-empty">
          {status === "OPEN"
            ? "Nothing queued. The job runs nightly against the collective store; an empty queue means no item's pattern moved enough to be worth your time."
            : `Nothing ${status.toLowerCase()} yet.`}
        </div>
      )}

      <Pager total={data?.changes.length ?? 0} offset={offset} onOffset={setOffset} noun="changes" testid="pager-patterns" />
      <div className="pc-list">
        {paged((data?.changes ?? []) as any[], offset).map((c: any) => (
          <div className="card pc" key={c.change_id} data-testid={`pattern-change-${c.change_id}`}>
            <div className="pc-head">
              <span className="type">{TYPE_LABEL[c.change_type] ?? c.change_type}</span>
              <Badge status={c.status} />
              <span className="spacer" />
              <span className="when">{new Date(c.detected_at).toLocaleString()}</span>
            </div>
            <div className="pc-item">
              {c.si_id
                ? <><span className="siid">{c.si_id}</span> <b>{c.template_name}</b>
                    <div className="muted small">
                      {c.platform_name} / {c.group_name}
                      {c.level_2_hours != null && <> · master hours Low {c.level_1_hours} / Med {c.level_2_hours} / High {c.level_3_hours}</>}
                      {c.lifecycle_status && c.lifecycle_status !== "PUBLISHED" && <> · {c.lifecycle_status}</>}
                    </div></>
                : <span className="muted">no single item — this is about the library as a whole</span>}
            </div>
            <p className="meaning">{c.meaning}</p>
            <Evidence evidence={c.evidence} />
            {c.status === "OPEN" ? (
              <div className="pc-foot">
                <button className="primary" data-testid={`pattern-review-${c.change_id}`}
                        onClick={() => decide(c.change_id, "REVIEWED")}>
                  Mark reviewed
                </button>
                <button className="secondary" data-testid={`pattern-dismiss-${c.change_id}`}
                        onClick={() => decide(c.change_id, "DISMISSED")}>
                  Dismiss as noise
                </button>
              </div>
            ) : (
              <p className="small muted">
                {c.status === "REVIEWED" ? "Reviewed" : "Dismissed"} by {c.reviewed_by} ·{" "}
                {c.reviewed_at && new Date(c.reviewed_at).toLocaleString()}
              </p>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
