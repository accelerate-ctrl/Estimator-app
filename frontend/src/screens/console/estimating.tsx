import { useState } from "react";
import { api } from "../../api";
import { ConfirmDialog, DataTable, when } from "../../console/components";

/** What the three Estimating screens share (handoff_v2/docs/12 §6): the impact table a
 * publication shows before it runs, the publish box that insists on a change note and confirms
 * the count it recalculates, and the small formatters. The screens never compute a figure:
 * everything shown comes from the API's impact and history payloads. */

export const money = (v: any) =>
  v == null ? "—" : Number(v).toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
export const num = (v: any, dp = 0) => (v == null ? "—" : Number(v).toLocaleString("en-US", { maximumFractionDigits: dp }));
export const pct = (v: any) => (v == null ? "—" : `${(Number(v) * 100).toFixed(2)} %`);
export const signed = (v: any, fmt: (x: any) => string) => {
  if (v == null) return "—";
  const n = Number(v);
  return n === 0 ? "±0" : (n > 0 ? "+" : "−") + fmt(Math.abs(n));
};
/** a test id fragment from a role name: `Business Analyst Consultant` → `business-analyst-consultant` */
export const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

export function ImpactTable({ impact, testid }: { impact: any; testid?: string }) {
  if (!impact) return null;
  const rows: any[] = impact.revisions ?? [];
  const t = impact.totals ?? {};
  return (
    <div className="card" data-testid={testid ?? "est-impact-table"}>
      <div className="eyebrow quiet">
        IMPACT · {impact.open_revisions} OPEN {impact.open_revisions === 1 ? "ESTIMATE" : "ESTIMATES"} RECALCULATED ·{" "}
        {impact.skipped_frozen} FROZEN {impact.skipped_frozen === 1 ? "REVISION" : "REVISIONS"} UNTOUCHED
        {impact.skipped_empty ? ` · ${impact.skipped_empty} WITH NO LINES SKIPPED` : ""}
      </div>
      <DataTable
        dense rows={rows} rowKey={(r: any) => r.revision_id} empty="No open estimate has a calculation: nothing is recalculated."
        columns={[
          { key: "estimate", label: "Estimate", render: (r: any) => <><b>{r.estimate_name}</b><div className="small muted">{r.owner} · revision {r.revision_no}</div></> },
          { key: "hours", label: "Staffed hours", render: (r: any) => <span className="small">{num(r.before.staffed_hours, 2)} → <b>{num(r.after.staffed_hours, 2)}</b> <span className="muted">{signed(r.delta.staffed_hours, (x) => num(x, 2))}</span></span> },
          { key: "weeks", label: "Weeks", render: (r: any) => <span className="small">{r.before.total_weeks ?? "—"} → <b>{r.after.total_weeks}</b></span> },
          { key: "price", label: "Revenue with contingency", render: (r: any) => <span className="small">{money(r.before.revenue_with_contingency)} → <b>{money(r.after.revenue_with_contingency)}</b> <span className="muted">{signed(r.delta.revenue_with_contingency, money)}</span></span> },
          { key: "cost", label: "Cost", render: (r: any) => <span className="small">{money(r.before.cost)} → <b>{money(r.after.cost)}</b></span> },
          { key: "margin", label: "Margin", render: (r: any) => <span className="small">{pct(r.before.margin)} → <b>{pct(r.after.margin)}</b></span> },
        ]} />
      {rows.length > 0 && (
        <div className="impact-totals small" data-testid="est-impact-totals">
          <b>Totals</b> · staffed hours {num(t.before?.staffed_hours, 2)} → <b>{num(t.after?.staffed_hours, 2)}</b> ({signed(t.delta?.staffed_hours, (x) => num(x, 2))})
          · revenue with contingency {money(t.before?.revenue_with_contingency)} → <b>{money(t.after?.revenue_with_contingency)}</b> ({signed(t.delta?.revenue_with_contingency, money)})
          · cost {money(t.before?.cost)} → <b>{money(t.after?.cost)}</b>
        </div>
      )}
    </div>
  );
}

