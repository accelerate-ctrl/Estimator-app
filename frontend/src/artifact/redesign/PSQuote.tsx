import { Timeline, money, num, pct } from "../../screens/Results";
import { timelineOf } from "./TimelineAdjust";

/** The label of the button that opens this view. It may become "Next": change it here only. */
export const PS_QUOTE_LABEL = "PS Quote";
export const PS_QUOTE_NOT_LIVE = "Submission to Salesforce is not live yet.";

/** Whether a quote can be prepared from this revision, and the reason when it cannot: the latest revision,
 * calculated, with a calculation that still matches its lines and no gate failing. */
export function psQuoteState(revision: any, estimate: any): { ok: boolean; reason: string | null } {
  if (!revision) return { ok: false, reason: "The estimate is still loading." };
  const live = (estimate?.revisions ?? []).filter((r: any) => r.status !== "SUPERSEDED");
  const latest = live.at(-1) ?? (estimate?.revisions ?? []).at(-1);
  if (latest && latest.revision_id !== revision.revision_id) return { ok: false, reason: `Revision ${latest.revision_no} is the latest. Open it to prepare a PS Quote.` };
  if (!revision.full_estimate || !revision.latest_run) return { ok: false, reason: "Calculate the full estimate first." };
  if (revision.calculation_stale) return { ok: false, reason: "The lines changed since this was calculated. Recalculate first." };
  const failing: any[] = revision.gates_failing ?? (revision.gates ?? []).filter((g: any) => !g.ok && g.blocks !== false && g.id !== "G5").map((g: any) => g.id);
  if (failing.length) return { ok: false, reason: `The scope has ${failing.length === 1 ? "a check" : "checks"} to complete first (${failing.join(", ")}).` };
  return { ok: true, reason: null };
}

/** PS Quote submission: what a quote would contain, read-only, from the revision already on screen. This view asks
 * the Estimator nothing and writes nothing; nothing here reaches Salesforce. The opportunity, the quote's settings and
 * the Submit step are to be added as further sections of this page (see the three section ids below). */
export default function PSQuote({ revision, estimate, mv, onBack }: { revision: any; estimate: any; mv: boolean; onBack: () => void }) {
  const fe = revision.full_estimate;
  const t = fe.totals;
  const tl = timelineOf(fe);
  const ticked = !!revision.include_contingency;
  const rows: any[] = fe.rows ?? [];
  return (
    <div className="zq" data-testid="ps-quote-view">
      <div className="zq-banner" role="status" data-testid="ps-quote-banner"><b>{PS_QUOTE_NOT_LIVE}</b> This is a preview of what a quote would contain. Nothing is sent from this page.</div>
      <div className="zq-hd">
        <div>
          <span className="eb">PS Quote submission</span>
          <h2>{estimate?.estimate_name ?? "Estimate"}</h2>
          <p>{estimate?.client_name || "No client"} · Revision {revision.revision_no} · rules {fe.rule_version}{fe.rate_card_version ? ` · rate card ${fe.rate_card_version}` : ""}</p>
        </div>
        <button type="button" className="b" onClick={onBack} data-testid="ps-quote-back">← Back to the full estimate</button>
      </div>

      {/* later: section id="ps-quote-opportunity" (opportunity search) and id="ps-quote-settings" (quote settings) go here */}

      <section className="zq-card" id="ps-quote-totals" data-testid="ps-quote-totals">
        <h3>Totals</h3>
        <div className="zq-totals">
          <div><span>Revenue</span><b>{money(t.revenue)}</b></div>
          <div><span>Contingency · {pct(t.contingency_pct)}</span><b>{money(t.contingency)}</b><small>{ticked ? "included" : "not included"}</small></div>
          <div><span>Revenue with contingency</span><b>{money(t.revenue_with_contingency)}</b></div>
          <div><span>Staffed hours</span><b>{num(t.staffed_hours, 2)}</b></div>
          <div><span>Scope hours</span><b>{num(t.scope_hours, 2)}</b></div>
          <div><span>Weeks</span><b>{tl.totalWeeks ?? "–"}</b></div>
          {mv && <div><span>Cost</span><b>{money(t.cost)}</b></div>}
          {mv && <div><span>Margin {ticked ? "with contingency" : "without contingency"}</span><b>{pct(ticked ? t.margin : t.margin_before_contingency)}</b></div>}
        </div>
      </section>

      <section className="zq-card" id="ps-quote-timeline" data-testid="ps-quote-timeline">
        <h3>Timeline <span>{tl.totalWeeks ?? "–"} weeks</span></h3>
        <Timeline fe={fe} />
      </section>

      <section className="zq-card" id="ps-quote-staffing" data-testid="ps-quote-staffing">
        <h3>Staffing rows <span>{rows.length} {rows.length === 1 ? "row" : "rows"}</span></h3>
        <div className="zq-scroll">
          <table className="zq-table">
            <thead><tr><th>Role</th><th>Priced as</th><th>Platform</th><th className="r">Hours</th><th className="r">Bill rate</th><th className="r">Revenue</th>{mv && <><th className="r">Cost rate</th><th className="r">Cost</th></>}</tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.row_key} data-testid={`ps-quote-row-${r.row_key}`}>
                  <td>{r.staffing_role}</td><td>{r.priced_as}</td><td>{r.platform_scope}</td>
                  <td className="r">{num(r.hours, 2)}</td><td className="r">{money(r.bill_rate)}</td><td className="r">{money(r.revenue)}</td>
                  {mv && <><td className="r">{money(r.cost_rate)}</td><td className="r">{money(r.cost)}</td></>}
                </tr>
              ))}
            </tbody>
            <tfoot><tr><td colSpan={3}>Total</td><td className="r">{num(t.staffed_hours, 2)}</td><td /><td className="r">{money(t.revenue)}</td>{mv && <><td /><td className="r">{money(t.cost)}</td></>}</tr></tfoot>
          </table>
        </div>
        {mv && <p className="zq-foot">Margin is the estimate's own figure, shown in Totals. Cost and margin are shown to margin viewers only.</p>}
      </section>

      {/* later: section id="ps-quote-submit" (review and Submit) goes here */}
    </div>
  );
}