/** Preview impact, the change note and Publish, with the confirmation naming the count. */
export function PublishBox({ kind, base, busy, run, onPublished, disabled }:
                           { kind: "rule set" | "rate card"; base: string; busy: boolean;
                             run: <T,>(fn: () => Promise<T>, message?: string | ((r: T) => string)) => Promise<T | null>;
                             onPublished?: (out: any) => void; disabled?: boolean }) {
  const [impact, setImpact] = useState<any>(null);
  const [note, setNote] = useState("");
  const [confirm, setConfirm] = useState(false);
  const preview = () => run(() => api.post(`${base}/impact`, { change_note: note || null })).then((out: any) => { if (out) setImpact(out); });
  const publish = () => {
    setConfirm(false);
    run(() => api.post(`${base}/publish`, { change_note: note }),
        (out: any) => `${out.version} published; ${out.recalculated} open ${out.recalculated === 1 ? "estimate" : "estimates"} recalculated, ${out.impact.skipped_frozen} frozen left as they were.`)
      .then((out: any) => { if (out) { setImpact(null); setNote(""); onPublished?.(out); } });
  };
  return (
    <div className="card" data-testid="est-publish-box">
      <div className="eyebrow quiet">PREVIEW, THEN PUBLISH · ONE TRANSACTION, EVERY OPEN ESTIMATE RECALCULATED</div>
      <div className="inline-fields">
        <button className="secondary compact" disabled={busy || disabled} onClick={preview} data-testid="est-impact">Preview impact</button>
        <input className="grow" placeholder="Change note (required to publish): what changed and why" value={note}
               onChange={(e) => setNote(e.target.value)} data-testid="est-change-note" />
        <button className="primary compact" disabled={busy || disabled} onClick={() => setConfirm(true)} data-testid="est-publish">Publish</button>
      </div>
      {!note.trim() && <div className="small muted" data-testid="est-note-hint">A change note is required: publishing without one is refused (CHANGE_NOTE_REQUIRED).</div>}
      {impact?.warnings?.length > 0 && (
        <div className="notice small" data-testid="est-warnings">
          {impact.warnings.map((w: any) => <div key={w.path}>{w.text}</div>)}
        </div>
      )}
      <ImpactTable impact={impact?.impact} />
      <ConfirmDialog open={confirm} title={`Publish this ${kind}?`} confirmLabel="Publish now" testid="est-publish-confirm"
                     body={<>
                       {impact ? <p>This recalculates <b>{impact.impact.open_revisions}</b> open {impact.impact.open_revisions === 1 ? "estimate" : "estimates"} now; frozen revisions keep the versions they were calculated on.</p>
                               : <p>This recalculates every open estimate now; frozen revisions keep the versions they were calculated on. Preview impact first to see the count.</p>}
                       {note.trim() ? <p className="muted">Change note: {note}</p> : <p className="muted">No change note yet: the server will refuse the publication.</p>}
                     </>}
                     onConfirm={publish} onCancel={() => setConfirm(false)} />
    </div>
  );
}

export function HistoryList({ rows, kind }: { rows: any[]; kind: "rules" | "card" }) {
  return (
    <div data-testid={kind === "rules" ? "est-history-rules" : "est-history-cards"}>
      {rows.map((h: any) => {
        const version = kind === "rules" ? h.rule_version : h.rate_card_version;
        const diff = h.diff;
        return (
          <div className="card history-row" key={version} data-testid={`est-history-${version}`}>
            <div className="row">
              <div><b>{version}</b> {h.is_active && <span className="badge approved">active</span>} <span className="small muted">{h.description}</span></div>
              <div className="small muted">{h.published_by ?? h.created_by ?? "seed"} · {when(h.published_at ?? h.created_at)}</div>
            </div>
            <div className="small">{h.change_note ? <>“{h.change_note}”</> : <span className="muted">no change note</span>}
              {h.recalculated != null && <> · recalculated <b>{h.recalculated}</b>{h.skipped_frozen != null && <>, {h.skipped_frozen} frozen untouched</>}</>}
              {h.previous && <> · from {h.previous}</>}
            </div>
            {kind === "rules" && Array.isArray(diff) && diff.length > 0 && (
              <ul className="small diff-list">
                {diff.slice(0, 40).map((c: any) => <li key={c.path}><code>{c.id ? `${c.id} · ` : ""}{c.path}</code>: {String(c.before ?? "—")} → <b>{String(c.after ?? "—")}</b></li>)}
                {diff.length > 40 && <li className="muted">… {diff.length - 40} more</li>}
              </ul>
            )}
            {kind === "card" && diff && (
              <ul className="small diff-list">
                {(diff.changed ?? []).map((c: any) => <li key={c.staffing_role}><b>{c.staffing_role}</b>: bill {money(c.before.bill)} → <b>{money(c.after.bill)}</b>, cost {money(c.before.cost)} → <b>{money(c.after.cost)}</b></li>)}
                {(diff.added ?? []).map((c: any) => <li key={c.staffing_role}>added <b>{c.staffing_role}</b> ({money(c.bill)} / {money(c.cost)})</li>)}
                {(diff.removed ?? []).map((c: any) => <li key={c.staffing_role}>removed <b>{c.staffing_role}</b></li>)}
                {!(diff.changed?.length || diff.added?.length || diff.removed?.length) && <li className="muted">no rate changed</li>}
              </ul>
            )}
          </div>
        );
      })}
    </div>
  );
}
